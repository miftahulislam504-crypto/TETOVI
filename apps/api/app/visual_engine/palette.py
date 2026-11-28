"""Time-of-day lighting and emotion tint."""
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from app.visual_engine.colors import darken, mix


@dataclass(frozen=True)
class Lighting:
    sky_top: str
    sky_bottom: str
    tint: str  # colour the whole scene is pulled towards
    amount: float  # how far (0 to 1)
    dark: float  # how much it is darkened (0 to 1)
    sun: Optional[str]  # colour of the sun or moon, None when neither is up
    sun_x: float  # position as a fraction of the frame width
    sun_y: float  # position as a fraction of the horizon height (1 = on the horizon)
    moon: bool = False
    stars: bool = False


LIGHTING: Dict[str, Lighting] = {
    "dawn": Lighting("#6d7fb3", "#f4b9a0", "#ff9f80", 0.16, 0.05, "#ffe1b5", 0.22, 0.88),
    "morning": Lighting("#79b4e4", "#f5e6c8", "#fff1c9", 0.07, 0.0, "#fff2c0", 0.32, 0.45),
    "afternoon": Lighting("#58a3de", "#cde7f5", "#ffffff", 0.0, 0.0, "#fff6d0", 0.62, 0.28),
    "evening": Lighting("#4b4f93", "#f08a5d", "#ff7a45", 0.26, 0.10, "#ffc98a", 0.78, 0.86),
    "night": Lighting("#0b1230", "#26325e", "#1a2a6c", 0.55, 0.34, "#e8eefc", 0.74, 0.30,
                      moon=True, stars=True),
    "unspecified": Lighting("#6fb0e2", "#d8ecf6", "#ffffff", 0.0, 0.0, None, 0.6, 0.3),
}

# colour, opacity: a light wash over the whole frame that carries the scene's emotion.
EMOTION_TINT: Dict[str, Tuple[str, float]] = {
    "neutral": ("#ffffff", 0.0),
    "happy": ("#ffd36b", 0.08),
    "sad": ("#5b6b82", 0.16),
    "angry": ("#b3322a", 0.11),
    "fearful": ("#2b2e45", 0.20),
    "surprised": ("#fff0a8", 0.06),
    "tense": ("#3a2f2f", 0.14),
    "calm": ("#9fd0c6", 0.07),
    "hopeful": ("#ffe7a3", 0.09),
    "determined": ("#c46a2e", 0.08),
}

# Edge darkening, strongest where the scene should feel closed in.
EMOTION_VIGNETTE: Dict[str, float] = {
    "neutral": 0.18, "happy": 0.10, "sad": 0.30, "angry": 0.34, "fearful": 0.44,
    "surprised": 0.16, "tense": 0.38, "calm": 0.12, "hopeful": 0.12, "determined": 0.26,
}


def lighting_for(time_of_day: str) -> Lighting:
    return LIGHTING.get(time_of_day, LIGHTING["unspecified"])


def tone(color: str, light: Lighting, strength: float = 1.0) -> str:
    """Re-colour a daylight colour for the time of day."""
    toned = mix(color, light.tint, light.amount * strength)
    return darken(toned, light.dark * strength)
