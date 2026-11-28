"""Phase 7 lip-sync: amplitude-driven mouth letters from a WAV file."""
import io
import math
import tempfile
import unittest
import wave
from array import array
from pathlib import Path

from app.voice_engine import lipsync
from app.voice_engine.lipsync import LipSyncError, analyse_file, analyse_wav, lipsync_for_scene

RATE = 24000


def wav(samples, rate=RATE, channels=1, width=2):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(width)
        out.setframerate(rate)
        out.writeframes(samples.tobytes() if hasattr(samples, "tobytes") else samples)
    return buffer.getvalue()


def tone(seconds, amplitude=0.5, frequency=220.0, rate=RATE):
    return [amplitude * math.sin(2 * math.pi * frequency * i / rate) for i in range(int(seconds * rate))]


def pcm(values):
    return array("h", (int(max(-1.0, min(1.0, v)) * 32767) for v in values))


def speech_like(bursts, burst=0.18, gap=0.12, amplitude=0.5):
    """Syllable-like bursts separated by short pauses."""
    values = []
    for _ in range(bursts):
        values += tone(burst, amplitude)
        values += [0.0] * int(gap * RATE)
    return values


class AnalyseTests(unittest.TestCase):
    def test_silence_keeps_the_mouth_closed(self):
        letters = analyse_wav(wav(pcm([0.0] * RATE)))
        self.assertEqual(set(letters), {"x"})
        self.assertEqual(len(letters), lipsync.FPS)

    def test_a_loud_steady_voice_opens_the_mouth_wide(self):
        letters = analyse_wav(wav(pcm(tone(1.0, 0.6))))
        self.assertGreater(letters.count("w"), len(letters) * 0.8)

    def test_one_letter_per_step_and_only_known_letters(self):
        letters = analyse_wav(wav(pcm(speech_like(5))))
        self.assertEqual(len(letters), math.ceil(5 * 0.30 * lipsync.FPS))  # five syllables of 0.30 s
        self.assertLessEqual(set(letters), set("xsmw"))

    def test_syllables_open_and_close_the_mouth(self):
        letters = analyse_wav(wav(pcm(speech_like(6, gap=0.30))))
        self.assertIn("x", letters)
        self.assertTrue(set(letters) & set("mw"))
        closes = sum(1 for a, b in zip(letters, letters[1:]) if a != "x" and b == "x")
        self.assertGreaterEqual(closes, 4)

    def test_quick_syllables_dip_without_shutting(self):
        letters = analyse_wav(wav(pcm(speech_like(6, gap=0.12))))
        self.assertIn("w", letters)
        self.assertTrue(set(letters) & set("sm"))  # the mouth narrows between syllables
        self.assertEqual(sum(1 for a, b in zip(letters, letters[1:]) if a != b) >= 8, True)

    def test_a_pause_closes_the_mouth(self):
        values = tone(0.6, 0.5) + [0.0] * int(0.8 * RATE) + tone(0.6, 0.5)
        letters = analyse_wav(wav(pcm(values)))
        middle = letters[int(1.0 * lipsync.FPS):int(1.2 * lipsync.FPS)]
        self.assertEqual(set(middle), {"x"})

    def test_the_mouth_closes_over_a_few_steps_not_at_once(self):
        values = tone(0.6, 0.5) + [0.0] * int(0.8 * RATE)
        letters = analyse_wav(wav(pcm(values)))
        end_of_tone = int(0.6 * lipsync.FPS)
        self.assertNotEqual(letters[end_of_tone], "x")

    def test_a_quiet_voice_still_moves_the_mouth(self):
        loud = analyse_wav(wav(pcm(speech_like(4, amplitude=0.6))))
        quiet = analyse_wav(wav(pcm(speech_like(4, amplitude=0.03))))
        self.assertEqual(loud, quiet)  # judged against the segment's own level

    def test_a_soft_passage_opens_less_than_a_loud_one(self):
        values = tone(0.6, 0.6) + tone(0.6, 0.06)
        letters = analyse_wav(wav(pcm(values)))
        loud, soft = letters[3:12], letters[18:28]
        order = {"x": 0, "s": 1, "m": 2, "w": 3}
        self.assertGreater(sum(order[c] for c in loud) / len(loud), sum(order[c] for c in soft) / len(soft))

    def test_a_single_step_flicker_is_smoothed(self):
        self.assertEqual("".join(lipsync._steady(list("wwmww"))), "wwwww")
        self.assertEqual("".join(lipsync._steady(list("wwmmww"))), "wwmmww")

    def test_stereo_is_analysed_from_one_channel(self):
        mono = pcm(tone(0.5, 0.5))
        stereo = array("h")
        for v in mono:
            stereo.extend([v, v])
        self.assertEqual(analyse_wav(wav(stereo, channels=2)), analyse_wav(wav(mono)))

    def test_other_sample_rates_work(self):
        values = tone(1.0, 0.5, rate=16000)
        self.assertEqual(len(analyse_wav(wav(pcm(values), rate=16000))), lipsync.FPS)

    def test_empty_audio_is_empty(self):
        self.assertEqual(analyse_wav(wav(array("h"))), "")

    def test_bad_audio_is_refused_in_plain_words(self):
        with self.assertRaisesRegex(LipSyncError, "not a readable WAV"):
            analyse_wav(b"not a wav file")
        with self.assertRaisesRegex(LipSyncError, "16-bit"):
            analyse_wav(wav(bytes([128] * 800), width=1))

    def test_the_same_audio_always_gives_the_same_letters(self):
        data = wav(pcm(speech_like(5)))
        self.assertEqual(analyse_wav(data), analyse_wav(data))


class FileCacheTests(unittest.TestCase):
    def test_a_changed_file_is_analysed_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.wav"
            path.write_bytes(wav(pcm([0.0] * RATE)))
            self.assertEqual(set(analyse_file(path)), {"x"})
            path.write_bytes(wav(pcm(tone(1.5, 0.6))))
            self.assertIn("w", analyse_file(path))


class SceneEntryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "s2.wav").write_bytes(wav(pcm(speech_like(4))))

    def segments(self):
        return [
            {"id": "s1", "kind": "narration", "speaker_id": "narrator", "start": 0.0, "end": 2.0},
            {"id": "s2", "kind": "dialogue", "speaker_id": "nila", "start": 2.0, "end": 3.2},
        ]

    def test_only_dialogue_gets_a_mouth(self):
        entries = lipsync_for_scene(self.segments(), lambda sid: self.root / f"{sid}.wav" if sid == "s2" else None)
        self.assertEqual([e["segment_id"] for e in entries], ["s2"])
        entry = entries[0]
        self.assertEqual((entry["speaker_id"], entry["start"], entry["end"], entry["fps"]), ("nila", 2.0, 3.2, lipsync.FPS))

    def test_letters_never_run_past_the_segment(self):
        entry = lipsync_for_scene(self.segments(), lambda sid: self.root / "s2.wav")[0]
        self.assertLessEqual(len(entry["frames"]), int(round(1.2 * lipsync.FPS)))

    def test_a_missing_file_is_skipped(self):
        self.assertEqual(lipsync_for_scene(self.segments(), lambda sid: None), [])


if __name__ == "__main__":
    unittest.main()
