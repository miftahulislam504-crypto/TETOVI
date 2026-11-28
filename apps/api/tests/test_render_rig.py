"""Phase 7 in the render path: lip-sync data in the package, validation, and the drawn frames."""
import copy
import json
import re
import tempfile
import unittest
from pathlib import Path

from render_fixtures import Env, compositions_for, fake_voice_state, project_dict, three_scene_story
from app.render_engine.frames import scene_svg
from app.render_engine.package import load_package, validate_package, write_package
from app.timeline_engine.settings import SettingsError, clean_settings
from app.timeline_engine.timeline import build_timeline
from app.visual_engine.svg import render_frame
from app.voice_engine.audio import AudioProcessor, concat

PROCESSOR = AudioProcessor()


def talking_scene(lipsync, enabled=True):
    """A scene file for scene-001 of the sample story with a given lip-sync."""
    story = three_scene_story()
    data = compositions_for(story)["scene-001"]
    return {"composition": data["composition"], "motion": data["motion"], "rig": {"enabled": enabled, "lipsync": lipsync}}


NILA = {"segment_id": "scene-001-s02", "speaker_id": "nila", "start": 3.0, "end": 4.0, "fps": 25,
        "frames": "xxsmwwmsxxsmwwmsxxsmwwms"[:25]}
TS = {"visual_start": 0.0, "visual_end": 6.0}


class SettingTests(unittest.TestCase):
    def test_full_is_the_default_and_basic_is_allowed(self):
        self.assertEqual(clean_settings({})["character_motion"], "full")
        self.assertEqual(clean_settings({"character_motion": "basic"})["character_motion"], "basic")
        with self.assertRaisesRegex(SettingsError, "character_motion"):
            clean_settings({"character_motion": "wild"})

    def test_the_timeline_records_the_choice(self):
        story = three_scene_story()
        timeline = build_timeline(project_dict(story), fake_voice_state(story, [6.0, 5.0, 4.0]),
                                  compositions_for(story), clean_settings({"character_motion": "basic"}))
        self.assertEqual(timeline["settings"]["character_motion"], "basic")

    def test_older_settings_without_the_key_mean_basic_movement(self):
        story = three_scene_story()
        old = {k: v for k, v in clean_settings({}).items() if k != "character_motion"}
        timeline = build_timeline(project_dict(story), fake_voice_state(story, [6.0, 5.0, 4.0]), compositions_for(story), old)
        self.assertEqual(timeline["settings"]["character_motion"], "basic")


class FrameTests(unittest.TestCase):
    def mouth_group(self, svg):
        return re.findall(r'<g transform="translate\(0 [\d.\-]+\) scale\([\d.]+\)">(.*?)</g>', svg)

    def test_a_scene_without_a_rig_is_drawn_as_in_phase_6(self):
        story = three_scene_story()
        data = compositions_for(story)["scene-001"]
        plain = scene_svg({"composition": data["composition"], "motion": data["motion"]}, {}, TS, 90, 30, (640, 360))
        expected = render_frame(data["composition"], data["motion"], {}, progress=0.5, idle_seconds=3.0, pixel_size=(640, 360))
        self.assertEqual(plain, expected)

    def test_a_disabled_rig_changes_nothing(self):
        story = three_scene_story()
        data = compositions_for(story)["scene-001"]
        off = scene_svg(talking_scene([NILA], enabled=False), {}, TS, 100, 30, (640, 360))
        none = scene_svg({"composition": data["composition"], "motion": data["motion"]}, {}, TS, 100, 30, (640, 360))
        self.assertEqual(off, none)

    def test_the_mouth_shape_follows_the_letters_and_rests_outside_the_line(self):
        scene = talking_scene([NILA])  # letters start at 3.0 s: x x s m w w m s ...
        shape = lambda frame: scene_svg(scene, {}, TS, frame, 30, (640, 360))
        wide, mid = "Q10,17 0,18", 'rx="8.5" ry="7"'
        self.assertIn(wide, shape(95))          # 3.17 s, letter 4: w
        self.assertIn(mid, shape(94))           # 3.13 s, letter 3: m
        self.assertNotIn(wide, shape(90))       # 3.00 s, letter 0: x
        self.assertNotIn(mid, shape(90))
        for before_or_after in (60, 150):
            self.assertNotIn(wide, shape(before_or_after))
            self.assertNotIn(mid, shape(before_or_after))

    def test_the_picture_changes_from_one_frame_to_the_next_while_talking(self):
        scene = talking_scene([NILA])
        frames = [scene_svg(scene, {}, TS, f, 30, (640, 360)) for f in (100, 104, 108)]
        self.assertEqual(len(set(frames)), 3)

    def test_other_characters_keep_their_mouths_closed(self):
        scene = talking_scene([NILA])
        speaking = scene_svg(scene, {}, TS, 106, 30, (640, 360))
        silent = scene_svg(talking_scene([]), {}, TS, 106, 30, (640, 360))
        def character(svg, cid):
            return re.search(rf'<g id="character-{cid}".*?(?=<g id="character-|</g></g><g id="layer-fore")', svg, re.S).group(0)
        self.assertEqual(character(speaking, "rahim"), character(silent, "rahim"))
        self.assertNotEqual(character(speaking, "nila"), character(silent, "nila"))

    def test_a_frame_is_the_same_whenever_it_is_drawn(self):
        scene = talking_scene([NILA])
        a = scene_svg(scene, {}, TS, 106, 30, (640, 360))
        scene_svg(talking_scene([]), {}, TS, 10, 30, (640, 360))
        self.assertEqual(a, scene_svg(copy.deepcopy(scene), {}, TS, 106, 30, (640, 360)))


@unittest.skipUnless(PROCESSOR.available(), "ffmpeg is required")
class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.env = Env(self)
        self.service = self.env.service

    def save(self, **changes):
        self.service.save_settings(self.env.project_id, changes)

    def test_dialogue_gets_lipsync_and_narration_does_not(self):
        prepared = self.service.prepare(self.env.project)
        first = prepared.scenes["scene-001"]["rig"]
        self.assertTrue(first["enabled"])
        self.assertEqual([e["speaker_id"] for e in first["lipsync"]], ["nila"])
        entry = first["lipsync"][0]
        self.assertEqual(entry["fps"], 25)
        self.assertTrue(entry["frames"] and set(entry["frames"]) <= set("xsmw"))
        self.assertEqual(prepared.scenes["scene-002"]["rig"], {"enabled": True, "lipsync": []})

    def test_the_lipsync_lines_up_with_the_voice_track(self):
        prepared = self.service.prepare(self.env.project)
        entry = prepared.scenes["scene-001"]["rig"]["lipsync"][0]
        track = next(v for v in prepared.timeline["tracks"]["voice"] if v["id"] == entry["segment_id"])
        self.assertEqual((entry["start"], entry["end"]), (track["start"], track["end"]))

    def test_basic_motion_leaves_the_rig_out(self):
        self.save(character_motion="basic")
        prepared = self.service.prepare(self.env.project)
        self.assertTrue(all("rig" not in data for data in prepared.scenes.values()))
        self.assertEqual(prepared.timeline["settings"]["character_motion"], "basic")

    def test_the_choice_changes_what_a_render_would_make(self):
        full = self.service.prepare(self.env.project).render_hash
        self.save(character_motion="basic")
        self.assertNotEqual(full, self.service.prepare(self.env.project).render_hash)

    def test_a_speaker_who_is_not_in_the_picture_has_no_mouth_entry(self):
        story = three_scene_story()
        story["scenes"][0]["characters_present"] = ["rahim"]
        env = Env(self, story=story)
        entries = env.service.prepare(env.project).scenes["scene-001"]["rig"]["lipsync"]
        self.assertEqual(entries, [])

    def test_the_package_carries_the_rig_and_validates(self):
        prepared = self.service.prepare(self.env.project)
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        package = self.service.build_package(self.env.project, prepared, root / "package")
        self.assertEqual(validate_package(package), [])
        scene_file = json.loads((package / "scenes" / "scene-001.json").read_text())
        self.assertEqual(scene_file["rig"]["lipsync"][0]["speaker_id"], "nila")
        self.assertEqual(load_package(package).scenes[0]["rig"]["enabled"], True)


@unittest.skipUnless(PROCESSOR.available(), "ffmpeg is required")
class PackageValidationTests(unittest.TestCase):
    def package_with(self, rig, **timeline_changes):
        story = three_scene_story()
        scenes = compositions_for(story)
        if rig is not None:
            scenes["scene-001"] = {**scenes["scene-001"], "rig": rig}
        settings = clean_settings({"subtitles": "soft"})
        timeline = build_timeline(project_dict(story), fake_voice_state(story, [6.0, 5.0, 4.0]), scenes, settings)
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        voice_files = {}
        for scene, seconds in zip(timeline["scenes"], [6.0, 5.0, 4.0]):
            path = root / f"{scene['id']}.wav"
            path.write_bytes(concat([seconds]))
            voice_files[scene["id"]] = path
        return write_package(root / "package", project=project_dict(story), timeline=timeline, scenes=scenes,
                             voice_files=voice_files, uploads={}, font_path=None, music_files={}, settings=settings)

    def test_a_package_without_a_rig_is_still_valid(self):
        self.assertEqual(validate_package(self.package_with(None)), [])

    def test_a_good_rig_is_valid(self):
        self.assertEqual(validate_package(self.package_with({"enabled": True, "lipsync": [NILA]})), [])

    def test_a_rig_that_is_not_an_object_is_refused(self):
        self.assertTrue(any("rig that is not valid" in p for p in validate_package(self.package_with({"lipsync": []}))))

    def test_unknown_mouth_shapes_are_refused(self):
        bad = {**NILA, "frames": "xxzzmm"}
        problems = validate_package(self.package_with({"enabled": True, "lipsync": [bad]}))
        self.assertTrue(any("unknown mouth shapes" in p for p in problems), problems)

    def test_lipsync_outside_its_scene_is_refused(self):
        bad = {**NILA, "start": 9.0, "end": 10.0}
        problems = validate_package(self.package_with({"enabled": True, "lipsync": [bad]}))
        self.assertTrue(any("does not fit inside scene-001" in p for p in problems), problems)

    def test_an_incomplete_entry_is_refused(self):
        problems = validate_package(self.package_with({"enabled": True, "lipsync": [{"speaker_id": "nila"}]}))
        self.assertTrue(any("incomplete" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
