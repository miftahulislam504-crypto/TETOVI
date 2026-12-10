"""Project templates (Phase 8): a saved setup for new projects.

A template holds everything about a project that is a choice rather than a story: language,
shape of the video, target length, the narrator voice, the render settings (subtitles, music,
ambient sound, character movement) and how emotion is performed. It does not hold the story,
its characters or its cast, which belong to one story. Using a template creates an ordinary
project with those choices already made; nothing stays linked, so changing a template later
changes no project, and a project can be changed freely.

Built-in templates are fixed and live here. Templates the user saves are in the database.
"""
from typing import List, Optional, Tuple

from app.render_engine.service import RenderService, RenderSettingsError
from app.repositories import projects as projects_repo
from app.repositories import templates as repo
from app.repositories import voice_settings as emotion_repo
from app.timeline_engine.settings import DEFAULT_SETTINGS, clean_settings
from app.tts.registry import VoiceRegistry
from app.voice_engine.emotion_model import DEFAULT_MODEL

NAME_MAX = 80
DESCRIPTION_MAX = 300
BUILTIN_PREFIX = "builtin-"


class TemplateError(Exception):
    """Base class for template errors the API reports to the user."""


class TemplateInputError(TemplateError):
    """HTTP 422."""


class TemplateNotFoundError(TemplateError):
    """HTTP 404."""


class TemplateConflictError(TemplateError):
    """The name is taken, or a built-in template cannot be changed (HTTP 409)."""


def _builtin(slug: str, name: str, description: str, *, aspect_ratio: str = "16:9", target: Optional[int] = None,
             emotion_model: str = DEFAULT_MODEL, **settings) -> dict:
    return {"id": BUILTIN_PREFIX + slug, "name": name, "description": description, "builtin": True,
            "created_at": None, "language": None, "aspect_ratio": aspect_ratio, "target_duration_seconds": target,
            "voice_id": None, "render_settings": clean_settings(settings), "emotion_model": emotion_model}


# The language and the voice are left open: they depend on the story and on the voices installed.
BUILTIN_TEMPLATES: List[dict] = [
    _builtin("widescreen-story", "Widescreen story",
             "16:9 video with the default music and ambient sound. Subtitles are off (the .srt file is still saved)."),
    _builtin("expressive-story", "Expressive story",
             "Widescreen, with emotion shaped by the lines around each line (the contextual emotion model).",
             emotion_model="contextual"),
    _builtin("vertical-short", "Vertical short",
             "9:16 for phones, about a minute and quieter music. Subtitles are off (the .srt file is still saved).",
             aspect_ratio="9:16", target=60, music_volume=0.35, emotion_model="contextual"),
    _builtin("square-post", "Square post",
             "1:1 for feeds, about 45 seconds and quieter music. Subtitles are off (the .srt file is still saved).",
             aspect_ratio="1:1", target=45, music_volume=0.35),
    _builtin("quiet-narration", "Quiet narration",
             "16:9 with the voice alone: no music, no ambient sound, and subtitles as a track a player can switch off.",
             subtitles="soft", music="off", ambience=False),
]


def _clean_text(value: Optional[str], limit: int, label: str, required: bool) -> str:
    text = (value or "").strip()
    if required and not text:
        raise TemplateInputError(f"{label} is required.")
    if len(text) > limit:
        raise TemplateInputError(f"{label} must be at most {limit} characters.")
    return text


class TemplateService:
    def __init__(self, conn, registry: VoiceRegistry, render: RenderService):
        self.conn, self.registry, self.render = conn, registry, render

    # ---- reading -----------------------------------------------------------------------

    def list(self) -> List[dict]:
        return [dict(t) for t in BUILTIN_TEMPLATES] + repo.list_templates(self.conn)

    def get(self, template_id: str) -> dict:
        for template in BUILTIN_TEMPLATES:
            if template["id"] == template_id:
                return dict(template)
        saved = repo.get_template(self.conn, template_id)
        if saved is None:
            raise TemplateNotFoundError(f"Template {template_id} does not exist.")
        return saved

    def _name_taken(self, name: str, except_id: Optional[str] = None) -> bool:
        wanted = name.casefold()
        return any(t["name"].casefold() == wanted and t["id"] != except_id for t in self.list())

    # ---- saving ------------------------------------------------------------------------

    def create_from_project(self, project_id: str, name: str, description: str = "") -> dict:
        """Save the setup of an existing project, as it is now."""
        name = _clean_text(name, NAME_MAX, "The name", True)
        description = _clean_text(description, DESCRIPTION_MAX, "The description", False)
        project = projects_repo.get_project(self.conn, project_id)
        if project is None:
            raise TemplateNotFoundError(f"Project {project_id} does not exist.")
        if self._name_taken(name):
            raise TemplateConflictError(f"A template called '{name}' already exists.")
        data = {"language": project["language"], "aspect_ratio": project["aspect_ratio"],
                "target_duration_seconds": project.get("target_duration_seconds"), "voice_id": project.get("voice_id"),
                "render_settings": self.render.settings(project_id),
                "emotion_model": emotion_repo.get_emotion_model(self.conn, project_id)}
        return repo.create_template(self.conn, name, description, data)

    def update(self, template_id: str, name: Optional[str], description: Optional[str]) -> dict:
        template = self.get(template_id)
        if template["builtin"]:
            raise TemplateConflictError("The built-in templates cannot be changed. Save a copy from a project instead.")
        new_name = _clean_text(name, NAME_MAX, "The name", True) if name is not None else template["name"]
        new_description = (_clean_text(description, DESCRIPTION_MAX, "The description", False)
                           if description is not None else template["description"])
        if self._name_taken(new_name, except_id=template_id):
            raise TemplateConflictError(f"A template called '{new_name}' already exists.")
        return repo.update_template(self.conn, template_id, new_name, new_description)

    def delete(self, template_id: str) -> None:
        if self.get(template_id)["builtin"]:
            raise TemplateConflictError("The built-in templates cannot be deleted.")
        repo.delete_template(self.conn, template_id)

    # ---- using -------------------------------------------------------------------------

    def use(self, template_id: str, title: str, story_text: str, language: Optional[str] = None) -> Tuple[dict, List[str]]:
        """A new project with the template's choices made. Returns it and a note for anything not applied."""
        template = self.get(template_id)
        title = _clean_text(title, 200, "The title", True)
        story_text = _clean_text(story_text, 50000, "The story", True)
        language = language or template["language"]
        if language not in ("bn", "en"):
            raise TemplateInputError("This template does not set a language. Choose one.")
        notes: List[str] = []

        voice_id = template["voice_id"]
        if voice_id:
            spec = self.registry.get(voice_id)
            if spec is None:
                notes.append(f"The voice '{voice_id}' is not installed here, so no voice was chosen.")
                voice_id = None
            elif spec.language != language:
                notes.append(f"The voice '{voice_id}' speaks '{spec.language}', not '{language}', so no voice was chosen.")
                voice_id = None

        project = projects_repo.create_project(
            self.conn, title=title, story_text=story_text, language=language, aspect_ratio=template["aspect_ratio"],
            target_duration_seconds=template["target_duration_seconds"], voice_id=voice_id)

        settings = dict(template["render_settings"])
        try:
            self.render.save_settings(project["id"], settings)
        except RenderSettingsError:  # the music file the template used is not here
            missing = settings.get("music_file")
            settings.update(music="generated", music_file=None)
            self.render.save_settings(project["id"], settings)
            notes.append(f"The music file '{missing}' is not in the music folder, so generated music is used.")
        if template["emotion_model"] != DEFAULT_MODEL:
            emotion_repo.save_emotion_model(self.conn, project["id"], template["emotion_model"])
        return projects_repo.get_project(self.conn, project["id"]), notes
