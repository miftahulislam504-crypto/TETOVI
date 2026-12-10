"""Shared builders for the Phase 5 tests: a voice state, compositions and a full project."""
import copy
import tempfile
from pathlib import Path

from fakes import VALID_STORY
from app.database import connect, init_db
from app.repositories import projects as projects_repo
from app.tts.placeholder import PlaceholderEngine
from app.tts.registry import BUILTIN_VOICES, VoiceRegistry
from app.visual_engine.composer import compose_scene
from app.visual_engine.motion import plan_motion
from app.visual_engine.raster import FrameRasterizer
from app.visual_engine.service import VisualService
from app.voice_engine.audio import AudioProcessor
from app.voice_engine.service import VoiceService
from app.render_engine.service import RenderConfig, RenderService

PROCESSOR = AudioProcessor()


def three_scene_story():
    """The sample story with a third scene, so there is a cut, a fade and a slide to test."""
    story = copy.deepcopy(VALID_STORY)
    third = copy.deepcopy(story["scenes"][1])
    third.update({"id": "scene-003", "title": "Home at last", "emotion": "happy", "transition": "cut",
                  "location": "village", "time_of_day": "evening"})
    story["scenes"][0]["transition"] = "fade"
    story["scenes"][1]["transition"] = "slide"
    story["scenes"].append(third)
    return story


def compositions_for(story, aspect="16:9"):
    out, previous = {}, None
    for scene in story["scenes"]:
        composition = compose_scene(story, scene, aspect, {}, {})
        out[scene["id"]] = {"composition": composition,
                            "motion": plan_motion(scene, previous, composition["canvas"]["width"], composition["canvas"]["height"])}
        previous = scene
    return out


def fake_voice_state(story, durations):
    """What VoiceService.state returns, with one two-sentence segment per scene."""
    scenes, ready = [], True
    for scene, seconds in zip(story["scenes"], durations):
        if seconds is None:
            continue
        mid = round(seconds * 0.45, 3)
        chunks = [{"text": "First sentence.", "start": 0.0, "end": mid},
                  {"text": "Second sentence follows.", "start": round(mid + 0.2, 3), "end": round(seconds - 0.4, 3)}]
        scenes.append({"scene_id": scene["id"], "title": scene["title"], "status": "ready", "duration_seconds": seconds,
                       "segments": [{"id": f"{scene['id']}-s1", "scene_id": scene["id"], "kind": "narration",
                                     "speaker_id": "narrator", "emotion": scene["emotion"], "text": "First sentence. Second sentence follows.",
                                     "start_seconds": 0.0, "end_seconds": round(seconds - 0.4, 3), "chunks": chunks}]})
    return {"voice_id": "placeholder-en", "ready": ready, "total_duration_seconds": sum(d for d in durations if d), "scenes": scenes}


def project_dict(story, aspect="16:9", language="en"):
    return {"id": "p1", "title": "River", "language": language, "aspect_ratio": aspect, "storyboard": story,
            "status": "approved", "story_text": "A story.", "voice_id": "placeholder-en"}


class Env:
    """A real project in a temporary database: placeholder voice, visual engine, render service."""

    def __init__(self, test, story=None, language="en", generate_voice=True):
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        init_db(self.root / "db.sqlite3")
        self.conn = connect(self.root / "db.sqlite3")
        test.addCleanup(self.conn.close)
        registry = VoiceRegistry(list(BUILTIN_VOICES), factories={"placeholder": PlaceholderEngine})
        self.voice = VoiceService(self.conn, registry, PROCESSOR, self.root / "audio")
        self.visual = VisualService(self.conn, self.root / "frames", FrameRasterizer())
        self.config = RenderConfig(render_dir=self.root / "render", exports_dir=self.root / "exports",
                                   music_dir=self.root / "music", fonts_dir=self.root / "fonts", ffmpeg="ffmpeg", workers=2,
                                   sfx_dir=self.root / "sfx")
        self.service = RenderService(self.conn, self.voice, self.visual, self.config)
        project = projects_repo.create_project(self.conn, title="River", story_text="A story.", language=language,
                                               aspect_ratio="16:9", voice_id=f"placeholder-{language}")
        self.project_id = project["id"]
        projects_repo.save_storyboard(self.conn, self.project_id, story or copy.deepcopy(VALID_STORY))
        projects_repo.set_status(self.conn, self.project_id, "approved")
        if generate_voice:
            self.voice.generate(self.project)

    @property
    def project(self):
        return projects_repo.get_project(self.conn, self.project_id)


def add_licensed_track(folder, name, data, *, approved=True, license="CC0-1.0", sha256=None, sfx=None):
    """Put an audio file in `folder` with the licence record Phase 12.6 requires for it to be usable."""
    import hashlib
    import json
    from pathlib import Path
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    manifest = folder / "manifest.json"
    tracks = json.loads(manifest.read_text(encoding="utf-8"))["tracks"] if manifest.is_file() else []
    tracks.append({"file": name, "title": name, "author": "test", "mood": "calm", "license": license,
                   "license_url": "https://example.org/cc0", "license_checked": "2026-12-05",
                   "source_url": "https://example.org/" + name, "approved": approved,
                   "sha256": sha256 or hashlib.sha256(data).hexdigest()})
    if sfx is not None:  # a sound effect: the id in assets/vocab/sfx.json it is the sound of (Phase 12.7)
        tracks[-1]["sfx"] = sfx
    manifest.write_text(json.dumps({"tracks": tracks}), encoding="utf-8")
