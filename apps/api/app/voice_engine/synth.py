"""Turn one piece of text into one processed audio segment with per-sentence timing."""
from dataclasses import dataclass
from typing import List, Optional

from app.tts.base import Direction, TTSEngine, TTSSynthesisError
from app.voice_engine.audio import AudioProcessor, concat, wav_duration
from app.voice_engine.emotion import Prosody
from app.voice_engine.text import chunk_text, normalize_text


class EmptyTextError(Exception):
    """Nothing speakable is left after normalizing the text."""


@dataclass(frozen=True)
class ChunkTiming:
    text: str
    start: float  # seconds from the start of the segment
    end: float


@dataclass(frozen=True)
class SegmentAudio:
    wav: bytes
    duration: float
    chunks: List[ChunkTiming]


def synthesize_segment(engine: TTSEngine, processor: AudioProcessor, text: str,
                       language: str, prosody: Prosody, direction: Optional[Direction] = None) -> SegmentAudio:
    """Speak `text` one chunk at a time and join the chunks with sentence gaps.

    Each chunk is processed on its own, so the chunk timings are measured, not estimated.
    Segment pauses (before/after) are not included; the scene mix adds them. An engine that acts
    emotion itself (`native_emotion`) is given `direction` as well.
    """
    normalized = normalize_text(text, language)
    chunks = chunk_text(normalized, engine.max_chars) if normalized else []
    if not chunks:
        raise EmptyTextError("There is no speakable text in this segment.")

    parts, timings, cursor = [], [], 0.0
    for number, chunk in enumerate(chunks, start=1):
        try:
            if direction is not None and getattr(engine, "native_emotion", False):
                raw = engine.synthesize(chunk, direction=direction)
            else:
                raw = engine.synthesize(chunk)
        except TTSSynthesisError as exc:
            raise TTSSynthesisError(f"Sentence {number} of {len(chunks)}: {exc}") from exc
        processed = processor.process(raw, prosody)
        length = wav_duration(processed)
        parts.append(processed)
        timings.append(ChunkTiming(text=chunk, start=round(cursor, 3), end=round(cursor + length, 3)))
        cursor += length
        if number < len(chunks):
            parts.append(prosody.sentence_gap)
            cursor += prosody.sentence_gap
    wav = concat(parts)
    return SegmentAudio(wav=wav, duration=wav_duration(wav), chunks=timings)
