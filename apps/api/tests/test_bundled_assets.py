"""Phase 9.3: the bundled Bengali font really draws Bengali, and every bundled asset is on the licence list."""
import hashlib
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from app.config import ROOT_DIR
from app.render_engine.captions import build_ass
from app.render_engine.fonts import FONT_SUFFIXES, find_font, read_font

FONTS = ROOT_DIR / "assets" / "fonts"
LICENSES = ROOT_DIR / "assets" / "LICENSES.md"
FONT = FONTS / "HindSiliguri-Regular.ttf"

# Conjuncts (স্ত ক্ষ দ্ব ন্ত ঞ্চ শ্র ক্র দ্ধ), the three vowel-sign kinds, ya-phala with zwj, digits, curly quotes,
# the em dash for dialogue, the ellipsis, the danda, and Latin text. These are what the subtitles use.
SAMPLE = ("স্ত ক্ষ দ্ব ন্ত ঞ্চ শ্র ক্র দ্ধ ি ী ে ো ৌ র\u200d্য ০১২৩৪৫৬৭৮৯ আমার জীবন, আমার নিয়ম! "
          "My Life, My Rules? ‘ ’ “ ” — … ।")


def licence_rows():
    rows = []
    for line in LICENSES.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 7 and cells[0].startswith("`") and re.fullmatch(r"`[0-9a-f]{64}`", cells[6]):
            rows.append({"file": cells[0].strip("`"), "licence_text": cells[3].strip("`"), "sha256": cells[6].strip("`")})
    return rows


class BundledFontTests(unittest.TestCase):
    def test_the_font_covers_everything_a_bengali_subtitle_needs(self):
        info = read_font(FONT)
        self.assertIsNotNone(info, "the bundled font cannot be read")
        self.assertEqual(info.family, "Hind Siliguri")
        self.assertEqual(info.missing(SAMPLE), [])

    def test_the_renderer_picks_it_from_the_assets_folder_for_bengali_text(self):
        found = find_font(SAMPLE, [FONTS])
        self.assertIsNotNone(found)
        self.assertEqual(found.path.name, "HindSiliguri-Regular.ttf")

    def test_the_licence_text_is_next_to_the_font(self):
        text = (FONTS / "OFL-HindSiliguri.txt").read_text(encoding="utf-8")
        self.assertIn("SIL Open Font License, Version 1.1", text)
        self.assertIn("Indian Type Foundry", text)  # the copyright notice has to stay with the font


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is required")
class BurnedSubtitleTests(unittest.TestCase):
    """The captions are drawn by FFmpeg's libass, the way the renderer does it, using only the bundled font."""

    def burn(self, text, width=1080, height=1920):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "fonts").mkdir()
            shutil.copyfile(FONT, work / "fonts" / FONT.name)
            (work / "captions.ass").write_text(
                build_ass([{"index": 1, "start": 0, "end": 2, "text": text}], width, height, "Hind Siliguri"),
                encoding="utf-8")
            command = ["ffmpeg", "-hide_banner", "-loglevel", "verbose", "-f", "lavfi", "-i",
                       f"color=c=black:s={width}x{height}:d=1", "-vf", "ass=filename=captions.ass:fontsdir=fonts",
                       "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
            done = subprocess.run(command, cwd=work, capture_output=True, timeout=60)
        if b"Parsed_ass" not in done.stderr:
            self.skipTest("this FFmpeg has no ass filter (libass)")
        self.assertEqual(done.returncode, 0, done.stderr.decode(errors="replace")[-500:])
        return done.stdout, done.stderr.decode(errors="replace")

    @staticmethod
    def bright(frame, width, height, top, bottom):
        rows = range(int(height * top), int(height * bottom))
        return sum(1 for y in rows for x in range(width) if frame[y * width + x] > 200)

    def test_bengali_text_is_drawn_into_the_picture_in_the_caption_band_only(self):
        frame, log = self.burn("স্ত ক্ষ দ্ব ন্ত — বিদ্যালয়ের ছাত্রছাত্রীরা\nMy Life, My Rules ২টা")
        self.assertIn("Loading font file 'fonts/HindSiliguri-Regular.ttf'", log)  # libass found the bundled font
        in_band = self.bright(frame, 1080, 1920, 0.70, 0.82)  # the 9:16 caption sits 20% above the bottom (Phase 12.8)
        elsewhere = self.bright(frame, 1080, 1920, 0.0, 0.68) + self.bright(frame, 1080, 1920, 0.84, 1.0)
        self.assertGreater(in_band, 2000)  # a drawn line of text, not an empty box
        self.assertEqual(elsewhere, 0)     # and nothing else

    def test_no_caption_draws_nothing(self):
        frame, _ = self.burn("")
        self.assertEqual(self.bright(frame, 1080, 1920, 0.0, 1.0), 0)


class LicenceRegisterTests(unittest.TestCase):
    def test_every_listed_asset_exists_and_matches_its_recorded_checksum(self):
        rows = licence_rows()
        self.assertTrue(rows, "assets/LICENSES.md lists no asset")
        for row in rows:
            path = ROOT_DIR / "assets" / row["file"]
            self.assertTrue(path.is_file(), f"{row['file']} is listed but missing")
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), row["sha256"], row["file"])
            self.assertTrue((ROOT_DIR / "assets" / row["licence_text"]).is_file(), f"licence text for {row['file']} is missing")

    def test_no_font_file_is_bundled_without_a_line_in_the_register(self):
        listed = {row["file"] for row in licence_rows()}
        bundled = {f"fonts/{p.name}" for p in FONTS.iterdir() if p.suffix.lower() in FONT_SUFFIXES}
        self.assertEqual(bundled - listed, set(), "a font file is bundled but not in assets/LICENSES.md")


if __name__ == "__main__":
    unittest.main()
