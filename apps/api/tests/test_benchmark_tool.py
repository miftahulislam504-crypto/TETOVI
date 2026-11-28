import tempfile
import unittest
from pathlib import Path

from app.tts.registry import BUILTIN_VOICES, VoiceRegistry
from tools.benchmark_tts import SENTENCES, run_benchmark


class BenchmarkToolTests(unittest.TestCase):
    def test_report_and_audio_files_are_written(self):
        registry = VoiceRegistry(list(BUILTIN_VOICES))
        with tempfile.TemporaryDirectory() as tmp:
            report = run_benchmark(registry, "placeholder-bn", Path(tmp))
            text = report.read_text(encoding="utf-8")
            self.assertEqual(len(list(Path(tmp).glob("*.wav"))), len(SENTENCES["bn"]))
            self.assertIn("| Pronunciation | Naturalness |", text)
            self.assertIn("| plain |", text)
            self.assertNotIn("আজ সকালে", text)  # the table lists case labels, not the sentences
            self.assertEqual(text.count("\n| "), len(SENTENCES["bn"]) + 2)

    def test_unknown_voice_stops_with_a_message(self):
        with self.assertRaises(SystemExit):
            run_benchmark(VoiceRegistry(list(BUILTIN_VOICES)), "ghost", Path(tempfile.gettempdir()))

    def test_every_language_has_test_sentences(self):
        self.assertEqual(set(SENTENCES), {"bn", "en"})
        self.assertGreaterEqual(len(SENTENCES["bn"]), 6)


if __name__ == "__main__":
    unittest.main()
