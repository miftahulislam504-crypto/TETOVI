import tempfile
import unittest
from pathlib import Path

from app.render_engine.captions import build_ass, caption_layout, cues_from_timeline, timeline_srt
from app.render_engine.fonts import FontInfo, find_font, read_font

CAPTIONS = [{"index": 1, "start": 0.15, "end": 2.5, "text": "First line\nsecond line"},
            {"index": 2, "start": 3661.5, "end": 3663.0, "text": "Braces {x} and \\ slash"}]
ANY_FONT = next((p for p in Path("/usr/share/fonts").rglob("*.ttf")), None) if Path("/usr/share/fonts").exists() else None


class CaptionTests(unittest.TestCase):
    def test_srt_uses_the_voice_engines_format(self):
        srt = timeline_srt(CAPTIONS)
        self.assertTrue(srt.startswith("1\n00:00:00,150 --> 00:00:02,500\nFirst line\nsecond line\n\n2\n01:01:01,500"))
        self.assertEqual(cues_from_timeline(CAPTIONS)[1].index, 2)

    def test_ass_has_the_picture_size_the_font_and_one_line_per_cue(self):
        ass = build_ass(CAPTIONS, 1280, 720, "My Font")
        self.assertIn("PlayResX: 1280", ass)
        self.assertIn("PlayResY: 720", ass)
        self.assertIn("Style: Caption,My Font,36,", ass)  # 5% of the shorter side
        self.assertIn("Dialogue: 0,0:00:00.15,0:00:02.50,Caption,,0,0,0,,First line\\Nsecond line", ass)
        self.assertIn("Dialogue: 0,1:01:01.50,1:01:03.00,Caption,,0,0,0,,Braces (x) and  slash", ass)

    def test_text_size_follows_the_picture_so_preview_and_final_match(self):
        small, big = build_ass(CAPTIONS, 640, 360, "F"), build_ass(CAPTIONS, 1920, 1080, "F")
        self.assertIn(",F,18,", small)
        self.assertIn(",F,54,", big)


class CaptionLayoutTests(unittest.TestCase):
    """Phase 7: captions follow the shape of the picture."""

    def test_the_wide_layout_is_what_it_was_before(self):
        self.assertEqual(caption_layout(1920, 1080), (54, 76, 115))
        self.assertEqual(caption_layout(1280, 720), (36, 50, 77))
        self.assertEqual(caption_layout(640, 360), (18, 25, 38))

    def test_a_tall_picture_keeps_captions_clear_of_the_bottom_strip(self):
        size, bottom, side = caption_layout(1080, 1920)
        self.assertGreaterEqual(bottom / 1920, 0.19)  # Phase 12.8: 20%, the phone apps' bottom strip
        self.assertGreater(size, caption_layout(1080, 1080)[0])  # larger text for a phone
        self.assertLessEqual(side / 1080, 0.06)

    def test_a_square_picture_sits_a_little_higher_than_a_wide_one(self):
        _, bottom, _ = caption_layout(1080, 1080)
        self.assertEqual(bottom, round(1080 * 0.08))

    def test_the_shape_decides_not_the_size(self):
        for width, height in ((540, 960), (720, 1280), (1080, 1920)):
            size, bottom, _ = caption_layout(width, height)
            self.assertAlmostEqual(bottom / height, 0.20, places=2)
            self.assertAlmostEqual(size / width, 0.056, places=2)

    def test_ass_uses_the_layout(self):
        ass = build_ass(CAPTIONS, 1080, 1920, "F")
        self.assertIn(",F,60,", ass)
        self.assertIn(",0,2,54,54,384,1", ass)  # shadow, bottom-centre, side margins, bottom margin, encoding

    def test_captions_never_leave_the_picture(self):
        for width, height in ((1920, 1080), (1080, 1920), (1080, 1080), (640, 360), (360, 640)):
            size, bottom, side = caption_layout(width, height)
            self.assertGreater(width - 2 * side, width * 0.8)
            self.assertLess(bottom + 3 * size * 1.2, height * 0.45)  # three lines still fit in the lower part


@unittest.skipIf(ANY_FONT is None, "no system font to read")
class FontTests(unittest.TestCase):
    def test_reads_family_and_coverage(self):
        info = read_font(ANY_FONT)
        self.assertIsNotNone(info)
        self.assertTrue(info.family)
        self.assertIn(ord("A"), info.codepoints)
        self.assertEqual(info.missing("Hello"), [])
        self.assertEqual(info.missing(" \n\u200c"), [])  # spaces and joiners need no glyph

    def test_it_reports_what_a_font_lacks(self):
        info = FontInfo(Path("x.ttf"), "X", frozenset({ord("a"), ord("b")}))
        self.assertEqual(info.missing("abc ba d"), ["c", "d"])

    def test_unreadable_files_are_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            junk = Path(tmp) / "junk.ttf"
            junk.write_bytes(b"not a font at all")
            self.assertIsNone(read_font(junk))
            self.assertIsNone(read_font(Path(tmp) / "missing.ttf"))

    def test_a_font_folder_of_your_own_is_searched_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "mine.ttf").write_bytes(ANY_FONT.read_bytes())
            found = find_font("Hello", [Path(tmp)])
            self.assertEqual(found.path.parent, Path(tmp))

    def test_nothing_covers_text_no_font_has(self):
        self.assertIsNone(find_font("\U0003fffe"))  # a noncharacter: no font draws it


if __name__ == "__main__":
    unittest.main()
