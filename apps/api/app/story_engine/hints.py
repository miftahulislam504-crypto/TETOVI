"""Director's hints written inside the story: `[জায়গা: লাইব্রেরি, সময়: বিকেল]`.

Text in square brackets is an instruction to the director, not part of the story: it is never read
aloud. A hint is the most reliable way to get the right place, because the writer says it. It beats
anything the language model guesses (confidence 1.0). A hint that is not understood is kept and shown
as a problem; it is never dropped quietly.
"""
import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

# Hint key (as written) -> what it sets.
KEY_ALIASES = {
    "জায়গা": "location", "স্থান": "location", "লোকেশন": "location", "location": "location",
    "place": "location", "setting": "location",
    "সময়": "time", "time": "time",
    "জিনিস": "props", "জিনিসপত্র": "props", "props": "props", "prop": "props", "object": "props", "objects": "props",
    "ভঙ্গি": "pose", "ভঙ্গী": "pose", "pose": "pose", "gesture": "pose",
    "অভিব্যক্তি": "expression", "expression": "expression", "মুখ": "expression",
    "আবেগ": "emotion", "emotion": "emotion",
    "শব্দ": "sfx", "sfx": "sfx", "sound": "sfx",
    "রূপক": "metaphor", "metaphor": "metaphor",
    "কার্ড": "card", "card": "card",  # a text card for the picture; used by the dialogue engine (Phase 16)
}
# Where a hint holds on: the place and the time stay until another hint changes them.
STICKY_KEYS = ("location", "time")

_BRACKET = re.compile(r"\[([^\[\]\n]*)\]")
_SEPARATORS = re.compile(r"[,;،、]")

_TIME_WORDS = (
    ("dawn", ("ভোর", "ভোরে", "dawn", "daybreak", "early morning")),
    ("morning", ("সকাল", "সকালে", "morning")),
    ("afternoon", ("দুপুর", "দুপুরে", "বিকেল", "বিকেলে", "afternoon", "noon")),
    ("evening", ("সন্ধ্যা", "সন্ধ্যায়", "গোধূলি", "evening", "dusk", "sunset")),
    ("night", ("রাত", "রাতে", "মধ্যরাত", "night", "midnight")),
)


@dataclass(frozen=True)
class Hint:
    key: str                   # a value of KEY_ALIASES, or "unknown"
    values: Tuple[str, ...]    # what was written after the key, split at commas
    raw: str                   # the whole text between the brackets

    @property
    def understood(self) -> bool:
        return self.key != "unknown"


def _split_key(part: str) -> Tuple[Optional[str], str]:
    """`জায়গা: লাইব্রেরি` -> ("location", "লাইব্রেরি"). A part with a colon but a key we do not know
    -> (None, part). A part with no colon -> ("", part)."""
    for colon in (":", "："):
        if colon in part:
            key, value = part.split(colon, 1)
            canonical = KEY_ALIASES.get(key.strip().casefold())
            return (canonical, value.strip()) if canonical else (None, part.strip())
    return "", part.strip()


def parse_hint(raw: str) -> List[Hint]:
    """The hints in the text between one pair of brackets."""
    hints: List[Hint] = []
    current: Optional[str] = None
    values: List[str] = []

    def flush() -> None:
        nonlocal current, values
        if current is not None:
            hints.append(Hint(current, tuple(v for v in values if v), raw))
        current, values = None, []

    for part in _SEPARATORS.split(raw):
        part = part.strip()
        if not part:
            continue
        key, value = _split_key(part)
        if key is None:
            flush()
            hints.append(Hint("unknown", (value,), raw))
        elif key:
            flush()
            current, values = key, [value]
        elif current is not None:
            values.append(value)
        else:
            hints.append(Hint("unknown", (value,), raw))
    flush()
    if not hints and raw.strip():
        hints.append(Hint("unknown", (raw.strip(),), raw))
    return hints


def extract_hints(text: str) -> Tuple[str, List[Hint]]:
    """The text without any `[...]` group, and the hints that were in it. Spacing around a removed group is tidied."""
    hints: List[Hint] = []

    def take(match: "re.Match") -> str:
        hints.extend(parse_hint(match.group(1)))
        return " "

    if "[" not in text:
        return text, hints
    cleaned = _BRACKET.sub(take, text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([,।?!.;:])", r"\1", cleaned)
    return cleaned.strip(), hints


def resolve_time(text: str) -> Optional[str]:
    """A time of day from a word like "বিকেল" or "night", or None."""
    lowered = text.strip().casefold()
    for value, words in _TIME_WORDS:
        if any(lowered == word or lowered.startswith(word) for word in words):
            return value
    for value, words in _TIME_WORDS:
        if any(word in lowered for word in words):
            return value
    return None
