"""The emotion director (Phase 8): how each line should be performed, given the lines around it.

Two models, chosen per project:

* `basic`: each line is performed from its own emotion label and nothing else (the Phase 3 way).
* `contextual`: the same presets, then adjusted by what surrounds the line.
    - Punctuation. Each "!" raises the intensity a little (at most twice); a trailing "..." lowers
      it and lets the line fade out with a longer pause.
    - A change of feeling gets a beat of silence before it: a small one inside a scene, a larger
      one across a cut, because the picture changes there too.
    - The last line of the story is given a longer pause after it.

An engine that acts emotion itself (`native`) is told the emotion and the intensity and gets no
speed, pitch or loudness bending on top, because that would act the feeling twice. What the user
sets by hand on a line (speed, pitch, pauses, intensity) always wins over everything here.

The numbers are starting points to be tuned by ear, like the presets in `emotion.py`. This is a
set of readable rules, not a trained model: it cannot understand a story, only its punctuation
and the order of its emotion labels.
"""
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence

from app.tts.base import Direction
from app.voice_engine.emotion import LIMITS, Prosody, prosody_for

BASIC = "basic"
CONTEXTUAL = "contextual"
EMOTION_MODELS = (BASIC, CONTEXTUAL)
DEFAULT_MODEL = BASIC

EXCLAMATION_STEP = 0.15  # intensity added per "!", for at most two
EXCLAMATION_MAX = 2
TRAILING_OFF_INTENSITY = -0.15
TRAILING_OFF_PAUSE = 0.25
EMOTION_CHANGE_BEAT = 0.15  # seconds of silence before a change of emotion inside a scene
SCENE_CHANGE_BEAT = 0.20  # the same, when the change comes with a new scene
CLOSING_PAUSE = 0.5  # extra silence after the last line of the story


class EmotionModelError(ValueError):
    """The emotion model name is not one of EMOTION_MODELS (HTTP 422)."""


def clean_model(value: Optional[str]) -> str:
    if value is None:
        return DEFAULT_MODEL
    if value not in EMOTION_MODELS:
        raise EmotionModelError(f"emotion_model must be one of: {', '.join(EMOTION_MODELS)}.")
    return value


@dataclass(frozen=True)
class Line:
    """What the director knows about one speakable segment."""

    scene_id: str
    text: str
    emotion: str
    overrides: Dict[str, float]  # already cleaned (see emotion.clean_overrides)
    native: bool = False  # does the voice that speaks it act emotion itself?


@dataclass(frozen=True)
class Delivery:
    prosody: Prosody
    direction: Optional[Direction] = None  # set only for a native voice


@dataclass(frozen=True)
class Cues:
    intensity: float = 0.0  # added to the normal intensity of 1.0
    pause_after: float = 0.0


def text_cues(text: str) -> Cues:
    """What the punctuation of a line says about how it is delivered."""
    shouts = min(text.count("!"), EXCLAMATION_MAX)
    intensity = shouts * EXCLAMATION_STEP
    pause = 0.0
    if "..." in text or "\u2026" in text:
        intensity += TRAILING_OFF_INTENSITY
        pause += TRAILING_OFF_PAUSE
    return Cues(round(intensity, 3), pause)


def _limited(key: str, value: float) -> float:
    low, high = LIMITS[key]
    return round(max(low, min(high, value)), 3)


def direct(lines: Sequence[Line], model: str = DEFAULT_MODEL) -> List[Delivery]:
    """One delivery per line, in playing order."""
    model = clean_model(model)
    deliveries: List[Delivery] = []
    for index, line in enumerate(lines):
        chosen = dict(line.overrides)
        extra_before = extra_after = 0.0
        if model == CONTEXTUAL:
            cues = text_cues(line.text)
            if "intensity" not in chosen:
                chosen["intensity"] = round(max(0.0, min(2.0, 1.0 + cues.intensity)), 3)
            extra_after += cues.pause_after
            if index > 0:
                before = lines[index - 1]
                if before.emotion != line.emotion:
                    extra_before += SCENE_CHANGE_BEAT if before.scene_id != line.scene_id else EMOTION_CHANGE_BEAT
            if index == len(lines) - 1:
                extra_after += CLOSING_PAUSE
        prosody = prosody_for(line.emotion, chosen)
        if extra_before and "pause_before" not in line.overrides:
            prosody = replace(prosody, pause_before=_limited("pause_before", prosody.pause_before + extra_before))
        if extra_after and "pause_after" not in line.overrides:
            prosody = replace(prosody, pause_after=_limited("pause_after", prosody.pause_after + extra_after))
        direction = None
        if line.native:
            direction = Direction(line.emotion, round(chosen.get("intensity", 1.0), 3))
            prosody = replace(prosody, speed=line.overrides.get("speed", 1.0),
                              pitch=line.overrides.get("pitch", 0.0), gain_db=0.0)
        deliveries.append(Delivery(prosody, direction))
    return deliveries
