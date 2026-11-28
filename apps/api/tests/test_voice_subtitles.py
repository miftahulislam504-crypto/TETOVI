import unittest

from app.voice_engine.subtitles import (
    TimedChunk, build_cues, format_srt, srt_timestamp, wrap_lines,
)


class SubtitleTests(unittest.TestCase):
    def test_timestamp_format(self):
        self.assertEqual(srt_timestamp(0), "00:00:00,000")
        self.assertEqual(srt_timestamp(3.5), "00:00:03,500")
        self.assertEqual(srt_timestamp(3661.0426), "01:01:01,043")
        self.assertEqual(srt_timestamp(-1), "00:00:00,000")

    def test_one_cue_per_short_chunk(self):
        cues = build_cues([TimedChunk("Hello there.", 1.0, 2.5), TimedChunk("Goodbye.", 3.0, 4.0)])
        self.assertEqual([(c.index, c.start, c.end, c.text) for c in cues],
                         [(1, 1.0, 2.5, "Hello there."), (2, 3.0, 4.0, "Goodbye.")])

    def test_long_chunk_is_split_with_time_shared_by_length(self):
        text = ("The villagers gathered in front of the old mosque at dusk, because news of the flood "
                "had arrived and everyone wanted to know more.")
        cues = build_cues([TimedChunk(text, 10.0, 20.0)], max_chars=60)
        self.assertGreater(len(cues), 1)
        self.assertEqual(cues[0].start, 10.0)
        self.assertEqual(cues[-1].end, 20.0)
        for before, after in zip(cues, cues[1:]):
            self.assertAlmostEqual(before.end, after.start, places=6)
        self.assertEqual(" ".join(c.text.replace("\n", " ") for c in cues), text)
        self.assertTrue(all(len(c.text.replace("\n", " ")) <= 60 for c in cues))

    def test_wrap_lines_balances_two_lines(self):
        wrapped = wrap_lines("one two three four five six seven eight nine ten eleven twelve", 30)
        self.assertEqual(wrapped.count("\n"), 1)
        first, second = wrapped.split("\n")
        self.assertLess(abs(len(first) - len(second)), 8)
        self.assertEqual(wrap_lines("short text", 30), "short text")
        self.assertEqual(wrap_lines("unbreakable" * 6, 10), "unbreakable" * 6)

    def test_empty_and_zero_length_chunks_are_skipped(self):
        cues = build_cues([TimedChunk("  ", 0, 1), TimedChunk("Real.", 1, 1), TimedChunk("Kept.", 2, 3)])
        self.assertEqual([c.text for c in cues], ["Kept."])
        self.assertEqual(cues[0].index, 1)

    def test_bengali_text_is_kept_intact(self):
        text = "রহিম ধীরে ধীরে পানিতে পা রাখল।"
        self.assertEqual(build_cues([TimedChunk(text, 0, 2)])[0].text, text)

    def test_srt_layout(self):
        cues = build_cues([TimedChunk("First.", 0.0, 1.25), TimedChunk("Second.", 1.5, 2.0)])
        self.assertEqual(
            format_srt(cues),
            "1\n00:00:00,000 --> 00:00:01,250\nFirst.\n\n2\n00:00:01,500 --> 00:00:02,000\nSecond.\n",
        )


if __name__ == "__main__":
    unittest.main()
