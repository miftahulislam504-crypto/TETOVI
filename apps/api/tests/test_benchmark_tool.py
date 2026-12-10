import tempfile
import unittest
from pathlib import Path

from app.tts.registry import BUILTIN_VOICES, VoiceRegistry
from tools.benchmark_tts import CASE_SETS, GOLDEN, SENTENCES, run_benchmark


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

    def test_the_golden_set_is_the_one_the_bake_off_uses(self):
        registry = VoiceRegistry(list(BUILTIN_VOICES))
        with tempfile.TemporaryDirectory() as tmp:
            text = run_benchmark(registry, "placeholder-bn", Path(tmp), "golden").read_text(encoding="utf-8")
            self.assertEqual(len(list(Path(tmp).glob("*.wav"))), len(GOLDEN["bn"]))
        self.assertIn("- Test set: golden", text)
        self.assertIn("| digit in text |", text)   # the digit line is there to test text preparation
        self.assertIn("| english words |", text)
        self.assertIn("Peak memory of this process:", text)  # the bake-off compares memory as well as speed

    def test_the_golden_lines_cover_what_the_story_needs(self):
        labels = [label for label, _ in GOLDEN["bn"]]
        self.assertGreaterEqual(len(labels), 6)
        joined = " ".join(text for _, text in GOLDEN["bn"])
        self.assertTrue(any(ch in joined for ch in "০১২৩৪৫৬৭৮৯"), "a Bengali digit must be tested")
        self.assertRegex(joined, r"[A-Za-z]{2}")  # and English words inside Bengali
        self.assertIn("?", joined)

    def test_the_voice_is_given_the_spoken_text_and_the_report_gives_its_pace(self):
        from app.tts.placeholder import PlaceholderEngine

        heard = []

        class Recording(PlaceholderEngine):
            def synthesize(self, text):
                heard.append(text)
                return super().synthesize(text)

        registry = VoiceRegistry(list(BUILTIN_VOICES), factories={"placeholder": Recording})
        with tempfile.TemporaryDirectory() as tmp:
            text = run_benchmark(registry, "placeholder-bn", Path(tmp), "golden").read_text(encoding="utf-8")
        self.assertTrue(any("রাত দুইটা" in line for line in heard), heard)       # the digit became words
        self.assertTrue(any("মাই লাইফ, মাই রুলস" in line for line in heard), heard)  # the dictionary was applied
        self.assertIn("| Letters/s |", text)
        self.assertRegex(text, r"Median pace: \*\*\d+\.\d letters per second")
        self.assertIn("chars_per_second", text)

    def test_a_set_with_no_lines_for_the_voice_language_stops_with_a_message(self):
        registry = VoiceRegistry(list(BUILTIN_VOICES))
        with self.assertRaises(SystemExit) as ctx:
            run_benchmark(registry, "placeholder-en", Path(tempfile.gettempdir()), "golden")
        self.assertIn("no lines", str(ctx.exception))

    def test_unknown_voice_stops_with_a_message(self):
        with self.assertRaises(SystemExit):
            run_benchmark(VoiceRegistry(list(BUILTIN_VOICES)), "ghost", Path(tempfile.gettempdir()))

    def test_every_language_has_test_sentences(self):
        self.assertEqual(set(SENTENCES), {"bn", "en"})
        self.assertEqual(set(CASE_SETS), {"basic", "golden"})
        self.assertGreaterEqual(len(SENTENCES["bn"]), 6)


if __name__ == "__main__":
    unittest.main()
