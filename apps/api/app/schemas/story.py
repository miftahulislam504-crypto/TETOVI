"""Story JSON contract.

This is the single source of truth for the structure the LLM must produce and
that later phases (voice, visuals, timeline, render package) consume. Any LLM
output must pass through `Story.model_validate` before it is stored or used.
"""
from enum import Enum
from typing import Annotated, Dict, List, Literal, Optional

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator


def _normalize_enum_text(value):
    """Accept 'Pan Left', 'pan-left' and 'PAN_LEFT' for the value 'pan_left'."""
    if isinstance(value, str):
        return value.strip().lower().replace("-", "_").replace(" ", "_")
    return value


class Language(str, Enum):
    BN = "bn"
    EN = "en"


class Emotion(str, Enum):
    NEUTRAL = "neutral"
    HAPPY = "happy"
    SAD = "sad"
    ANGRY = "angry"
    FEARFUL = "fearful"
    SURPRISED = "surprised"
    TENSE = "tense"
    CALM = "calm"
    HOPEFUL = "hopeful"
    DETERMINED = "determined"


class TimeOfDay(str, Enum):
    DAWN = "dawn"
    MORNING = "morning"
    AFTERNOON = "afternoon"
    EVENING = "evening"
    NIGHT = "night"
    UNSPECIFIED = "unspecified"


class CameraMove(str, Enum):
    STATIC = "static"
    PAN_LEFT = "pan_left"
    PAN_RIGHT = "pan_right"
    ZOOM_IN = "zoom_in"
    ZOOM_OUT = "zoom_out"
    TILT_UP = "tilt_up"
    TILT_DOWN = "tilt_down"


class Transition(str, Enum):
    CUT = "cut"
    FADE = "fade"
    DISSOLVE = "dissolve"
    SLIDE = "slide"
    # Phase 13.4: chosen by the person in the storyboard, never by the language model (see LLM_TRANSITIONS)
    WHIP = "whip"
    ZOOM = "zoom"
    FLASH = "flash"


# The transitions the language model may choose from. The others are for the person to pick.
LLM_TRANSITIONS = (Transition.CUT, Transition.FADE, Transition.DISSOLVE, Transition.SLIDE)

LanguageField = Annotated[Language, BeforeValidator(_normalize_enum_text)]
EmotionField = Annotated[Emotion, BeforeValidator(_normalize_enum_text)]
TimeOfDayField = Annotated[TimeOfDay, BeforeValidator(_normalize_enum_text)]
CameraField = Annotated[CameraMove, BeforeValidator(_normalize_enum_text)]
TransitionField = Annotated[Transition, BeforeValidator(_normalize_enum_text)]

CharacterId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
SceneId = Annotated[str, Field(pattern=r"^scene-[0-9]{3}$")]


class StoryModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Character(StoryModel):
    id: CharacterId
    name: str = Field(min_length=1, max_length=80)
    role: str = Field(min_length=1, max_length=120)
    age_description: str = Field(default="", max_length=80)
    appearance: str = Field(min_length=1, max_length=600)  # one-sentence summary
    # Character Bible details. Defaults keep storyboards saved before Phase 2 valid.
    hair: str = Field(default="", max_length=200)
    clothing: str = Field(default="", max_length=300)
    colors: List[Annotated[str, Field(min_length=1, max_length=40)]] = Field(default_factory=list, max_length=8)
    distinctive_features: str = Field(default="", max_length=300)
    # Phase 12.3: kept so a voice can be suggested. "unknown" means the story does not say; it is never guessed
    # from the look of the character. Storyboards saved before this field simply read "unknown".
    gender: Literal["male", "female", "unknown"] = "unknown"
    age_group: Literal["child", "teen", "adult", "elder", "unknown"] = "unknown"


class DialogueLine(StoryModel):
    character_id: CharacterId
    text: str = Field(min_length=1, max_length=600)
    emotion: EmotionField = Emotion.NEUTRAL


class DirectedCharacter(StoryModel):
    """How one visible character is shown in a scene: ids from the closed vocabulary (`assets/vocab/`)."""
    id: CharacterId
    pose: str = Field(default="unknown", max_length=40)
    expression: str = Field(default="unknown", max_length=40)


class SceneDirection(StoryModel):
    """The director's tags for a scene (update plan v2, 10.4). Every id comes from `assets/vocab/*.json`;
    `unknown` means the story does not say or the model could not place it, never a quiet default.
    Phase 11 turns these into pictures. The fields that have their own place on `Scene` (time of day,
    emotion, camera) are not repeated here."""
    location: str = Field(default="unknown", max_length=40)
    weather: str = Field(default="clear", max_length=40)
    props: List[Annotated[str, Field(min_length=1, max_length=40)]] = Field(default_factory=list, max_length=8)
    characters: List[DirectedCharacter] = Field(default_factory=list, max_length=12)
    shot: str = Field(default="medium", max_length=20)          # wide | medium | close_up
    metaphor: Optional[str] = Field(default=None, max_length=40)
    sfx: List[Annotated[str, Field(min_length=1, max_length=40)]] = Field(default_factory=list, max_length=6)
    music_mood: str = Field(default="none", max_length=40)
    note: str = Field(default="", max_length=120)               # English: what is missing when something is `unknown`
    flags: List[Annotated[str, Field(min_length=1, max_length=80)]] = Field(default_factory=list, max_length=12)
    # Where each tag came from: "hint" (the writer said it), "model", "inherited" (kept from the scene before), "default".
    sources: Dict[str, str] = Field(default_factory=dict)


class Scene(StoryModel):
    id: SceneId
    title: str = Field(min_length=1, max_length=120)
    location: str = Field(min_length=1, max_length=160)
    time_of_day: TimeOfDayField = TimeOfDay.UNSPECIFIED
    mood: str = Field(min_length=1, max_length=80)
    emotion: EmotionField
    narration: str = Field(default="", max_length=2000)
    dialogue: List[DialogueLine] = Field(default_factory=list, max_length=40)
    characters_present: List[CharacterId] = Field(default_factory=list, max_length=12)
    visual_description: str = Field(min_length=1, max_length=800)
    camera: CameraField = CameraMove.STATIC
    estimated_duration_seconds: float = Field(gt=0, le=120)
    transition: TransitionField = Transition.CUT
    # Set by the story engine v2. A storyboard made by the old engine, or edited by hand, may have none.
    direction: Optional[SceneDirection] = None

    @model_validator(mode="after")
    def _requires_spoken_content(self):
        if not self.narration and not self.dialogue:
            raise ValueError("a scene needs narration, dialogue, or both")
        return self


class Story(StoryModel):
    title: str = Field(min_length=1, max_length=200)
    language: LanguageField
    summary: str = Field(min_length=1, max_length=1500)
    characters: List[Character] = Field(default_factory=list, max_length=12)
    scenes: List[Scene] = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def _check_references(self):
        character_ids = [c.id for c in self.characters]
        if len(set(character_ids)) != len(character_ids):
            raise ValueError("character ids must be unique")
        scene_ids = [s.id for s in self.scenes]
        if len(set(scene_ids)) != len(scene_ids):
            raise ValueError("scene ids must be unique")

        known = set(character_ids)
        for scene in self.scenes:
            for character_id in scene.characters_present:
                if character_id not in known:
                    raise ValueError(
                        f"{scene.id}: characters_present uses unknown character '{character_id}'"
                    )
            for line in scene.dialogue:
                if line.character_id not in known:
                    raise ValueError(
                        f"{scene.id}: dialogue uses unknown character '{line.character_id}'"
                    )
        return self
