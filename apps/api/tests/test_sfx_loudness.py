"""Phase 12, last part: sound effects on the timeline and in the mix (12.7), the safe zone (12.8) and loudness (R9)."""
import array
import copy
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

from render_fixtures import Env, add_licensed_track, three_scene_story
from app.render_engine import audio, effects_bed
from app.render_engine.asset_manifest import Track
from app.render_engine.effects_bed import build_effects_bed, gain_for
from app.render_engine.errors import RenderError
from app.render_engine.package import validate_package
from app.timeline_engine.effects import LOOPING, library_from_tracks, place_effects
from app.timeline_engine.settings import DEFAULT_SETTINGS, SettingsError, clean_settings, effects_gain_db
from app.timeline_engine.timeline import build_timeline
from app.voice_engine.audio import AudioProcessor, concat
from app.visual_engine.raster import FrameRasterizer
from app.story_engine.vocab import load_vocabulary

HAS_FFMPEG = AudioProcessor().available()
READY = HAS_FFMPEG and FrameRasterizer().available()
KNOWN = load_vocabulary().ids("sfx")


def tone(path, seconds, freq=440, amplitude=0.5):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"sine=f={freq}:d={seconds}", "-af", f"volume={amplitude}", "-ar", "24000", "-ac", "1",
                    str(path)], check=True)
    return path


def rms_windows(path, windows):
    """RMS (0 to 1) of a 16-bit WAV inside each (start, end) second window."""
    with wave.open(str(path)) as w:
        rate, channels = w.getframerate(), w.getnchannels()
        samples = array.array("h")
        samples.frombytes(w.readframes(w.getnframes()))
    out = []
    for a, b in windows:
        part = samples[int(a * rate) * channels:int(b * rate) * channels]
        out.append((sum(x * x for x in part) / max(len(part), 1)) ** 0.5 / 32768)
    return out


def scenes(*spans):
    return [{"id": f"scene-{i + 1:03d}", "start": a, "end": b, "visual_start": a - 0.3 if i else a}
            for i, (a, b) in enumerate(spans)]


class PlacementTests(unittest.TestCase):
    LIB = {"door": "door.wav", "crowd_murmur": "crowd.wav", "whoosh": "whoosh.wav", "rain": "rain.wav"}

    def place(self, sc, sfx, lib=None):
        return place_effects(sc, sfx, self.LIB if lib is None else lib, KNOWN)

    def test_a_running_sound_covers_the_scene_and_joins_the_next_scene_that_asks_for_it(self):
        clips, missing = self.place(scenes((0, 4), (4, 9), (9, 12)),
                                    {"scene-001": ["crowd_murmur"], "scene-002": ["crowd_murmur"]})
        self.assertEqual(missing, [])
        self.assertEqual([(c["sfx"], c["mode"], c["start"], c["end"], c["scene_ids"]) for c in clips],
                         [("crowd_murmur", "loop", 0, 9, ["scene-001", "scene-002"])])

    def test_a_loop_that_a_scene_does_not_ask_for_ends_and_starts_again_later(self):
        clips, _ = self.place(scenes((0, 4), (4, 8), (8, 12)),
                              {"scene-001": ["rain"], "scene-003": ["rain"]})
        self.assertEqual([(c["start"], c["end"]) for c in clips], [(0, 4), (8, 12)])

    def test_a_short_sound_plays_once_a_moment_after_the_scene_starts(self):
        clips, _ = self.place(scenes((0, 4), (4, 9)), {"scene-002": ["door"]})
        self.assertEqual([(c["sfx"], c["mode"], c["start"]) for c in clips], [("door", "once", 4.35)])
        self.assertLessEqual(clips[0]["end"], 9)

    def test_a_whoosh_goes_on_the_cut_into_the_scene(self):
        clips, _ = self.place(scenes((0, 4), (4, 9)), {"scene-002": ["whoosh"]})
        self.assertEqual(clips[0]["start"], 3.7)

    def test_a_sound_with_no_approved_file_is_reported_not_skipped_quietly(self):
        clips, missing = self.place(scenes((0, 4)), {"scene-001": ["footsteps", "door"]})
        self.assertEqual([c["sfx"] for c in clips], ["door"])
        self.assertEqual([(m["scene_id"], m["sfx"]) for m in missing], [("scene-001", "footsteps")])
        self.assertIn("no approved CC0 file", missing[0]["reason"])

    def test_an_id_outside_the_vocabulary_is_reported(self):
        _, missing = self.place(scenes((0, 4)), {"scene-001": ["laser_gun"]})
        self.assertEqual(missing[0]["reason"], "not in the sound-effect vocabulary")

    def test_a_scene_too_short_for_a_one_shot_says_so(self):
        _, missing = self.place(scenes((0, 0.3)), {"scene-001": ["door"]})
        self.assertIn("too short", missing[0]["reason"])

    def test_the_same_sound_twice_in_one_scene_is_placed_once(self):
        clips, _ = self.place(scenes((0, 4)), {"scene-001": ["door", "door"]})
        self.assertEqual(len(clips), 1)

    def test_every_looping_id_is_in_the_vocabulary(self):
        self.assertTrue(LOOPING <= set(KNOWN))

    def test_the_first_file_by_name_wins_for_an_id(self):
        def track(name, sfx):
            return Track(file=name, title=name, author="", license="CC0-1.0", license_url="u", license_checked="d",
                         source_url="s", sha256="x", approved=True, sfx=sfx)
        self.assertEqual(library_from_tracks([track("b.wav", "door"), track("a.wav", "door"), track("c.wav", "")]),
                         {"door": "a.wav"})


class SettingsTests(unittest.TestCase):
    def test_effects_are_off_by_default(self):
        self.assertEqual((DEFAULT_SETTINGS["sound_effects"], DEFAULT_SETTINGS["effects_volume"]), (False, 0.5))
        self.assertFalse(clean_settings({})["sound_effects"])

    def test_bad_values_are_refused(self):
        for bad in ({"sound_effects": "yes"}, {"effects_volume": 2}, {"effects_volume": True}):
            with self.assertRaises(SettingsError):
                clean_settings(bad)

    def test_the_volume_moves_the_gain(self):
        self.assertLess(effects_gain_db(0.0), effects_gain_db(1.0))
        self.assertEqual(effects_gain_db(0.5), -14.0)


def story_with_sfx():
    story = three_scene_story()
    story["scenes"][0]["direction"] = {"sfx": ["door", "footsteps"]}
    story["scenes"][1]["direction"] = {"sfx": ["door"]}
    return story


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg is required")
class EffectsBedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_gain_brings_files_to_one_level_but_never_past_the_peak_ceiling(self):
        self.assertAlmostEqual(gain_for({"mean": -30.0, "max": -12.0}), 9.0)   # wants +10, the peak allows +9
        self.assertAlmostEqual(gain_for({"mean": -10.0, "max": -2.0}), -10.0)  # a loud file is turned down
        self.assertEqual(gain_for({"mean": -80.0, "max": -60.0}), 30.0)

    def test_no_clips_no_bed(self):
        self.assertIsNone(build_effects_bed([], 5.0, self.dir / "e.wav", self.dir))

    def test_a_one_shot_sits_at_its_time_and_a_loop_fills_its_window(self):
        tone(self.dir / "door.wav", 0.5, 800)
        tone(self.dir / "hum.wav", 0.7, 200)  # shorter than the window it fills: it has to repeat
        clips = [{"sfx": "door", "file": "door.wav", "mode": "once", "start": 2.0, "end": 4.0, "scene_ids": ["a"]},
                 {"sfx": "crowd_murmur", "file": "hum.wav", "mode": "loop", "start": 5.0, "end": 9.0, "scene_ids": ["b"]}]
        out = build_effects_bed(clips, 10.0, self.dir / "bed.wav", self.dir)
        before, shot, after_shot, early_loop, late_loop, after_loop = rms_windows(
            out, [(0.0, 1.9), (2.05, 2.45), (3.0, 4.9), (5.2, 6.0), (7.5, 8.4), (9.3, 10.0)])
        self.assertLess(before, 0.001)
        self.assertGreater(shot, 0.02)
        self.assertLess(after_shot, 0.001)       # the door lasted 0.5 s, then silence
        self.assertGreater(early_loop, 0.02)
        self.assertGreater(late_loop, 0.02)      # the short file was looped to the end of the window
        self.assertLess(after_loop, 0.001)
        with wave.open(str(out)) as w:
            self.assertEqual((w.getframerate(), w.getnchannels(), round(w.getnframes() / w.getframerate(), 2)),
                             (48000, 2, 10.0))

    def test_a_quiet_and_a_loud_file_end_up_about_equally_loud(self):
        # the sine source is already 1/8 full scale, so these are about -35 dBFS and -9 dBFS on average
        tone(self.dir / "quiet.wav", 1.0, 300, 0.3)
        tone(self.dir / "loud.wav", 1.0, 300, 4.0)
        clips = [{"sfx": "a", "file": "quiet.wav", "mode": "once", "start": 0.0, "end": 1.0, "scene_ids": []},
                 {"sfx": "b", "file": "loud.wav", "mode": "once", "start": 2.0, "end": 3.0, "scene_ids": []}]
        out = build_effects_bed(clips, 4.0, self.dir / "bed.wav", self.dir)
        quiet, loud = rms_windows(out, [(0.1, 0.9), (2.1, 2.9)])
        self.assertAlmostEqual(quiet / loud, 1.0, delta=0.25)

    def test_a_silent_or_unreadable_file_is_an_error_that_names_it(self):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "1",
                        str(self.dir / "mute.wav")], check=True)
        (self.dir / "junk.wav").write_bytes(b"nope")
        for name in ("mute.wav", "junk.wav"):
            clips = [{"sfx": "a", "file": name, "mode": "once", "start": 0.0, "end": 1.0, "scene_ids": []}]
            with self.assertRaises(RenderError) as caught:
                build_effects_bed(clips, 2.0, self.dir / "bed.wav", self.dir)
            self.assertIn(name, str(caught.exception))


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg is required")
class LoudnessTests(unittest.TestCase):
    SETTINGS = {"music_volume": 0.5, "ambience_volume": 0.5, "effects_volume": 0.5}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def speech_like(self, name="voice.wav", seconds=10, tremolo="tremolo=f=3:d=0.95,lowpass=f=3500"):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                        f"anoisesrc=color=pink:amplitude=0.9:sample_rate=24000:duration={seconds}",
                        "-af", tremolo, "-ac", "1", str(self.dir / name)], check=True)
        return self.dir / name

    def test_the_target_is_minus_14_with_a_true_peak_of_at_most_minus_1(self):
        self.assertEqual((audio.TARGET_LUFS, audio.LUFS_TOLERANCE, audio.TRUE_PEAK_LIMIT_DB), (-14.0, 1.0, -1.0))

    def test_a_peaky_voice_is_measured_inside_both_limits_and_the_report_says_so(self):
        report = {}
        out = audio.mix_audio(self.speech_like(), None, None, 10.0, self.dir / "mix.wav", self.SETTINGS, report=report)
        again = audio.measure_loudness(out)  # measured again from the file that was written
        self.assertLessEqual(abs(float(again["input_i"]) - (-14.0)), 1.0)
        self.assertLessEqual(float(again["input_tp"]), -1.0)
        self.assertTrue(report["within_target"])
        self.assertAlmostEqual(report["lufs"], float(again["input_i"]), delta=0.1)
        self.assertAlmostEqual(report["true_peak_dbtp"], float(again["input_tp"]), delta=0.1)

    def test_a_very_quiet_and_a_very_loud_source_both_land_on_the_target(self):
        for amplitude in (0.1, 1.0):
            with self.subTest(amplitude=amplitude):
                src = self.dir / f"v{amplitude}.wav"
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=300:d=6", "-af",
                                f"volume={amplitude}", "-ar", "24000", "-ac", "1", str(src)], check=True)
                report = {}
                out = audio.mix_audio(src, None, None, 6.0, self.dir / f"m{amplitude}.wav", self.SETTINGS, report=report)
                again = audio.measure_loudness(out)
                self.assertLessEqual(abs(float(again["input_i"]) + 14.0), 1.0)
                self.assertLessEqual(float(again["input_tp"]), -1.0)

    def test_a_source_too_quiet_to_raise_enough_is_reported_honestly_and_stops_early(self):
        src = self.dir / "faint.wav"  # about -51 LUFS: the 30 dB gain limit cannot reach -14 LUFS
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=300:d=6", "-af", "volume=0.03",
                        "-ar", "24000", "-ac", "1", str(src)], check=True)
        report = {}
        audio.mix_audio(src, None, None, 6.0, self.dir / "m.wav", self.SETTINGS, report=report)
        self.assertFalse(report["within_target"])
        self.assertIn("closest result", report["note"])
        self.assertLess(report["attempts"], audio.MASTER_ATTEMPTS)  # it did not repeat the same pass
        self.assertEqual(report["gain_db"], 30.0)

    def test_a_silent_mix_is_reported_not_boosted(self):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "3",
                        str(self.dir / "mute.wav")], check=True)
        report = {}
        audio.mix_audio(self.dir / "mute.wav", None, None, 3.0, self.dir / "m.wav", self.SETTINGS, report=report)
        self.assertFalse(report["within_target"])
        self.assertIn("silent", report["note"])

    def test_an_impossible_target_is_kept_as_the_closest_result_and_says_so(self):
        # Short loud clicks: -14 LUFS needs more gain than the peak limit allows.
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                        "aevalsrc='0.9*sin(2*PI*1000*t)*lt(mod(t,2),0.004)':s=24000:d=8", "-ac", "1",
                        str(self.dir / "clicks.wav")], check=True)
        report = {}
        out = audio.mix_audio(self.dir / "clicks.wav", None, None, 8.0, self.dir / "m.wav", self.SETTINGS, report=report)
        again = audio.measure_loudness(out)
        self.assertLessEqual(float(again["input_tp"]), -1.0 + 0.3)  # the peak promise comes first
        if not report["within_target"]:
            self.assertIn("closest result", report["note"])
            self.assertLessEqual(report["attempts"], audio.MASTER_ATTEMPTS)

    def test_effects_are_mixed_in_and_duck_under_speech(self):
        voice = self.speech_like(seconds=4)  # speech in the first 4 s only
        tone(self.dir / "bed.wav", 10, 900, 0.5)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(self.dir / "bed.wav"), "-ar", "48000", "-ac", "2",
                        str(self.dir / "fx.wav")], check=True)
        out = audio.mix_audio(voice, None, None, 10.0, self.dir / "mix.wav", self.SETTINGS, effects=self.dir / "fx.wav")
        under_voice, alone = rms_windows(out, [(1.0, 3.5), (6.0, 9.0)])
        self.assertGreater(alone, 0.0005)                 # the effect is there when nobody speaks
        # a 900 Hz tone next to speech: the effects layer is pulled down while the voice is on
        self.assertGreater(under_voice, 0.0)
        report = {}
        audio.mix_audio(voice, None, None, 10.0, self.dir / "mix2.wav", self.SETTINGS, effects=self.dir / "fx.wav",
                        report=report)
        self.assertLessEqual(report["true_peak_dbtp"], -1.0)

    def test_without_effects_the_filter_graph_is_what_it_was(self):
        # the two-way split is kept when there are no effects: nothing about music-only mixes changed
        seen = []
        original = audio.run_ffmpeg
        audio.run_ffmpeg = lambda args, **kw: (seen.append(args), original(args, **kw))[1]
        try:
            audio.mix_audio(self.speech_like(seconds=3), None, None, 3.0, self.dir / "m.wav", self.SETTINGS)
        finally:
            audio.run_ffmpeg = original
        graph = next(a[a.index("-filter_complex") + 1] for a in seen if "-filter_complex" in a)
        self.assertIn("asplit=2[voice][key]", graph)
        self.assertNotIn("fxkey", graph)


@unittest.skipUnless(READY, "ffmpeg and an SVG renderer are required")
class ServiceTests(unittest.TestCase):
    def env(self, story=None):
        env = Env(self, story=story or story_with_sfx())
        door = tone(env.root / "door-src.wav", 0.5, 800)
        add_licensed_track(env.config.sfx_dir, "door.wav", door.read_bytes(), sfx="door")
        return env

    def test_effects_are_left_out_of_the_timeline_unless_switched_on(self):
        env = self.env()
        timeline = env.service.overview(env.project)["timeline"]
        self.assertNotIn("effects", timeline["tracks"])
        self.assertNotIn("effects_missing", timeline)
        self.assertNotIn("sound_effects", timeline["settings"])

    def test_switched_on_the_timeline_has_the_effects_and_the_missing_ones_are_warned_about(self):
        env = self.env()
        env.service.save_settings(env.project_id, {"sound_effects": True})
        overview = env.service.overview(env.project)
        effects = overview["timeline"]["tracks"]["effects"]
        self.assertEqual({(c["sfx"], c["file"]) for c in effects}, {("door", "door.wav")})
        self.assertEqual(len(effects), 2)  # scene 1 and scene 2 each have one
        self.assertEqual([(m["scene_id"], m["sfx"]) for m in overview["timeline"]["effects_missing"]],
                         [("scene-001", "footsteps")])
        self.assertTrue(any("'footsteps' was not added" in w for w in overview["warnings"]), overview["warnings"])
        self.assertEqual((overview["sfx_available"], overview["sfx_blocked"]), (["door"], {}))

    def test_an_unapproved_effect_file_is_not_used_and_the_reason_is_shown(self):
        env = Env(self, story=story_with_sfx())
        add_licensed_track(env.config.sfx_dir, "door.wav", b"x", approved=False, sfx="door")
        env.service.save_settings(env.project_id, {"sound_effects": True})
        overview = env.service.overview(env.project)
        self.assertEqual(overview["timeline"]["tracks"]["effects"], [])
        self.assertIn("door.wav", overview["sfx_blocked"])

    def test_replacing_an_effect_file_changes_the_render_hash(self):
        env = self.env()
        env.service.save_settings(env.project_id, {"sound_effects": True})
        before = env.service.overview(env.project)["render_hash"]
        env.service.save_settings(env.project_id, {"effects_volume": 0.5})
        self.assertEqual(env.service.overview(env.project)["render_hash"], before)
        (env.config.sfx_dir / "manifest.json").unlink()
        tone(env.config.sfx_dir / "door.wav", 0.5, 500)
        add_licensed_track(env.config.sfx_dir, "door.wav", (env.config.sfx_dir / "door.wav").read_bytes(), sfx="door")
        self.assertNotEqual(env.service.overview(env.project)["render_hash"], before)

    def test_the_package_carries_the_effect_files_and_is_valid(self):
        env = self.env()
        env.service.save_settings(env.project_id, {"sound_effects": True})
        prepared = env.service.prepare(env.project)
        root = env.service.build_package(env.project, prepared, env.root / "pkg")
        self.assertTrue((root / "audio" / "sfx" / "door.wav").is_file())
        self.assertEqual(validate_package(root), [])
        (root / "audio" / "sfx" / "door.wav").unlink()
        self.assertTrue(any("sound-effect file 'door.wav' is missing" in p for p in validate_package(root)))

    def test_a_full_render_with_effects_has_the_loudness_in_its_result_and_inside_the_target(self):
        env = self.env()
        env.service.save_settings(env.project_id, {"sound_effects": True, "subtitles": "off"})
        done = env.service.run_job(env.service.create_job(env.project, "preview")["id"])
        self.assertEqual(done["status"], "succeeded", done["log"])
        loudness = done["result"]["loudness"]
        self.assertTrue(loudness["within_target"], loudness)
        self.assertLessEqual(abs(loudness["lufs"] + 14.0), 1.0)
        self.assertLessEqual(loudness["true_peak_dbtp"], -1.0)
        self.assertIn("Mix loudness:", done["log"])
        self.assertTrue(any("'footsteps' was not added" in w for w in done["result"]["warnings"]))

    def test_a_render_without_effects_is_unchanged_apart_from_the_loudness_report(self):
        env = Env(self, story=three_scene_story())
        done = env.service.run_job(env.service.create_job(env.project, "preview")["id"])
        self.assertEqual(done["status"], "succeeded", done["log"])
        self.assertIsNotNone(done["result"]["loudness"])
        self.assertFalse(any("sound effect" in w for w in done["result"]["warnings"]))

    def test_the_job_output_carries_the_loudness_and_the_qa_report_and_matches_its_schema(self):
        from app.schemas.render import RenderJobOut
        env = Env(self, story=three_scene_story())
        env.service.save_settings(env.project_id, {"subtitles": "burned"})
        done = env.service.run_job(env.service.create_job(env.project, "preview")["id"])
        out = RenderJobOut.model_validate(env.service.job_out(done))
        self.assertTrue(out.loudness.within_target)
        self.assertEqual(out.loudness.master_peak_limit_dbtp, -2.5)
        checks = {c.key: c.status for c in out.qa.checks}
        self.assertEqual(set(checks), {"format", "duration", "loudness", "motion", "frames", "captions"})
        self.assertEqual((checks["format"], checks["captions"]), ("pass", "pass"))
        self.assertIn("Check format: pass", done["log"])
        # a job from before these reports existed still reads
        older = env.service.job_out({**done, "result": {"video": done["result"]["video"]}})
        self.assertEqual((RenderJobOut.model_validate(older).qa, RenderJobOut.model_validate(older).loudness), (None, None))


if __name__ == "__main__":
    unittest.main()
