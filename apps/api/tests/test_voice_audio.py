import io
import tempfile
import unittest
import wave
from array import array
from pathlib import Path

from app.tts.base import VoiceSpec
from app.tts.placeholder import PlaceholderEngine
from app.voice_engine.audio import (
    TARGET_SAMPLE_RATE, AudioProcessingError, AudioProcessor, FFmpegNotFoundError,
    build_filter, concat, tempo_filters, wav_duration, wav_info, write_atomic,
)
from app.voice_engine.emotion import NEUTRAL, Prosody
from app.voice_engine.mixer import MixItem, mix_scene

PROCESSOR = AudioProcessor()
needs_ffmpeg = unittest.skipUnless(PROCESSOR.available(), "ffmpeg is required")


def speech(text="hello brave new world") -> bytes:
    return PlaceholderEngine(VoiceSpec("p", "p", "placeholder", "en")).synthesize(text)


def peak(wav: bytes) -> int:
    with wave.open(io.BytesIO(wav), "rb") as reader:
        samples = array("h", reader.readframes(reader.getnframes()))
    return max(abs(s) for s in samples)


def tone_wav(seconds: float, rate: int = TARGET_SAMPLE_RATE, amplitude: int = 8000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(array("h", [amplitude if i % 40 < 20 else -amplitude for i in range(int(rate * seconds))]).tobytes())
    return buffer.getvalue()


class FilterTests(unittest.TestCase):
    def test_tempo_filters_stay_inside_atempo_range(self):
        self.assertEqual(tempo_filters(1.0), [])
        self.assertEqual(tempo_filters(1.25), ["atempo=1.2500"])
        self.assertEqual(tempo_filters(0.4), ["atempo=0.5", "atempo=0.8000"])
        self.assertEqual(tempo_filters(3.0), ["atempo=2.0", "atempo=1.5000"])

    def test_neutral_chain_has_no_pitch_tempo_or_gain_steps(self):
        chain = build_filter(NEUTRAL)
        for name in ("asetrate", "atempo", "volume"):
            self.assertNotIn(name, chain)
        self.assertIn("silenceremove", chain)
        self.assertTrue(chain.endswith("alimiter=limit=0.95:level=disabled"))

    def test_pitch_shift_compensates_tempo(self):
        chain = build_filter(Prosody(speed=1.0, pitch=2.0))
        self.assertIn("asetrate=26939", chain)
        self.assertIn("atempo=0.8909", chain)

    def test_speed_and_pitch_combine(self):
        chain = build_filter(Prosody(speed=1.2, pitch=-2.0))
        self.assertIn("asetrate=21382", chain)
        self.assertIn("atempo=1.3469", chain)


class WavHelperTests(unittest.TestCase):
    def test_concat_joins_audio_and_silence(self):
        joined = concat([tone_wav(0.5), 0.25, tone_wav(0.5)])
        self.assertEqual(wav_info(joined)[:3], (1, 2, TARGET_SAMPLE_RATE))
        self.assertAlmostEqual(wav_duration(joined), 1.25, places=3)

    def test_concat_rejects_other_formats(self):
        with self.assertRaises(AudioProcessingError):
            concat([tone_wav(0.2, rate=22050)])

    def test_unreadable_audio_is_an_error(self):
        with self.assertRaises(AudioProcessingError):
            wav_duration(b"not a wav file")

    def test_write_atomic_replaces_the_file_and_leaves_no_temp_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a" / "b.wav"
            write_atomic(path, b"one")
            write_atomic(path, b"two")
            self.assertEqual(path.read_bytes(), b"two")
            self.assertEqual([p.name for p in path.parent.iterdir()], ["b.wav"])


class MixerTests(unittest.TestCase):
    def test_pauses_and_spans(self):
        a, b = tone_wav(1.0), tone_wav(2.0)
        mixed = mix_scene([MixItem(a, 0.1, 0.3), MixItem(b, 0.2, 0.5)])
        # 0.1 + 1.0 | 0.3 + 0.2 gap | 2.0 + 0.5
        self.assertEqual(mixed.spans, [(0.1, 1.1), (1.6, 3.6)])
        self.assertAlmostEqual(mixed.duration, 4.1, places=3)
        self.assertAlmostEqual(wav_duration(mixed.wav), 4.1, places=3)

    def test_single_segment_with_no_pauses(self):
        mixed = mix_scene([MixItem(tone_wav(1.0), 0.0, 0.0)])
        self.assertEqual(mixed.spans, [(0.0, 1.0)])
        self.assertAlmostEqual(mixed.duration, 1.0, places=3)


@needs_ffmpeg
class ProcessorTests(unittest.TestCase):
    def test_output_is_target_format_with_edge_silence_trimmed(self):
        raw = speech()
        out = PROCESSOR.process(raw, NEUTRAL)
        self.assertEqual(wav_info(out)[:3], (1, 2, TARGET_SAMPLE_RATE))
        # The placeholder adds 0.15 s of silence at each end, and the rest is speech.
        self.assertLess(wav_duration(out), wav_duration(raw) - 0.25)
        self.assertGreater(wav_duration(out), 0.5)

    def test_speed_changes_duration(self):
        raw = speech()
        normal = wav_duration(PROCESSOR.process(raw, NEUTRAL))
        slow = wav_duration(PROCESSOR.process(raw, Prosody(speed=0.8)))
        fast = wav_duration(PROCESSOR.process(raw, Prosody(speed=1.25)))
        self.assertAlmostEqual(slow / normal, 1.25, delta=0.04)
        self.assertAlmostEqual(fast / normal, 0.8, delta=0.04)

    def test_pitch_shift_keeps_duration(self):
        raw = speech()
        normal = wav_duration(PROCESSOR.process(raw, NEUTRAL))
        for semitones in (2.0, -2.0):
            shifted = wav_duration(PROCESSOR.process(raw, Prosody(pitch=semitones)))
            self.assertAlmostEqual(shifted / normal, 1.0, delta=0.04, msg=str(semitones))

    def test_gain_changes_loudness_and_limiter_prevents_clipping(self):
        raw = speech()
        base = peak(PROCESSOR.process(raw, NEUTRAL))
        louder = peak(PROCESSOR.process(raw, Prosody(gain_db=3.0)))
        quieter = peak(PROCESSOR.process(raw, Prosody(gain_db=-6.0)))
        self.assertGreater(louder, base)
        self.assertLess(quieter, base * 0.7)
        loud = peak(PROCESSOR.process(tone_wav(1.0, amplitude=30000), Prosody(gain_db=6.0)))
        self.assertLessEqual(loud, 32767 * 0.96)

    def test_slow_speech_below_atempo_floor_still_works(self):
        raw = speech()
        out = PROCESSOR.process(raw, Prosody(speed=0.6, pitch=4.0))
        normal = wav_duration(PROCESSOR.process(raw, NEUTRAL))
        self.assertAlmostEqual(wav_duration(out) / normal, 1 / 0.6, delta=0.08)

    def test_silence_only_audio_is_an_error(self):
        with self.assertRaises(AudioProcessingError):
            PROCESSOR.process(concat([1.0]), NEUTRAL)

    def test_non_wav_input_is_an_error(self):
        with self.assertRaises(AudioProcessingError):
            PROCESSOR.process(b"definitely not audio", NEUTRAL)


class MissingFfmpegTests(unittest.TestCase):
    def test_missing_program_is_reported_clearly(self):
        processor = AudioProcessor(ffmpeg="definitely-not-an-installed-ffmpeg")
        self.assertFalse(processor.available())
        with self.assertRaises(FFmpegNotFoundError):
            processor.process(speech(), NEUTRAL)


if __name__ == "__main__":
    unittest.main()
