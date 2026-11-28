"""Development stand-in engine. It does NOT produce speech.

It emits one short tone burst per word, so durations scale with the text. That lets the
whole pipeline (chunking, prosody, merge, timing, subtitles, preview) run and be tested
without a speech model. Never use it for a real video.
"""
import io
import math
import wave
from array import array

from app.tts.base import TTSHealth, TTSSynthesisError, VoiceSpec

SAMPLE_RATE = 22050  # deliberately not the pipeline rate, so resampling is exercised
SECONDS_PER_CHAR = 0.055
WORD_GAP_SECONDS = 0.05
EDGE_SILENCE_SECONDS = 0.15  # leading and trailing silence, so trimming is exercised


class PlaceholderEngine:
    max_chars = 300

    def __init__(self, voice: VoiceSpec):
        self.voice = voice

    def health(self) -> TTSHealth:
        return TTSHealth(available=True, detail="Tone generator for development. Not speech.")

    def synthesize(self, text: str) -> bytes:
        words = text.split()
        if not words:
            raise TTSSynthesisError("There is no text to speak.")
        samples = array("h")
        samples.extend([0] * int(SAMPLE_RATE * EDGE_SILENCE_SECONDS))
        for word in words:
            frequency = 160 + (sum(ord(ch) for ch in word) % 140)
            count = max(int(SAMPLE_RATE * SECONDS_PER_CHAR * len(word)), SAMPLE_RATE // 20)
            fade = max(count // 10, 1)
            for i in range(count):
                envelope = min(1.0, i / fade, (count - i) / fade)
                value = 0.25 * envelope * math.sin(2 * math.pi * frequency * i / SAMPLE_RATE)
                samples.append(int(value * 32767))
            samples.extend([0] * int(SAMPLE_RATE * WORD_GAP_SECONDS))
        samples.extend([0] * int(SAMPLE_RATE * EDGE_SILENCE_SECONDS))
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(SAMPLE_RATE)
            out.writeframes(samples.tobytes())
        return buffer.getvalue()
