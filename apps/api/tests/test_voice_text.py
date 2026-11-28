import unittest

from app.voice_engine.text import chunk_text, normalize_text, split_sentences


class NormalizeTextTests(unittest.TestCase):
    def test_collapses_whitespace_and_adds_final_stop(self):
        self.assertEqual(normalize_text("  The   river\n was wide  ", "en"), "The river was wide.")

    def test_bengali_gets_a_danda_when_unfinished(self):
        self.assertEqual(normalize_text("রহিম নদীর পাড়ে দাঁড়িয়ে ছিল", "bn"), "রহিম নদীর পাড়ে দাঁড়িয়ে ছিল।")

    def test_existing_terminal_marks_are_kept(self):
        self.assertEqual(normalize_text("কোথায় যাচ্ছ?", "bn"), "কোথায় যাচ্ছ?")
        self.assertEqual(normalize_text("Stop!", "en"), "Stop!")
        self.assertEqual(normalize_text("আমি যাব।", "bn"), "আমি যাব।")

    def test_quotes_dashes_and_ellipsis(self):
        self.assertEqual(normalize_text("\u201cHello\u201d \u2014 it\u2019s me\u2026", "en"), "Hello, it's me...")

    def test_repeated_marks_are_collapsed(self):
        self.assertEqual(normalize_text("Run!!! Why???", "en"), "Run! Why?")
        self.assertEqual(normalize_text("Wait.....", "en"), "Wait...")

    def test_space_before_punctuation_is_removed(self):
        self.assertEqual(normalize_text("Hello , world !", "en"), "Hello, world!")

    def test_joiners_are_kept_and_unicode_form_is_not_changed(self):
        with_zwnj = "র\u200cয়"
        self.assertIn("\u200c", normalize_text(with_zwnj, "bn"))
        composed, decomposed = "\u09dc", "\u09a1\u09bc"  # the two spellings of the same letter
        self.assertIn(composed, normalize_text("আ" + composed, "bn"))
        self.assertIn(decomposed, normalize_text("আ" + decomposed, "bn"))
        self.assertNotIn(composed, normalize_text("আ" + decomposed, "bn"))

    def test_control_characters_are_removed(self):
        self.assertEqual(normalize_text("a\u0007b\tc", "en"), "ab c.")

    def test_nothing_speakable_gives_empty_string(self):
        for text in ("", "   ", "...", "?!", "\u2014"):
            self.assertEqual(normalize_text(text, "en"), "", text)


class ChunkTests(unittest.TestCase):
    def test_splits_sentences(self):
        self.assertEqual(split_sentences("One. Two! Three?"), ["One.", "Two!", "Three?"])
        self.assertEqual(split_sentences("আমি যাব। তুমি এসো। কেন?"), ["আমি যাব।", "তুমি এসো।", "কেন?"])

    def test_abbreviations_do_not_end_a_sentence(self):
        self.assertEqual(split_sentences("Mr. Rahim met Dr. Karim. They talked."),
                         ["Mr. Rahim met Dr. Karim.", "They talked."])

    def test_decimal_numbers_are_not_split(self):
        self.assertEqual(split_sentences("It cost 3.5 taka."), ["It cost 3.5 taka."])

    def test_short_text_is_one_chunk(self):
        self.assertEqual(chunk_text("Hello there.", 100), ["Hello there."])

    def test_long_sentence_splits_at_commas_first(self):
        text = "The water rose, the wind howled, and the children kept walking toward the far bank."
        chunks = chunk_text(text, 40)
        self.assertTrue(all(len(c) <= 40 for c in chunks), chunks)
        self.assertEqual(chunks[0], "The water rose, the wind howled,")
        self.assertEqual(" ".join(chunks), text)

    def test_falls_back_to_words_then_to_hard_cut(self):
        words = " ".join(["word"] * 30)
        chunks = chunk_text(words, 25)
        self.assertTrue(all(len(c) <= 25 for c in chunks))
        self.assertEqual(" ".join(chunks), words)
        chunks = chunk_text("a" * 50 + ".", 20)
        self.assertTrue(all(len(c) <= 20 for c in chunks))
        self.assertEqual("".join(chunks), "a" * 50 + ".")

    def test_bengali_long_sentence_respects_limit(self):
        text = "গ্রামের মানুষ সন্ধ্যায় জড়ো হলো, কারণ বন্যার খবর এসেছিল, আর সবাই জানতে চাইছিল পানি কতটা বাড়বে।"
        chunks = chunk_text(text, 40)
        self.assertTrue(all(len(c) <= 40 for c in chunks), chunks)
        self.assertEqual(" ".join(chunks), text)

    def test_empty_text_has_no_chunks(self):
        self.assertEqual(chunk_text("", 100), [])


if __name__ == "__main__":
    unittest.main()
