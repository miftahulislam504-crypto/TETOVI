import re
import struct
import unittest
import xml.dom.minidom

from app.visual_engine.composer import compose_scene
from app.visual_engine.library import BACKGROUNDS
from app.visual_engine.motion import plan_motion
from app.visual_engine.raster import FrameRasterizer, RasterError, RasterUnavailableError
from app.visual_engine.svg import render_frame
from fakes import VALID_STORY

SCENE = VALID_STORY["scenes"][0]
PNG_1PX = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63f8cfc0f01f0005000201a5f645ac0000000049454e44ae426082")


def build(scene=SCENE, ratio="16:9", overrides=None, kinds=None, previous=None):
    comp = compose_scene(VALID_STORY, scene, ratio, overrides, kinds)
    canvas = comp["canvas"]
    return comp, plan_motion(scene, previous, canvas["width"], canvas["height"])


def png_size(data):
    return struct.unpack(">II", data[16:24])


class SvgTests(unittest.TestCase):
    def test_every_background_at_every_time_is_well_formed_and_script_free(self):
        for background in BACKGROUNDS:
            for time_of_day in ("dawn", "morning", "afternoon", "evening", "night", "unspecified"):
                scene = {**SCENE, "time_of_day": time_of_day}
                comp, motion = build(scene, overrides={"background": background})
                svg = render_frame(comp, motion)
                xml.dom.minidom.parseString(svg)
                self.assertNotIn("<script", svg.lower())
                self.assertNotIn("onload", svg.lower())

    def test_all_aspect_ratios_have_the_right_size(self):
        for ratio, (w, h) in {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}.items():
            comp, motion = build(ratio=ratio)
            svg = render_frame(comp, motion)
            self.assertIn(f'width="{w}" height="{h}" viewBox="0 0 {w} {h}"', svg)

    def test_same_input_gives_the_same_file(self):
        comp, motion = build()
        self.assertEqual(render_frame(comp, motion), render_frame(comp, motion))

    def test_layers_are_separate_groups_in_order(self):
        comp, motion = build()
        svg = render_frame(comp, motion)
        order = [svg.index(f'id="layer-{name}"') for name in ("sky", "far", "mid", "ground", "characters", "fore")]
        self.assertEqual(order, sorted(order))
        for person in comp["characters"]:
            self.assertIn(f'id="character-{person["id"]}"', svg)

    def test_start_and_end_frames_differ_for_a_camera_move(self):
        scene = {**SCENE, "camera": "pan_right"}
        comp, motion = build(scene)
        self.assertNotEqual(render_frame(comp, motion, progress=0), render_frame(comp, motion, progress=1))

    def test_still_frame_uses_attributes_not_css(self):
        comp, motion = build()
        svg = render_frame(comp, motion, progress=0.5)
        self.assertNotIn("<style>", svg)
        self.assertIn("transform=", svg)

    def test_animated_frame_has_keyframes_from_the_motion_plan(self):
        comp, motion = build({**SCENE, "camera": "zoom_in"})
        svg = render_frame(comp, motion, animated=True, loop_seconds=6)
        self.assertIn("<style>", svg)
        self.assertIn("@keyframes cam", svg)
        self.assertIn("scale(1.1400)", svg)
        self.assertIn("animation:cam 6s", svg)
        self.assertEqual(len(re.findall(r"@keyframes pan-", svg)), 6)
        xml.dom.minidom.parseString(svg)

    def test_weather_and_title(self):
        comp, motion = build({**SCENE, "title": 'A "wet" <day>'}, overrides={"weather": "rain"})
        svg = render_frame(comp, motion)
        xml.dom.minidom.parseString(svg)
        self.assertIn("<line", svg)
        self.assertIn("&lt;day&gt;", svg)

    def test_uploaded_images_are_embedded_as_data(self):
        comp, motion = build(overrides={"background": "custom:b", "characters": {"rahim": {"asset": "c"}}},
                             kinds={"b": "background", "c": "character"})
        svg = render_frame(comp, motion, {"b": ("image/png", PNG_1PX), "c": ("image/png", PNG_1PX)})
        self.assertEqual(svg.count("data:image/png;base64,"), 2)
        xml.dom.minidom.parseString(svg)

    def test_a_missing_uploaded_file_still_renders(self):
        comp, motion = build(overrides={"background": "custom:b"}, kinds={"b": "background"})
        xml.dom.minidom.parseString(render_frame(comp, motion, {}))

    def test_looks_the_same_in_two_scenes(self):
        comp_a, motion = build(SCENE)
        comp_b, _ = build(VALID_STORY["scenes"][1])
        svg_a, svg_b = render_frame(comp_a, motion), render_frame(comp_b, motion)
        fill = lambda svg: set(re.findall(r'fill="(#3a6fb0|#c23b32)"', svg))
        self.assertEqual(fill(svg_a), fill(svg_b))  # the same shirt and dress colours


@unittest.skipUnless(FrameRasterizer().available(), "ffmpeg with SVG support is required")
class RasterTests(unittest.TestCase):
    def test_png_has_the_canvas_size(self):
        for ratio, size in {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}.items():
            comp, motion = build(ratio=ratio)
            png = FrameRasterizer().svg_to_png(render_frame(comp, motion))
            self.assertTrue(png.startswith(b"\x89PNG"))
            self.assertEqual(png_size(png), size)

    def test_embedded_images_survive_rasterising(self):
        comp, motion = build(overrides={"background": "custom:b"}, kinds={"b": "background"})
        png = FrameRasterizer().svg_to_png(render_frame(comp, motion, {"b": ("image/png", PNG_1PX)}))
        self.assertTrue(png.startswith(b"\x89PNG"))


class RasterFailureTests(unittest.TestCase):
    def test_missing_ffmpeg_is_reported_not_crashed(self):
        rasterizer = FrameRasterizer(ffmpeg="definitely-not-installed")
        self.assertFalse(rasterizer.available())
        with self.assertRaises(RasterUnavailableError):
            rasterizer.svg_to_png("<svg/>")

    def test_ffmpeg_without_svg_decoder_is_reported(self):
        class Result:
            returncode, stdout, stderr = 0, b" V....D png   PNG image\n", b""
        rasterizer = FrameRasterizer(ffmpeg="python3", runner=lambda *a, **k: Result())
        self.assertFalse(rasterizer.available())

    def test_librsvg_decoder_is_recognised(self):
        class Result:
            returncode, stdout, stderr = 0, b" V....D librsvg   Librsvg rasterizer (codec svg)\n", b""
        self.assertTrue(FrameRasterizer(ffmpeg="python3", runner=lambda *a, **k: Result()).available())

    def test_ffmpeg_failure_carries_its_message(self):
        class Decoders:
            returncode, stdout, stderr = 0, b" V....D librsvg   Librsvg rasterizer (codec svg)\n", b""
        class Failure:
            returncode, stdout, stderr = 1, b"", b"Invalid data found"
        calls = []
        def runner(command, **kwargs):
            calls.append(command)
            return Decoders() if "-decoders" in command else Failure()
        rasterizer = FrameRasterizer(ffmpeg="python3", runner=runner)
        with self.assertRaisesRegex(RasterError, "Invalid data found"):
            rasterizer.svg_to_png("<svg/>")


if __name__ == "__main__":
    unittest.main()
