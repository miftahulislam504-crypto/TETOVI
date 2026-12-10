"""Subtitle cues and SRT output from measured chunk timings."""
import re
from dataclasses import dataclass
from typing import Iterable, List

MAX_CUE_CHARS = 84
LINE_CHARS = 42
_SOFT_BREAK = re.compile(r"(?<=[,;:])\s+")


@dataclass(frozen=True)
class TimedChunk:
    text: str
    start: float  # absolute seconds in the video narration
    end: float


@dataclass(frozen=True)
class Cue:
    index: int
    start: float
    end: float
    text: str  # may contain one line break


def _pieces(text: str, max_chars: int) -> List[str]:
    """Split text into pieces of at most max_chars, preferring commas, then spaces."""
    if len(text) <= max_chars:
        return [text]
    pieces, current = [], ""
    for clause in _SOFT_BREAK.split(text):
        for word in clause.split():
            candidate = f"{current} {word}".strip()
            if len(candidate) <= max_chars or not current:
                current = candidate
            else:
                pieces.append(current)
                current = word
        if current and clause.rstrip().endswith((",", ";", ":")) and len(current) > max_chars // 2:
            pieces.append(current)
            current = ""
    if current:
        pieces.append(current)
    return pieces


def wrap_lines(text: str, line_chars: int = LINE_CHARS) -> str:
    """Break a long cue into two balanced lines at the space nearest the middle."""
    if len(text) <= line_chars or " " not in text:
        return text
    middle = len(text) / 2
    best = min((i for i, ch in enumerate(text) if ch == " "), key=lambda i: abs(i - middle))
    return text[:best] + "\n" + text[best + 1:]


def build_cues(chunks: Iterable[TimedChunk], max_chars: int = MAX_CUE_CHARS,
               line_chars: int = LINE_CHARS) -> List[Cue]:
    """One cue per sentence chunk. A chunk longer than max_chars is split, and its time is
    shared between the pieces in proportion to their length."""
    cues: List[Cue] = []
    for chunk in chunks:
        text = chunk.text.strip()
        if not text or chunk.end <= chunk.start:
            continue
        pieces = _pieces(text, max_chars)
        total = sum(len(p) for p in pieces)
        cursor = chunk.start
        for number, piece in enumerate(pieces):
            share = (chunk.end - chunk.start) * len(piece) / total
            end = chunk.end if number == len(pieces) - 1 else cursor + share
            cues.append(Cue(index=len(cues) + 1, start=cursor, end=end, text=wrap_lines(piece, line_chars)))
            cursor = end
    return cues


def srt_timestamp(seconds: float) -> str:
    millis = int(round(max(seconds, 0.0) * 1000))
    hours, rest = divmod(millis, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def format_srt(cues: Iterable[Cue]) -> str:
    blocks = [
        f"{cue.index}\n{srt_timestamp(cue.start)} --> {srt_timestamp(cue.end)}\n{cue.text}\n"
        for cue in cues
    ]
    return "\n".join(blocks)


def word_timings(text: str, start: float, end: float) -> List[tuple]:
    """(word, start, end) for each word of a cue. The cue's time is shared by letter count.

    A local voice does not say when each word is spoken, so this is an estimate: close for an even pace,
    off where the voice stretches one word. (Forced alignment against the audio would be exact; it is not
    available here.) The times always add up to the cue's own start and end.
    """
    words = text.split()
    if not words or end <= start:
        return []
    weights = [max(len(word), 1) for word in words]
    total = sum(weights)
    result, cursor = [], start
    for number, (word, weight) in enumerate(zip(words, weights)):
        stop = end if number == len(words) - 1 else cursor + (end - start) * weight / total
        result.append((word, cursor, stop))
        cursor = stop
    return result
