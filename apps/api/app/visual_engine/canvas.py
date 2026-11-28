"""Canvas geometry shared by every visual-engine module.

Backgrounds are drawn wider and taller than the visible frame so that the camera can
pan, tilt and zoom without exposing an empty edge.
"""
from typing import Tuple

CANVAS_SIZES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}

# Extra area drawn beyond each edge, as a fraction of the frame.
MARGIN_X = 0.2
MARGIN_Y = 0.12

# Where the horizon and the characters' feet sit, as a fraction of the frame height. In the tall
# and square frames the feet stand higher than in the wide one, so that the burned-in subtitles
# (see render_engine/captions.py) lie on the ground below the characters instead of over their legs.
_HORIZON = {"16:9": 0.58, "9:16": 0.50, "1:1": 0.55}
_FEET = {"16:9": 0.88, "9:16": 0.72, "1:1": 0.79}


def canvas_size(aspect_ratio: str) -> Tuple[int, int]:
    try:
        return CANVAS_SIZES[aspect_ratio]
    except KeyError:
        raise ValueError(f"Unsupported aspect ratio '{aspect_ratio}'.") from None


def horizon_fraction(aspect_ratio: str) -> float:
    return _HORIZON[aspect_ratio]


def feet_fraction(aspect_ratio: str) -> float:
    return _FEET[aspect_ratio]


def num(value: float) -> str:
    """Compact, deterministic number for SVG attributes."""
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text
