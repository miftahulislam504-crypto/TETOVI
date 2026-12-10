import json
import subprocess
import threading
import unittest
from pathlib import Path
from unittest import mock

from render_fixtures import Env, add_licensed_track, three_scene_story
from app.render_engine import service as service_module
from app.render_engine.errors import RenderError
from app.render_engine.fonts import find_font
from app.render_engine.service import (
    RenderBusyError, RenderJobNotFoundError, RenderNotReadyError, RenderSettingsError,
)
from app.render_engine.video import probe
from app.repositories import projects as projects_repo
from app.repositories import renders as renders_repo
from app.visual_engine.raster import FrameRasterizer
from app.voice_engine.audio import AudioProcessor, concat

READY = AudioProcessor().available() and FrameRasterizer().available()


BENGALI = "নদীটি এক রাতেই রাস্তাটিকে গিলে ফেলেছিল।"


def streams(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name", "-of", "csv=p=0",
                          str(path)], capture_output=True, text=True).stdout.split()
    return sorted(line.split(",")[1] + ":" + line.split(",")[0] for line in out)


class ReadinessTests(unittest.TestCase):
    def test_without_voice_nothing_can_be_rendered_and_the_reason_is_given(self):
        env = Env(self, story=three_scene_story(), generate_voice=False)
        overview = env.service.overview(env.project)
        self.assertFalse(overview["ready"])
        failing = [c["key"] for c in overview["checks"] if not c["ok"]]
        self.assertIn("voice", failing)
        self.assertIsNone(overview["timeline"])
        with self.assertRaisesRegex(RenderNotReadyError, "voice"):
            env.service.create_job(env.project, "preview")

    def test_an_unapproved_storyboard_blocks_a_render(self):
        env = Env(self, story=three_scene_story())
        projects_repo.set_status(env.conn, env.project_id, "draft")
        self.assertIn("approved", [c["key"] for c in env.service.overview(env.project)["checks"] if not c["ok"]])

    def test_a_ready_project_shows_its_timeline_and_the_sizes_of_each_quality(self):
        env = Env(self, story=three_scene_story())
        overview = env.service.overview(env.project)
        self.assertTrue(overview["ready"], overview["checks"])
        timeline = overview["timeline"]
        self.assertEqual(len(timeline["scenes"]), 3)
        self.assertGreater(timeline["duration_seconds"], 6)
        self.assertEqual([(q["id"], q["width"], q["height"], q["fps"]) for q in overview["qualities"]],
                         [("preview", 640, 360, 12), ("standard", 1280, 720, 24), ("final", 1920, 1080, 30)])
        self.assertEqual(overview["default_quality"], "final")
        self.assertIsNone(overview["latest_render"])
        self.assertFalse(overview["latest_is_current"])

    def test_settings_are_saved_validated_and_change_the_timeline(self):
        env = Env(self, story=three_scene_story())
        with self.assertRaises(RenderSettingsError):
            env.service.save_settings(env.project_id, {"music": "file", "music_file": "missing.mp3"})
        with self.assertRaises(RenderSettingsError):
            env.service.save_settings(env.project_id, {"music_volume": 3})
        env.service.save_settings(env.project_id, {"music": "off", "ambience": False})
        tracks = env.service.overview(env.project)["timeline"]["tracks"]
        self.assertEqual((tracks["music"], tracks["sfx"]), ([], []))

    def test_music_files_in_the_music_folder_are_listed(self):
        env = Env(self, story=three_scene_story())
        add_licensed_track(env.config.music_dir, "b.wav", concat([1.0]))
        add_licensed_track(env.config.music_dir, "a.mp3", b"x")
        (env.config.music_dir / "notes.txt").write_text("not music")
        self.assertEqual(env.service.music_files(), ["a.mp3", "b.wav"])

    def test_a_file_without_a_licence_record_is_not_listed_and_the_reason_is_shown(self):
        env = Env(self, story=three_scene_story())
        env.config.music_dir.mkdir()
        (env.config.music_dir / "mine.mp3").write_bytes(b"x")
        add_licensed_track(env.config.music_dir, "wait.mp3", b"y", approved=False)
        self.assertEqual(env.service.music_files(), [])
        overview = env.service.overview(env.project)
        self.assertIn("no licence record", overview["music_blocked"]["mine.mp3"])
        self.assertIn("not approved", overview["music_blocked"]["wait.mp3"])
        with self.assertRaises(RenderSettingsError):
            env.service.save_settings(env.project_id, {"music": "file", "music_file": "mine.mp3"})

    def test_only_one_render_per_project_at_a_time(self):
        env = Env(self, story=three_scene_story())
        env.service.create_job(env.project, "preview")
        with self.assertRaises(RenderBusyError):
            env.service.create_job(env.project, "preview")

    def test_a_bad_quality_is_refused(self):
        env = Env(self, story=three_scene_story())
        with self.assertRaises(RenderSettingsError):
            env.service.create_job(env.project, "ultra")


@unittest.skipUnless(READY, "ffmpeg with SVG support is required")
class RenderTests(unittest.TestCase):
    def test_a_full_render_makes_every_deliverable_and_the_video_matches_the_timeline(self):
        env = Env(self, story=three_scene_story())
        env.service.save_settings(env.project_id, {"subtitles": "both"})
        job = env.service.create_job(env.project, "preview")
        done = env.service.run_job(job["id"])
        self.assertEqual((done["status"], done["error"], done["progress"]), ("succeeded", None, 1.0), done["log"])
        out = env.service.job_out(done)
        self.assertEqual({f["name"] for f in out["files"]},
                         {"video.mp4", "narration.wav", "captions.srt", "storyboard.jpg", "project.json", "render.log"})
        video = Path(done["output_dir"]) / "video.mp4"
        facts = probe(video)
        timeline = env.service.overview(env.project)["timeline"]
        self.assertEqual((facts["width"], facts["height"], facts["video_codec"], facts["audio_codec"]), (640, 360, "h264", "aac"))
        self.assertEqual(facts["frames"], round(timeline["duration_seconds"] * 12))
        self.assertAlmostEqual(facts["duration"], timeline["duration_seconds"], delta=0.15)
        self.assertIn("subtitle:mov_text", streams(video))  # subtitles = both: drawn in and also a track
        self.assertEqual(out["video"]["subtitles"], "both")
        project_export = json.loads((Path(done["output_dir"]) / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(project_export["timeline"]["duration_seconds"], timeline["duration_seconds"])
        self.assertIn("Finished.", (Path(done["output_dir"]) / "render.log").read_text())
        self.assertGreater((Path(done["output_dir"]) / "storyboard.jpg").stat().st_size, 5000)
        self.assertFalse((Path(done["output_dir"]) / "work").exists())  # scratch files are cleaned up
        self.assertFalse((env.config.render_dir / env.project_id / job["id"]).exists())  # and so is the package, after pruning

    def test_a_finished_render_is_current_until_the_project_changes(self):
        env = Env(self, story=three_scene_story())
        env.service.save_settings(env.project_id, {"subtitles": "off", "music": "off", "ambience": False})
        done = env.service.run_job(env.service.create_job(env.project, "preview")["id"])
        self.assertEqual(done["status"], "succeeded", done["log"])
        self.assertTrue(env.service.overview(env.project)["latest_is_current"])
        self.assertTrue(env.service.is_current(env.project, done))
        env.service.save_settings(env.project_id, {"music": "generated"})
        self.assertFalse(env.service.overview(env.project)["latest_is_current"])

    def test_music_from_a_file_and_soft_subtitles(self):
        env = Env(self, story=three_scene_story())
        add_licensed_track(env.config.music_dir, "song.wav", concat([2.0]))
        env.service.save_settings(env.project_id, {"music": "file", "music_file": "song.wav", "subtitles": "soft",
                                                   "ambience": False})
        done = env.service.run_job(env.service.create_job(env.project, "preview")["id"])
        self.assertEqual(done["status"], "succeeded", done["log"])
        self.assertEqual(done["result"]["video"]["subtitles"], "soft")
        self.assertIn("subtitle:mov_text", streams(Path(done["output_dir"]) / "video.mp4"))

    def test_without_a_usable_font_burned_subtitles_become_a_track_and_say_so(self):
        env = Env(self, story=three_scene_story())
        env.service.save_settings(env.project_id, {"music": "off", "ambience": False, "subtitles": "burned"})
        with mock.patch.object(service_module, "find_font", return_value=None):
            done = env.service.run_job(env.service.create_job(env.project, "preview")["id"])
        self.assertEqual(done["status"], "succeeded", done["log"])
        self.assertEqual(done["result"]["video"]["subtitles"], "soft")
        self.assertTrue(any("font" in w for w in done["result"]["warnings"]), done["result"]["warnings"])
        self.assertIn("subtitle:mov_text", streams(Path(done["output_dir"]) / "video.mp4"))

    @unittest.skipUnless(find_font(BENGALI), "no installed font covers Bengali")
    def test_a_bengali_story_gets_its_subtitles_drawn_into_the_picture(self):
        story = three_scene_story()
        story["language"] = "bn"
        for scene in story["scenes"]:
            scene["narration"] = BENGALI + " ভোরের আলোয় সবকিছু ধূসর দেখাচ্ছিল।"
            for line in scene["dialogue"]:
                line["text"] = "আমরা কি এখনও পার হতে পারব?"
        env = Env(self, story=story, language="bn")
        env.service.save_settings(env.project_id, {"music": "off", "ambience": False, "subtitles": "burned"})
        done = env.service.run_job(env.service.create_job(env.project, "preview")["id"])
        self.assertEqual(done["status"], "succeeded", done["log"])
        self.assertEqual(done["result"]["video"]["subtitles"], "burned")
        self.assertEqual([w for w in done["result"]["warnings"] if "font" in w], [])
        self.assertIn("ফেলেছিল", (Path(done["output_dir"]) / "captions.srt").read_text(encoding="utf-8"))

    def test_subtitles_are_off_by_default_but_the_srt_file_is_still_made(self):
        env = Env(self, story=three_scene_story())
        env.service.save_settings(env.project_id, {"music": "off", "ambience": False})
        done = env.service.run_job(env.service.create_job(env.project, "preview")["id"])
        self.assertEqual(done["status"], "succeeded", done["log"])
        self.assertEqual(done["result"]["video"]["subtitles"], "off")
        srt = (Path(done["output_dir"]) / "captions.srt").read_text(encoding="utf-8")
        self.assertIn("-->", srt)
        self.assertNotIn("subtitle", streams(Path(done["output_dir"]) / "video.mp4"))

    def test_a_line_that_failed_the_audio_check_gives_a_warning_but_the_render_goes_on(self):
        import json as _json
        env = Env(self, story=three_scene_story())
        env.service.save_settings(env.project_id, {"music": "off", "ambience": False})
        done = env.service.run_job(env.service.create_job(env.project, "preview")["id"])
        self.assertEqual([w for w in done["result"]["warnings"] if "audio check" in w], [])  # a clean project: no warning
        bad = {"status": "fail", "basis": "voice", "metrics": {}, "issues": [{"code": "too_slow", "level": "fail", "message": "x"}]}
        env.conn.execute("UPDATE audio_segments SET qa_json = ? WHERE id = (SELECT id FROM audio_segments LIMIT 1)",
                         (_json.dumps(bad),))
        env.conn.commit()
        done = env.service.run_job(env.service.create_job(env.project, "preview")["id"])
        self.assertEqual(done["status"], "succeeded", done["log"])
        self.assertTrue(any("1 line(s) failed the audio check" in w for w in done["result"]["warnings"]),
                        done["result"]["warnings"])

    def test_stopping_a_render_leaves_nothing_behind(self):
        env = Env(self, story=three_scene_story())
        job = env.service.create_job(env.project, "preview")
        event = threading.Event()
        event.set()
        done = env.service.run_job(job["id"], event)
        self.assertEqual(done["status"], "cancelled")
        self.assertFalse(Path(done["output_dir"]).exists())
        self.assertIsNone(done["result"])
        self.assertEqual(renders_repo.latest_success(env.conn, env.project_id), None)
        self.assertFalse((env.config.render_dir / env.project_id / job["id"]).exists())  # the package goes too

    def test_cancelling_a_queued_job_ends_it_at_once_and_it_is_never_run(self):
        env = Env(self, story=three_scene_story())
        job = env.service.create_job(env.project, "preview")
        self.assertEqual(env.service.cancel(job["id"])["status"], "cancelled")
        self.assertEqual(env.service.run_job(job["id"])["status"], "cancelled")
        self.assertIsNone(env.service.create_job(env.project, "preview")["finished_at"])  # a new render may start

    def test_a_voice_file_that_vanishes_fails_the_job_with_a_reason(self):
        env = Env(self, story=three_scene_story())
        job = env.service.create_job(env.project, "preview")
        for wav in (env.root / "audio").rglob("*.wav"):
            wav.unlink()
        done = env.service.run_job(job["id"])
        self.assertEqual(done["status"], "failed")
        self.assertTrue(done["error"])
        self.assertIn("Failed:", done["log"])

    def test_an_internal_error_is_reported_and_logged_not_raised(self):
        env = Env(self, story=three_scene_story())
        job = env.service.create_job(env.project, "preview")
        with mock.patch.object(service_module, "render_package", side_effect=ValueError("boom")):
            done = env.service.run_job(job["id"])
        self.assertEqual(done["status"], "failed")
        self.assertIn("boom", done["error"])
        self.assertIn("Traceback", done["log"])

    def test_an_ffmpeg_failure_names_the_problem(self):
        env = Env(self, story=three_scene_story())
        job = env.service.create_job(env.project, "preview")
        with mock.patch.object(service_module, "render_package", side_effect=RenderError("ffmpeg failed: nope")):
            done = env.service.run_job(job["id"])
        self.assertEqual((done["status"], done["error"]), ("failed", "ffmpeg failed: nope"))


class FilesAndCleanupTests(unittest.TestCase):
    def test_only_the_known_files_of_a_finished_job_can_be_read(self):
        env = Env(self, story=three_scene_story(), generate_voice=False)
        job = renders_repo.create_job(env.conn, env.project_id, "preview", "h", {})
        out = env.root / "exports" / env.project_id / job["id"]
        out.mkdir(parents=True)
        (out / "video.mp4").write_bytes(b"x")
        (out / "secret.txt").write_text("no")
        renders_repo.set_output_dir(env.conn, job["id"], str(out))
        with self.assertRaises(RenderJobNotFoundError):  # not finished yet
            env.service.export_path(job["id"], "video.mp4")
        renders_repo.finish(env.conn, job["id"], "succeeded")
        self.assertEqual(env.service.export_path(job["id"], "video.mp4"), out / "video.mp4")
        for bad in ("secret.txt", "../video.mp4", "..\\video.mp4", "captions.srt"):
            with self.subTest(name=bad), self.assertRaises(RenderJobNotFoundError):
                env.service.export_path(job["id"], bad)
        with self.assertRaises(RenderJobNotFoundError):
            env.service.export_path("nope", "video.mp4")

    def test_only_the_newest_renders_are_kept_on_disk(self):
        env = Env(self, story=three_scene_story(), generate_voice=False)
        made = []
        for number in range(service_module.KEEP_RENDERS + 2):
            job = renders_repo.create_job(env.conn, env.project_id, "preview", f"h{number}", {})
            out = env.root / "exports" / env.project_id / job["id"]
            out.mkdir(parents=True)
            (out / "video.mp4").write_bytes(b"x")
            renders_repo.set_output_dir(env.conn, job["id"], str(out))
            renders_repo.finish(env.conn, job["id"], "succeeded")
            made.append((job["id"], out))
        env.service._prune(env.project_id)
        kept = [out.exists() for _, out in made]
        self.assertEqual(kept, [False, False] + [True] * service_module.KEEP_RENDERS)
        self.assertIsNone(renders_repo.get_job(env.conn, made[0][0])["output_dir"])
        self.assertEqual(env.service.job_out(renders_repo.get_job(env.conn, made[0][0]))["files"], [])

    def test_deleting_a_project_removes_its_render_folders(self):
        env = Env(self, story=three_scene_story(), generate_voice=False)
        for folder in (env.config.render_dir, env.config.exports_dir):
            (folder / env.project_id).mkdir(parents=True)
            ((folder / env.project_id) / "x").write_text("x")
        service_module.remove_project_renders(env.config.render_dir, env.config.exports_dir, env.project_id)
        self.assertFalse((env.config.render_dir / env.project_id).exists())
        self.assertFalse((env.config.exports_dir / env.project_id).exists())


if __name__ == "__main__":
    unittest.main()
