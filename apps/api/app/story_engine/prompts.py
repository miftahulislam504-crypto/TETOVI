"""Prompt construction for story analysis."""
import json
from typing import Optional

from app.schemas.story import CameraMove, Emotion, LLM_TRANSITIONS, Language, TimeOfDay
from app.story_engine import character_builder, scene_builder

LANGUAGE_NAMES = {Language.BN: "Bengali", Language.EN: "English"}
_MAX_ECHO_CHARS = 6000


# Shows the exact shape only. The content is an illustration, not a template to copy.
EXAMPLE_STORY = {
    "title": "The Lantern",
    "language": "en",
    "summary": "Mira walks home through the dark and finds her grandmother waiting with a lantern.",
    "characters": [
        {"id": "mira", "name": "Mira", "role": "protagonist", "age_description": "about 10",
         "appearance": "A thin girl with a long braid in a yellow dress.",
         "hair": "long black braid", "clothing": "yellow cotton dress, no shoes",
         "colors": ["yellow", "black", "brown"], "distinctive_features": "a small scar on her chin"},
    ],
    "scenes": [
        {"id": "scene-001", "title": "The dark path", "location": "village path", "time_of_day": "night",
         "mood": "uneasy", "emotion": "fearful",
         "narration": "Mira walked fast, listening to every sound.",
         "dialogue": [{"character_id": "mira", "text": "Almost home.", "emotion": "hopeful"}],
         "characters_present": ["mira"],
         "visual_description": "Mira hurries along a narrow dirt path between dark bamboo trees.",
         "camera": "zoom_in", "estimated_duration_seconds": 7, "transition": "dissolve"},
        {"id": "scene-002", "title": "The lantern", "location": "house doorway", "time_of_day": "night",
         "mood": "warm", "emotion": "happy",
         "narration": "A lantern glowed at the door, and her grandmother smiled.",
         "dialogue": [], "characters_present": ["mira"],
         "visual_description": "Mira runs toward a glowing lantern held at a wooden doorway.",
         "camera": "zoom_out", "estimated_duration_seconds": 6, "transition": "fade"},
    ],
}


def _values(enum_cls) -> str:
    return ", ".join(member.value for member in enum_cls)


def _transition_values() -> str:
    # whip, zoom and flash are for the person to pick (Phase 13.4); the model keeps the four it always had
    return ", ".join(member.value for member in LLM_TRANSITIONS)


def system_prompt(language: Language) -> str:
    name = LANGUAGE_NAMES[language]
    return (
        "You are a story analyst for a video production tool. "
        "Convert the story into a storyboard. Reply with one JSON object and nothing else.\n\n"
        "Rules:\n"
        f"- The story is written in {name}. Write title, summary, character names, narration and "
        f"dialogue in {name}, in its original script.\n"
        "- Write location, mood, role, age_description, appearance, hair, clothing, colors, "
        "distinctive_features and visual_description in English; "
        "they drive image composition later.\n"
        "- Do not invent plot. Start a new scene when the place, the time or the main action changes.\n"
        "- Character ids are lowercase latin letters, digits and underscores, starting with a letter "
        '(for example "rahim"). Scene ids are "scene-001", "scene-002", ... in story order.\n'
        "- Narration is text the narrator reads aloud. A dialogue line is spoken by a character from "
        "the characters list. Every scene needs narration, dialogue, or both.\n"
        "- characters_present lists the ids of characters visible in the scene, using only ids from "
        "the characters list.\n"
        "- estimated_duration_seconds is the time to speak the scene's narration and dialogue plus a "
        "short pause, between 3 and 60.\n"
        "- transition describes how this scene changes into the next one.\n"
        + character_builder.PROMPT_RULES
        + scene_builder.PROMPT_RULES
        + "\nAllowed values:\n"
        f"- emotion: {_values(Emotion)}\n"
        f"- time_of_day: {_values(TimeOfDay)}\n"
        f"- camera: {_values(CameraMove)}\n"
        f"- transition: {_transition_values()}\n\n"
        "Top-level keys: title, language, summary, characters, scenes. "
        f'The language value must be "{language.value}".\n\n'
        "Example of the exact shape (the example has fewer scenes only to stay short):\n"
        + json.dumps(EXAMPLE_STORY, ensure_ascii=False)
    )


def build_messages(story_text: str, language: Language,
                   previous_output: Optional[str] = None,
                   error: Optional[str] = None) -> list:
    messages = [
        {"role": "system", "content": system_prompt(language)},
        {"role": "user", "content": f"Story:\n\n{story_text}"},
    ]
    if previous_output is not None and error:
        messages.append({"role": "assistant", "content": previous_output[:_MAX_ECHO_CHARS]})
        messages.append({
            "role": "user",
            "content": (
                f"That answer was rejected: {error}\n"
                "Return the complete corrected JSON object only."
            ),
        })
    return messages
