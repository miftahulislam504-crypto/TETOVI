import json
import shutil
import tempfile
import unittest
from pathlib import Path

from render_fixtures import compositions_for, fake_voice_state, project_dict, three_scene_story
from app.render_engine import cli
from app.render_engine.errors import PackageError
from app.render_engine.video import probe
from app.voice_engine.audio import AudioProcessor
from app.visual_engine.raster import FrameRasterizer
from app.render_engine.fonts import find_font
from app.render_engine.package import PACKAGE_VERSION, load_package, validate_package, write_package
from app.timeline_engine.settings import clean_settings
from app.timeline_engine.timeline import build_timeline
from app.voice_engine.audio import concat

FONT = find_font("Hello world First sentence. Second sentence follows.")


def make_package(test, subtitles="soft", **changes):
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    story = three_scene_story()
    durations = [6.0, 5.0, 4.0]
    settings = clean_settings({"subtitles": subtitles, **changes})
    scenes = compositions_for(story)
    timeline = build_timeline(project_dict(story), fake_voice_state(story, durations), scenes, settings)
    voice_files = {}
    for scene, seconds in zip(timeline["scenes"], durations):
        path = root / f"{scene['id']}.wav"
        path.write_bytes(concat([seconds]))
        voice_files[scene["id"]] = path
    package = write_package(root / "package", project=project_dict(story), timeline=timeline, scenes=scenes,
                            voice_files=voice_files, uploads={}, font_path=FONT.path if FONT else None,
                            music_files={}, settings=settings)
    return package, timeline


class PackageTests(unittest.TestCase):
    def test_a_package_has_everything_and_validates(self):
        package, timeline = make_package(self)
        names = {str(p.relative_to(package)).replace("\\", "/") for p in package.rglob("*") if p.is_file()}
        for expected in ("project.json", "timeline.json", "manifest.json", "subtitles/captions.srt",
                         "scenes/scene-001.json", "audio/narration/scene-003.wav"):
            self.assertIn(expected, names)
        self.assertEqual(validate_package(package), [])
        loaded = load_package(package)
        self.assertEqual(loaded.timeline, timeline)
        self.assertEqual([s["scene_id"] for s in loaded.scenes], ["scene-001", "scene-002", "scene-003"])
        self.assertEqual(json.loads((package / "project.json").read_text())["package_version"], PACKAGE_VERSION)

    def test_a_changed_file_is_noticed(self):
        package, _ = make_package(self)
        (package / "audio" / "narration" / "scene-002.wav").write_bytes(concat([5.0, 1.0]))
        problems = validate_package(package)
        self.assertTrue(any("scene-002.wav has changed" in p for p in problems), problems)

    def test_a_missing_narration_is_named(self):
        package, _ = make_package(self)
        (package / "audio" / "narration" / "scene-001.wav").unlink()
        problems = validate_package(package)
        self.assertTrue(any("narration of scene-001 is missing" in p for p in problems), problems)

    def test_narration_longer_than_its_scene_is_refused(self):
        package, timeline = make_package(self)
        manifest = package / "manifest.json"
        (package / "audio" / "narration" / "scene-001.wav").write_bytes(concat([9.0]))
        manifest.unlink()  # the manifest would flag the change first; this checks the length rule itself
        manifest.write_text(json.dumps({"package_version": PACKAGE_VERSION, "files": {}}))
        problems = validate_package(package)
        self.assertTrue(any("longer than its place" in p for p in problems), problems)

    def test_a_timeline_with_a_gap_is_refused(self):
        package, timeline = make_package(self)
        timeline["scenes"][1]["start"] = 6.5
        (package / "timeline.json").write_text(json.dumps(timeline))
        (package / "manifest.json").write_text(json.dumps({"package_version": PACKAGE_VERSION, "files": {}}))
        self.assertTrue(any("does not start where the previous scene ends" in p for p in validate_package(package)))

    def test_an_unknown_version_stops_early(self):
        package, _ = make_package(self)
        data = json.loads((package / "project.json").read_text())
        data["package_version"] = 99
        (package / "project.json").write_text(json.dumps(data))
        problems = validate_package(package)
        self.assertEqual(len(problems), 1)
        self.assertIn("not supported", problems[0])

    def test_an_empty_folder_reports_what_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            problems = validate_package(Path(tmp))
            self.assertTrue(any("project.json is missing" in p for p in problems))
            with self.assertRaises(PackageError):
                load_package(Path(tmp))

    @unittest.skipIf(FONT is None, "no system font")
    def test_burned_subtitles_need_a_font_that_covers_them(self):
        package, _ = make_package(self, subtitles="burned")
        self.assertEqual(validate_package(package), [])
        shutil.rmtree(package / "fonts")
        (package / "manifest.json").write_text(json.dumps({"package_version": PACKAGE_VERSION, "files": {}}))
        self.assertTrue(any("font" in p for p in validate_package(package)))

    def test_unknown_music_and_sounds_are_refused(self):
        package, timeline = make_package(self)
        timeline["tracks"]["music"][0]["mood"] = "polka"
        timeline["tracks"]["sfx"].append({"sound": "thunderstorm", "start": 0, "end": 1, "kind": "ambience", "fade": 1})
        (package / "timeline.json").write_text(json.dumps(timeline))
        (package / "manifest.json").write_text(json.dumps({"package_version": PACKAGE_VERSION, "files": {}}))
        problems = " ".join(validate_package(package))
        self.assertIn("polka", problems)
        self.assertIn("thunderstorm", problems)


class CommandLineTests(unittest.TestCase):
    def test_validate_only_says_yes_or_lists_problems(self):
        package, _ = make_package(self)
        self.assertEqual(cli.main([str(package), str(package.parent / "out"), "--validate-only"]), 0)
        (package / "audio" / "narration" / "scene-001.wav").unlink()
        self.assertEqual(cli.main([str(package), str(package.parent / "out"), "--validate-only"]), 2)
        self.assertFalse((package.parent / "out").exists())

    @unittest.skipUnless(AudioProcessor().available() and FrameRasterizer().available(), "ffmpeg with SVG support is required")
    def test_a_package_renders_without_the_web_app(self):
        package, timeline = make_package(self)
        out = package.parent / "out"
        self.assertEqual(cli.main([str(package), str(out), "--quality", "preview", "--workers", "2"]), 0)
        facts = probe(out / "video.mp4")
        self.assertEqual((facts["width"], facts["height"], facts["frames"]), (640, 360, round(timeline["duration_seconds"] * 12)))
        self.assertTrue((out / "narration.wav").is_file() and (out / "captions.srt").is_file())

    def test_a_missing_package_is_reported_not_a_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(cli.main([str(Path(tmp) / "nope"), str(Path(tmp) / "out")]), 2)


if __name__ == "__main__":
    unittest.main()
