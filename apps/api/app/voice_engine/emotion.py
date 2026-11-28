"""Emotion to prosody.

None of the planned engines (Piper, MMS-TTS) has native emotion control, so emotion is a
limited simulation made from speed, pitch, loudness and pauses. It is not acting. The numbers
below are starting points to be tuned by ear, not measured values.
"""
from dataclasses import dataclass, replace
from typing import Dict, Optional


@dataclass(frozen=True)
class Prosody:
    speed: float = 1.0  # 1.0 is the engine's normal pace
    pitch: float = 0.0  # semitones
    gain_db: float = 0.0
    pause_before: float = 0.1  # seconds of silence before the segment
    pause_after: float = 0.3  # seconds of silence after the segment
    sentence_gap: float = 0.2  # seconds of silence between sentences inside a segment


NEUTRAL = Prosody()

PRESETS: Dict[str, Prosody] = {
    "neutral": NEUTRAL,
    "happy": Prosody(1.08, 1.0, 0.5, 0.05, 0.25, 0.15),
    "sad": Prosody(0.88, -1.5, -1.5, 0.20, 0.50, 0.30),
    "angry": Prosody(1.10, 0.5, 2.0, 0.05, 0.25, 0.15),
    "fearful": Prosody(1.12, 1.5, -0.5, 0.10, 0.30, 0.15),
    "surprised": Prosody(1.05, 2.0, 1.0, 0.10, 0.35, 0.20),
    "tense": Prosody(0.95, 0.0, -0.5, 0.15, 0.40, 0.30),
    "calm": Prosody(0.92, -0.5, -1.0, 0.15, 0.45, 0.30),
    "hopeful": Prosody(1.00, 0.8, 0.0, 0.10, 0.35, 0.20),
    "determined": Prosody(0.97, -0.5, 1.0, 0.10, 0.30, 0.20),
}

# Hard limits: what the audio filters handle without obvious damage.
LIMITS = {
    "speed": (0.6, 1.5),
    "pitch": (-4.0, 4.0),
    "gain_db": (-9.0, 6.0),
    "pause_before": (0.0, 3.0),
    "pause_after": (0.0, 3.0),
    "sentence_gap": (0.0, 1.5),
}
INTENSITY_LIMITS = (0.0, 2.0)

# Keys a user may override on one segment.
OVERRIDE_KEYS = ("intensity", "speed", "pitch", "pause_before", "pause_after")


def _clamp(value: float, bounds) -> float:
    return max(bounds[0], min(bounds[1], float(value)))


def clean_overrides(raw: Optional[dict]) -> dict:
    """Keep only known, numeric override keys, clamped to their limits."""
    cleaned = {}
    for key in OVERRIDE_KEYS:
        value = (raw or {}).get(key)
        if value is None or isinstance(value, bool):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        cleaned[key] = round(_clamp(number, INTENSITY_LIMITS if key == "intensity" else LIMITS[key]), 3)
    return cleaned


def prosody_for(emotion: str, overrides: Optional[dict] = None) -> Prosody:
    """The preset for `emotion`, scaled by 'intensity', then replaced by explicit overrides.

    Intensity scales how far the preset is from neutral: 0 is neutral, 1 is the preset,
    2 is twice as far (then clamped to the limits).
    """
    preset = PRESETS.get(emotion, NEUTRAL)
    overrides = clean_overrides(overrides)
    intensity = overrides.get("intensity", 1.0)
    values = {}
    for key, (low, high) in LIMITS.items():
        base, target = getattr(NEUTRAL, key), getattr(preset, key)
        values[key] = round(_clamp(base + (target - base) * intensity, (low, high)), 3)
    for key in ("speed", "pitch", "pause_before", "pause_after"):
        if key in overrides:
            values[key] = overrides[key]
    return replace(NEUTRAL, **values)
