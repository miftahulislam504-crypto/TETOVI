"""Lip-sync: how wide a mouth is open at every moment of a voice segment.

The mouth follows the loudness of the voice. Loud stretches open it wide, quiet speech opens
it a little, and a pause closes it. This is the classic "amplitude" method: it needs no model
and runs offline, and it makes a mouth that moves when the voice moves. It does not know
which sound is being said, so it never shows "oo" or "ee" shapes, and a long vowel and a
shout look alike.

The result is one letter per video-rate step:

    x  rest (closed, or the expression's own mouth)      m  mid open
    s  small open                                        w  wide open

Standard library only. The analysis runs when a render package is made, never on the
renderer, so a GitHub runner only has to read the letters.
"""
import io
import math
import wave
from array import array
from typing import Dict, List, Optional, Tuple

FPS = 25                     # mouth steps per second; the renderer looks the step up for each video frame
SILENCE_DB = -52.0           # a step quieter than this is silence
OPEN_RANGE_DB = 22.0         # loudness range, below the segment's own loud level, that moves the mouth
REST_BELOW = 0.14            # openness (0..1) under which the mouth is closed
SMALL_BELOW = 0.38
WIDE_FROM = 0.68
RELEASE = 0.55               # how much of the opening is kept from one step to the next (slow close)
LOUD_PERCENTILE = 0.90


class LipSyncError(ValueError):
    """The audio cannot be analysed."""


def _read_mono(wav_bytes: bytes) -> Tuple[array, int]:
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as source:
            channels, width, rate = source.getnchannels(), source.getsampwidth(), source.getframerate()
            data = source.readframes(source.getnframes())
    except (wave.Error, EOFError) as exc:
        raise LipSyncError(f"The audio is not a readable WAV file: {exc}") from exc
    if width != 2:
        raise LipSyncError("Only 16-bit audio can be analysed.")
    samples = array("h")
    samples.frombytes(data[: len(data) - len(data) % 2])
    if channels > 1:
        samples = samples[::channels]
    return samples, rate


def _step_levels(samples: array, rate: int) -> List[float]:
    """Loudness of each step in dB relative to full scale; SILENCE_DB-ish when quiet."""
    size = max(1, rate // FPS)
    levels = []
    for first in range(0, len(samples), size):
        block = samples[first:first + size]
        energy = sum(v * v for v in block) / len(block)
        rms = math.sqrt(energy) / 32768.0
        levels.append(20.0 * math.log10(rms) if rms > 1e-6 else -120.0)
    return levels


def _openness(levels: List[float]) -> List[float]:
    """0 (closed) to 1 (as wide as this segment gets), relative to the segment's own loud level."""
    voiced = sorted(level for level in levels if level > SILENCE_DB)
    if not voiced:
        return [0.0] * len(levels)
    loud = voiced[min(len(voiced) - 1, int(len(voiced) * LOUD_PERCENTILE))]
    floor = loud - OPEN_RANGE_DB
    opened, kept = [], 0.0
    for level in levels:
        raw = 0.0 if level <= SILENCE_DB else max(0.0, min(1.0, (level - floor) / OPEN_RANGE_DB))
        kept = max(raw, kept * RELEASE)  # opens at once, closes over a few steps
        opened.append(kept)
    return opened


def _letter(value: float) -> str:
    if value < REST_BELOW:
        return "x"
    if value < SMALL_BELOW:
        return "s"
    return "w" if value >= WIDE_FROM else "m"


def _steady(letters: List[str]) -> List[str]:
    """A shape that lasts a single step between two equal neighbours is a flicker, not speech."""
    out = list(letters)
    for i in range(1, len(letters) - 1):
        if letters[i - 1] == letters[i + 1] != letters[i]:
            out[i] = letters[i - 1]
    return out


def analyse_wav(wav_bytes: bytes) -> str:
    """The mouth letters for one WAV file, one per 1/FPS seconds."""
    samples, rate = _read_mono(wav_bytes)
    if rate <= 0:
        raise LipSyncError("The audio has no sample rate.")
    if len(samples) == 0:
        return ""
    return "".join(_steady([_letter(v) for v in _openness(_step_levels(samples, rate))]))


# The same segment is analysed for the overview, for every render and for every "is this render
# still current" check, so the answer is kept for as long as the file stays as it is.
_CACHE: Dict[Tuple[str, int, int], str] = {}
_CACHE_LIMIT = 256


def analyse_file(path) -> str:
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    cached = _CACHE.get(key)
    if cached is None:
        cached = analyse_wav(path.read_bytes())
        if len(_CACHE) >= _CACHE_LIMIT:
            _CACHE.clear()
        _CACHE[key] = cached
    return cached


def entry_for(segment_id: str, speaker_id: str, start: float, end: float, frames: str) -> dict:
    """A lip-sync entry as stored in a render package (see visual_engine/rig.py)."""
    return {"segment_id": segment_id, "speaker_id": speaker_id, "start": round(start, 3),
            "end": round(end, 3), "fps": FPS, "frames": frames}


def lipsync_for_scene(voice_segments: List[dict], resolve_wav) -> List[dict]:
    """Lip-sync entries for the spoken lines of one scene.

    `voice_segments` are the scene's entries of the timeline's voice track (absolute times).
    `resolve_wav(segment_id)` returns the Path of that segment's WAV, or None. Narration has no
    face on screen, so only dialogue is analysed.
    """
    entries = []
    for segment in voice_segments:
        if segment["kind"] != "dialogue":
            continue
        path: Optional[object] = resolve_wav(segment["id"])
        if path is None:
            continue
        frames = analyse_file(path)
        # Trailing silence is trimmed by the segment span, so the letters never run past `end`.
        count = max(1, int(round((segment["end"] - segment["start"]) * FPS)))
        entries.append(entry_for(segment["id"], segment["speaker_id"], segment["start"], segment["end"],
                                 frames[:count]))
    return entries
