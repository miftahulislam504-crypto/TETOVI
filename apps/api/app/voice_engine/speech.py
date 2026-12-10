"""From the text a viewer reads to the text a voice should say (Phase 12.1).

The storyboard keeps the author's exact words; subtitles show them. A TTS voice, though, cannot say
"২টা" or "My Life, My Rules" well. So there are two texts: the *display* text (never changed) and the
*spoken* text built here, just before the voice is asked. Nothing is guessed silently:

* digits become Bengali words ("রাত ২টা" -> "রাত দুইটা", "৫০%" -> "পঞ্চাশ শতাংশ", "২:৩০" -> "দুইটা ত্রিশ");
* a word or phrase found in the pronunciation dictionary is replaced by its spoken spelling;
* a Latin word that is NOT in the dictionary is left as it is and reported, so the user can add it.
  Nobody can transliterate any English word into Bengali reliably, and a wrong guess would be a
  mispronunciation nobody asked for.

Only Bengali text is prepared. English text is passed through (apart from markup).
"""
import re
from dataclasses import dataclass, field
from typing import Callable, List, Optional

from app.voice_engine.numbers_bn import (
    UNDER_100, decimal_words, number_words, parse_int, to_ascii_digits,
)
from app.voice_engine.pronunciation import Pronunciation

ENGLISH_PHONETIC = "phonetic"  # say English words through the dictionary (the default)
ENGLISH_AS_IS = "as_is"        # hand English words to the voice untouched
ENGLISH_POLICIES = (ENGLISH_PHONETIC, ENGLISH_AS_IS)
DEFAULT_ENGLISH_POLICY = ENGLISH_PHONETIC
SPEECH_VERSION = 1  # bump when the way text is prepared changes, so old audio is seen as outdated

_BN_LETTERS = "\u0980-\u09FF"
_TIME = re.compile(r"(?<!\d)(?<!\d[:.,])(\d{1,2}):(\d{2})(?!\d|:\d)")
_PERCENT = re.compile(r"(?<!\d)(?<!\d[.,])(\d[\d,]*(?:\.\d+)?)\s*%")
_DECIMAL = re.compile(r"(?<!\d)(?<!\d[.,])(\d+)\.(\d+)(?!\d|\.\d)")
_NUMBER = re.compile(rf"(?<!\d)(?<!\d[.,])(\d[\d,]*\d|\d)(?!\d|\.\d)([{_BN_LETTERS}]*)")
_LATIN_WORD = re.compile(r"[A-Za-z][A-Za-z'\u2019-]*")
_DIGIT = re.compile(r"[0-9\u09E6-\u09EF]+")


@dataclass(frozen=True)
class SpeechReport:
    spoken: str
    unknown_english: List[str] = field(default_factory=list)  # Latin words the dictionary does not know
    digits_left: List[str] = field(default_factory=list)      # numbers that could not be turned into words
    dictionary_hits: List[str] = field(default_factory=list)


def _time_words(match: "re.Match") -> str:
    hour_text, minute_text = to_ascii_digits(match.group(1)), to_ascii_digits(match.group(2))
    hour, minute = int(hour_text), int(minute_text)
    if not 1 <= hour <= 24 or minute > 59:
        return match.group(0)  # not a clock time; left for the report
    words = f"{UNDER_100[hour]}টা"
    return words if minute == 0 else f"{words} {UNDER_100[minute]}"


def _percent_words(match: "re.Match") -> str:
    token = to_ascii_digits(match.group(1))
    if "." in token:
        whole, fraction = token.split(".", 1)
        whole_value = parse_int(whole)
        return match.group(0) if whole_value is None else f"{decimal_words(whole.replace(',', ''), fraction)} শতাংশ"
    value = parse_int(token)
    return match.group(0) if value is None else f"{number_words(value)} শতাংশ"


def _decimal_words(match: "re.Match") -> str:
    whole, fraction = to_ascii_digits(match.group(1)), to_ascii_digits(match.group(2))
    value = parse_int(whole)
    return match.group(0) if value is None else decimal_words(whole, fraction)


def _number_words(match: "re.Match") -> str:
    value = parse_int(match.group(1))
    if value is None:
        return match.group(0)
    return number_words(value) + match.group(2)  # a suffix such as টা or জন stays attached


def numbers_to_words(text: str) -> str:
    """Bengali words for the numbers in `text` (Bengali or ASCII digits)."""
    text = _TIME.sub(_time_words, text)
    text = _PERCENT.sub(_percent_words, text)
    text = _DECIMAL.sub(_decimal_words, text)
    return _NUMBER.sub(_number_words, text)


class SpeechPrep:
    """Turns display text into spoken text with one fixed set of choices. Hashable by `signature`."""

    def __init__(self, language: str, english_words: str = DEFAULT_ENGLISH_POLICY,
                 pronunciation: Optional[Pronunciation] = None):
        if english_words not in ENGLISH_POLICIES:
            raise ValueError(f"english_words must be one of: {', '.join(ENGLISH_POLICIES)}.")
        self.language = language
        self.english_words = english_words
        self.pronunciation = pronunciation or Pronunciation()

    def inspect(self, text: str) -> SpeechReport:
        if self.language != "bn":
            return SpeechReport(spoken=text)
        hits: List[str] = []
        if self.english_words == ENGLISH_PHONETIC:
            text, hits = self.pronunciation.apply(text)
        text = numbers_to_words(text)
        unknown = []
        if self.english_words == ENGLISH_PHONETIC:
            unknown = list(dict.fromkeys(_LATIN_WORD.findall(text)))
        left = list(dict.fromkeys(_DIGIT.findall(text)))
        return SpeechReport(spoken=text, unknown_english=unknown, digits_left=left, dictionary_hits=hits)

    def apply(self, text: str) -> str:
        return self.inspect(text).spoken

    @property
    def signature(self) -> str:
        """Changes whenever a change of settings or dictionary could change what is said."""
        return f"{SPEECH_VERSION}|{self.language}|{self.english_words}|{self.pronunciation.fingerprint()}"


def passthrough() -> Callable[[str], str]:
    return lambda text: text
