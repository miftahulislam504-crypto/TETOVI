"""Turn one piece of text into one processed audio segment with per-sentence timing."""
from dataclasses import dataclass, field
from typing import List, Optional

from app.tts.base import Direction, TTSEngine, TTSSynthesisError
from app.voice_engine.audio import AudioProcessor, concat, wav_duration
from app.voice_engine.emotion import Prosody
from app.voice_engine.speech import SpeechPrep
from app.voice_engine.text import chunk_text, gap_extra, normalize_text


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
    # Phase 12: what was really said, and the facts the audio check needs.
    spoken: str = ""            # the text handed to the voice (numbers in words, dictionary applied)
    speech_seconds: float = 0.0  # time the voice spoke, without the gaps added between sentences
    gap_seconds: float = 0.0
    unknown_english: List[str] = field(default_factory=list)
    digits_left: List[str] = field(default_factory=list)


def synthesize_segment(engine: TTSEngine, processor: AudioProcessor, text: str,
                       language: str, prosody: Prosody, direction: Optional[Direction] = None,
                       speech: Optional[SpeechPrep] = None) -> SegmentAudio:
    """Speak `text` one chunk at a time and join the chunks with sentence gaps.

    Each chunk is processed on its own, so the chunk timings are measured, not estimated.
    Segment pauses (before/after) are not included; the scene mix adds them. An engine that acts
    emotion itself (`native_emotion`) is given `direction` as well.

    The chunk texts (and so the subtitles) are the author's words. When `speech` is given, the voice is
    asked for the *spoken* form of each chunk instead (numbers in words, dictionary spellings); a chunk
    whose spoken form is too long for the engine is spoken in pieces that share the chunk's time span.
    A question or an ellipsis is followed by a slightly longer pause (Phase 12.5).
    """
    normalized = normalize_text(text, language)
    chunks = chunk_text(normalized, engine.max_chars) if normalized else []
    if not chunks:
        raise EmptyTextError("There is no speakable text in this segment.")

    parts, timings, cursor = [], [], 0.0
    spoken_chunks, unknown, digits = [], [], []
    speech_seconds = gap_seconds = 0.0
    for number, chunk in enumerate(chunks, start=1):
        if speech is not None:
            report = speech.inspect(chunk)
            spoken = report.spoken
            unknown.extend(w for w in report.unknown_english if w not in unknown)
            digits.extend(d for d in report.digits_left if d not in digits)
        else:
            spoken = chunk
        spoken_chunks.append(spoken)
        pieces = chunk_text(spoken, engine.max_chars) if len(spoken) > engine.max_chars else [spoken]
        chunk_parts, chunk_length = [], 0.0
        for index, piece in enumerate(pieces):
            try:
                if direction is not None and getattr(engine, "native_emotion", False):
                    raw = engine.synthesize(piece, direction=direction)
                else:
                    raw = engine.synthesize(piece)
            except TTSSynthesisError as exc:
                raise TTSSynthesisError(f"Sentence {number} of {len(chunks)}: {exc}") from exc
            processed = processor.process(raw, prosody)
            length = wav_duration(processed)
            chunk_parts.append(processed)
            chunk_length += length
            speech_seconds += length
            if index < len(pieces) - 1:
                chunk_parts.append(prosody.sentence_gap)
                chunk_length += prosody.sentence_gap
                gap_seconds += prosody.sentence_gap
        parts.extend(chunk_parts)
        timings.append(ChunkTiming(text=chunk, start=round(cursor, 3), end=round(cursor + chunk_length, 3)))
        cursor += chunk_length
        if number < len(chunks):
            gap = prosody.sentence_gap + gap_extra(chunk)
            parts.append(gap)
            cursor += gap
            gap_seconds += gap
    wav = concat(parts)
    return SegmentAudio(wav=wav, duration=wav_duration(wav), chunks=timings, spoken=" ".join(spoken_chunks),
                        speech_seconds=speech_seconds, gap_seconds=gap_seconds,
                        unknown_english=unknown, digits_left=digits)
