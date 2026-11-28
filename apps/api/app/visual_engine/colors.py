"""Colour helpers and the colour-name table used to read a Character Bible."""
import hashlib
import re
from typing import Dict, List, Sequence, Tuple


def _rgb(hex_color: str) -> Tuple[int, int, int]:
    text = hex_color.lstrip("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def _hex(red: float, green: float, blue: float) -> str:
    clamp = lambda v: max(0, min(255, int(round(v))))
    return f"#{clamp(red):02x}{clamp(green):02x}{clamp(blue):02x}"


def mix(first: str, second: str, amount: float) -> str:
    """`amount` of `second` blended into `first` (0 keeps `first`)."""
    amount = max(0.0, min(1.0, amount))
    a, b = _rgb(first), _rgb(second)
    return _hex(*(a[i] + (b[i] - a[i]) * amount for i in range(3)))


def darken(color: str, amount: float) -> str:
    return mix(color, "#000000", amount)


def lighten(color: str, amount: float) -> str:
    return mix(color, "#ffffff", amount)


def stable_choice(key: str, options: Sequence):
    """Pick one option from a key. Stable across runs, unlike hash()."""
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return options[digest[0] % len(options)]


# Flat, slightly muted tones that sit well together on a 2D frame.
COLOR_WORDS: Dict[str, str] = {
    "black": "#26282b", "white": "#f3f1ea", "grey": "#8d9196", "gray": "#8d9196",
    "silver": "#b8bcc2", "brown": "#7a4f32", "tan": "#c29a6b", "beige": "#d8c3a0",
    "cream": "#efe4c8", "khaki": "#b3a073", "red": "#c23b32", "maroon": "#7d2530",
    "crimson": "#a62a35", "orange": "#e07b2f", "saffron": "#e8902d", "yellow": "#e8c53d",
    "golden": "#d9a93a", "gold": "#d9a93a", "green": "#4d8a4f", "olive": "#6f7a3d",
    "teal": "#2f8686", "turquoise": "#3fa7a3", "blue": "#3a6fb0", "navy": "#233a63",
    "indigo": "#3b3f8c", "purple": "#76479b", "violet": "#7f5aa8", "pink": "#dd7fa0",
    "rose": "#d46a86", "magenta": "#b83b84",
    # Bengali
    "কালো": "#26282b", "সাদা": "#f3f1ea", "ধূসর": "#8d9196", "বাদামি": "#7a4f32",
    "লাল": "#c23b32", "কমলা": "#e07b2f", "হলুদ": "#e8c53d", "সবুজ": "#4d8a4f",
    "নীল": "#3a6fb0", "বেগুনি": "#76479b", "গোলাপি": "#dd7fa0",
}

# Longest words first so that "maroon" is not read as a shorter word inside it.
_COLOR_PATTERN = re.compile(
    "(" + "|".join(sorted((re.escape(w) for w in COLOR_WORDS), key=len, reverse=True)) + ")",
    re.IGNORECASE,
)


def find_colors(text: str) -> List[str]:
    """Colour words in `text`, in reading order, without repeats."""
    seen: List[str] = []
    for match in _COLOR_PATTERN.finditer(text or ""):
        word = match.group(1).lower()
        if word not in seen:
            seen.append(word)
    return seen


def color_hex(word: str) -> str:
    return COLOR_WORDS[word.lower()]
