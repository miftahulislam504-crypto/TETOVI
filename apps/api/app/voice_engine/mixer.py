"""Merge the segments of one scene into a single narration track."""
from dataclasses import dataclass
from typing import List, Tuple

from app.voice_engine.audio import concat, wav_duration


@dataclass(frozen=True)
class MixItem:
    wav: bytes
    pause_before: float
    pause_after: float


@dataclass(frozen=True)
class SceneMix:
    wav: bytes
    duration: float
    # (start, end) of each segment's speech, in seconds from the start of the scene
    spans: List[Tuple[float, float]]


def mix_scene(items: List[MixItem]) -> SceneMix:
    """Place segments one after another.

    The silence between two segments is the first one's pause_after plus the next one's
    pause_before. The scene starts with the first pause_before and ends with the last
    pause_after.
    """
    parts, spans, cursor = [], [], 0.0
    for index, item in enumerate(items):
        gap = item.pause_before + (items[index - 1].pause_after if index > 0 else 0.0)
        if gap > 0:
            parts.append(gap)
            cursor += gap
        length = wav_duration(item.wav)
        parts.append(item.wav)
        spans.append((round(cursor, 3), round(cursor + length, 3)))
        cursor += length
    if items and items[-1].pause_after > 0:
        parts.append(items[-1].pause_after)
        cursor += items[-1].pause_after
    wav = concat(parts)
    return SceneMix(wav=wav, duration=wav_duration(wav), spans=spans)
