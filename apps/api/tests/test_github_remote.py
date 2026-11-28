import dataclasses
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from fake_github import TOKEN, FakeGitHub, load_workflow, workflow_inputs, yaml
from render_fixtures import Env
from app.database import connect
from app.render_engine import service as service_module
from app.render_engine.archive import sha256_file
from app.render_engine.github_api import GitHubClient, GitHubConfig
from app.render_engine.github_callback import SIGNATURE_HEADER, TIMESTAMP_HEADER, CallbackError, verify
from app.render_engine.github_remote import (
    CALLBACK_STAGES, RENDER_END, RENDER_START, STEPS, apply_callback, artifact_name, release_tag, resume_remote_job,
    run_remote_job, step_state,
)
from app.render_engine.service import RenderNotReadyError, RenderSettingsError
from app.repositories import renders as repo
from app.visual_engine.raster import FrameRasterizer
from app.voice_engine.audio import AudioProcessor

READY = AudioProcessor().available() and FrameRasterizer().available()
NEEDS_YAML = unittest.skipIf(yaml is None, "PyYAML is required to read the workflow file")
OK_VIDEO = {"width": 640, "height": 360, "fps": 12, "duration_seconds": 16.0, "subtitles": "soft", "bytes": 5}


class Crash(BaseException):
    """Stands for the API process dying: not an Exception, so nothing in the job code catches it."""


def canned_success(**over):
    result = {"ok": True, "job_id": "x", "video": OK_VIDEO, "warnings": ["runner warning"], "render_seconds": 3.2}
    result.update(over)
    return {"returncode": 0, "files": {"video.mp4": b"video", "narration.wav": b"RIFF", "captions.srt": b"1\n",
                                       "storyboard.jpg": b"jpg", "render.log": b"Downloading the package\nDone in 3.2 s.\n",
                                       "result.json": json.dumps(result).encode()}}


def canned_failure(error="Drawing the frames failed: boom"):
    return {"returncode": 1, "files": {"render.log": b"Downloading the package\nFailed: boom\n",
                                       "result.json": json.dumps({"ok": False, "job_id": "x", "error": error}).encode()}}


class RemoteCase(unittest.TestCase):
    def setUp(self):
        self.env = Env(self)
        self.gh = FakeGitHub(self)
        self.gh.execute = False
        self.gh.canned = canned_success()
        self.now = [0.0]
        self.use(GitHubConfig(token=TOKEN, repo="me/story", api_url=self.gh.url, poll_seconds=1.0))

    # -- helpers
    def use(self, config):
        self.cfg = config
        self.env.service.config = dataclasses.replace(self.env.config, github=config)

    def client(self):
        return GitHubClient(self.cfg, sleep=lambda s: None)

    def sleep(self, seconds):
        time.sleep(0.01)
        self.now[0] += seconds

    def new_job(self):
        return self.env.service.create_job(self.env.project, "preview", "github")

    def run_job(self, job=None, cancel=None, sleep=None, **kw):
        job = job or self.new_job()
        run_remote_job(self.env.service, job["id"], cancel, client=self.client(), sleep=sleep or self.sleep,
                       clock=lambda: self.now[0], wall=lambda: 1_800_000_000.0, **kw)
        return self.get(job["id"])

    def get(self, job_id):
        return repo.get_job(self.env.conn, job_id)

    def get_last_job_id(self):
        return self.env.conn.execute("SELECT id FROM render_jobs ORDER BY created_at DESC, rowid DESC LIMIT 1").fetchone()[0]

    def export_dir(self, job):
        return self.env.config.exports_dir / job["project_id"] / job["id"]

    def assert_github_clean(self):
        self.assertEqual((self.gh.releases, self.gh.tags), ({}, set()), "the package release and tag must be deleted")


class SuccessTests(RemoteCase):
    def test_a_job_goes_through_github_and_arrives_as_a_normal_export_with_nothing_left_behind(self):
        job = self.run_job()
        self.assertEqual(job["status"], "succeeded", job["error"])
        self.assertEqual(job["progress"], 1)
        self.assertEqual(job["executor"], "github")
        out = self.export_dir(job)
        self.assertEqual(sorted(p.name for p in out.iterdir()),
                         ["captions.srt", "narration.wav", "project.json", "render.log", "storyboard.jpg", "video.mp4"])
        out_data = self.env.service.job_out(job)
        self.assertEqual(out_data["video"], OK_VIDEO)
        self.assertEqual(out_data["github_run_url"], f"https://github.com/me/story/actions/runs/{job['external_id']}")
        self.assertEqual({f["kind"] for f in out_data["files"]},
                         {"video", "narration", "captions", "storyboard", "project", "log"})
        data = json.loads((out / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(data["render"], {"width": 640, "height": 360, "fps": 12, "duration_seconds": 16.0})
        self.assertEqual(data["storyboard"], self.env.project["storyboard"])
        self.assertIn("timeline", data)
        self.assertEqual(job["result"]["warnings"][-1], "runner warning")
        self.assert_github_clean()
        self.assertEqual(self.gh.artifacts, {}, "the result is deleted from GitHub once it is safe here")
        self.assertEqual(self.gh.blob_auth, [None] * len(self.gh.blob_auth))
        self.assertGreaterEqual(len(self.gh.blob_auth), 1)  # the result came through a redirect to the storage host
        log = job["log"]
        self.assertIn("Uploading the package to GitHub", log)
        self.assertIn("waiting for a runner", log)
        self.assertIn("Done in 3.2 s.", log, "the runner's own log is added when no callback brought it")
        self.assertEqual((out / "render.log").read_text(encoding="utf-8"), log)
        self.assertEqual(list((self.env.config.render_dir).glob("**/*.zip")), [], "no zip is left on this machine")

    def test_the_run_is_titled_with_the_job_and_started_with_the_package_that_was_uploaded(self):
        digests = []
        original = GitHubClient.upload_asset

        def spy(client, release, file, name, content_type="application/zip"):
            digests.append((name, sha256_file(file)))
            return original(client, release, file, name, content_type)
        with mock.patch.object(GitHubClient, "upload_asset", spy):
            job = self.run_job()
        run = next(iter(self.gh.runs.values()))
        self.assertEqual(run.inputs["job_id"], job["id"])
        self.assertEqual(run.title, f"stvas-render {job['id']}")
        self.assertEqual(run.inputs["release_tag"], release_tag(job["id"]))
        self.assertEqual(run.inputs["quality"], "preview")
        self.assertEqual(run.inputs["callback_url"], "")
        self.assertEqual(digests, [(run.inputs["asset_name"], run.inputs["package_sha256"])])
        self.assertEqual(self.gh.assets, {}, "the package went away with its release")

    def test_a_github_without_run_ids_in_its_answer_is_handled_by_finding_the_run_by_title(self):
        self.gh.dispatch_returns_run_id = False
        job = self.run_job()
        self.assertEqual(job["status"], "succeeded", job["error"])
        self.assertEqual(self.gh.count("GET", r"/workflows/render-video.yml/runs"), 1)
        self.assertEqual(job["external_id"], str(next(iter(self.gh.runs))))

    def test_the_run_that_never_shows_up_is_reported_with_where_to_look(self):
        self.gh.dispatch_returns_run_id = False
        self.gh.inject("GET", r"/workflows/render-video.yml/runs", 200, times=100, body={"workflow_runs": []})
        job = self.run_job()
        self.assertEqual(job["status"], "failed")
        self.assertIn("did not appear", job["error"])
        self.assert_github_clean()

    def test_the_stages_follow_github_and_the_bar_only_moves_forward(self):
        self.gh.hold.clear()  # keep the run "in progress" for a few checks, as a real one would be
        seen = []
        original = repo.raise_progress

        def spy(conn, job_id, stage, progress):
            seen.append((stage, progress))
            return original(conn, job_id, stage, progress)
        slept = []

        def sleep(seconds):
            self.sleep(seconds)
            slept.append(seconds)
            if len(slept) == 3:
                self.gh.hold.set()
        with mock.patch.object(repo, "raise_progress", spy):
            self.run_job(sleep=sleep)
        stages = [s for s, _ in seen]
        for expected in ("package", "upload", "github-queued", "github-render", "collect"):
            self.assertIn(expected, stages)
        order = [stages.index(s) for s in ("package", "upload", "github-queued", "github-render", "collect")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(self.get(self.get_last_job_id())["progress"], 1)


class FailureTests(RemoteCase):
    def test_the_reason_the_runner_gives_becomes_the_reason_shown_and_the_run_log_is_kept(self):
        self.gh.canned = canned_failure()
        job = self.run_job()
        self.assertEqual(job["status"], "failed")
        self.assertEqual(job["error"], "Drawing the frames failed: boom")
        self.assertIn("Failed: boom", job["log"])
        self.assertIsNone(job["output_dir"])
        self.assertFalse(self.export_dir(job).exists())
        self.assert_github_clean()

    def test_a_run_that_crashed_without_leaving_a_result_points_to_the_run_page(self):
        self.gh.canned = {"returncode": 1, "files": {}}
        job = self.run_job()
        self.assertEqual(job["status"], "failed")
        self.assertIn("ended with 'failure' and left no result", job["error"])
        self.assertIn(f"https://github.com/me/story/actions/runs/{job['external_id']}", job["error"])
        self.assert_github_clean()

    def test_a_success_that_lacks_the_video_is_not_accepted(self):
        canned = canned_success()
        del canned["files"]["video.mp4"]
        self.gh.canned = canned
        job = self.run_job()
        self.assertEqual(job["status"], "failed")
        self.assertIn("missing video.mp4", job["error"])

    def test_a_result_that_says_ok_while_github_says_failure_is_a_failure(self):
        canned = canned_success()
        canned["returncode"] = 1
        self.gh.canned = canned
        job = self.run_job()
        self.assertEqual(job["status"], "failed", "GitHub's conclusion decides, not the content of a file")

    def test_a_failed_upload_stops_before_the_workflow_starts_and_removes_the_release(self):
        self.gh.inject("POST", r"/uploads/", 500, times=10)
        job = self.run_job()
        self.assertEqual(job["status"], "failed")
        self.assertIn("Uploading the package", job["error"])
        self.assertEqual(self.gh.runs, {})
        self.assert_github_clean()

    def test_a_refused_workflow_start_says_why_and_removes_the_release(self):
        self.use(dataclasses.replace(self.cfg, ref="no-such-branch"))
        job = self.run_job()
        self.assertEqual(job["status"], "failed")
        self.assertIn("No ref found", job["error"])
        self.assert_github_clean()

    def test_a_token_that_stops_working_mid_run_fails_at_once_with_the_token_hint(self):
        self.gh.hold.clear()
        self.gh.inject("GET", r"/actions/runs/\d+$", 401, times=1000)
        job = self.run_job()
        self.assertEqual(job["status"], "failed")
        self.assertIn("GITHUB_RENDER_TOKEN", job["error"])
        self.assertEqual(self.gh.count("GET", r"/actions/runs/\d+$"), 2)  # the one after dispatch, then the refused one

    def test_a_few_failed_checks_of_the_run_are_survived_but_a_long_outage_is_not(self):
        self.gh.inject("GET", r"/actions/runs/\d+$", 503, times=6)  # two polls' worth of retries
        job = self.run_job()
        self.assertEqual(job["status"], "succeeded", job["error"])
        self.assertIn("trying again", job["log"])

        self.gh.injections.clear()
        self.gh.canned = canned_success()
        self.gh.hold.clear()
        self.gh.inject("GET", r"/actions/runs/\d+$", 503, times=1000)
        second = self.run_job()
        self.assertEqual(second["status"], "failed")
        self.assertIn("GitHub answered with status 503", second["error"])

    def test_a_release_that_cannot_be_deleted_is_a_warning_with_instructions_not_a_failure(self):
        self.gh.inject("DELETE", r"/releases/\d+$", 500, times=10)
        job = self.run_job()
        self.assertEqual(job["status"], "succeeded", job["error"])
        self.assertIn("could not be deleted from GitHub", job["log"])
        self.assertIn("Releases page", job["log"])
        self.assertIn(release_tag(job["id"]), job["log"])

    def test_a_run_that_takes_too_long_is_stopped_on_github_and_reported(self):
        self.use(dataclasses.replace(self.cfg, timeout_minutes=1))
        self.gh.hold.clear()
        job = self.run_job()
        self.assertEqual(job["status"], "failed")
        self.assertIn("did not finish within 1 minutes", job["error"])
        self.assertTrue(next(iter(self.gh.runs.values())).cancelled)
        self.assert_github_clean()

    def test_the_project_disappearing_is_reported(self):
        job = self.new_job()
        self.env.conn.execute("PRAGMA foreign_keys = OFF")
        self.env.conn.execute("DELETE FROM projects WHERE id = ?", (job["project_id"],))
        self.env.conn.commit()
        result = self.run_job(job)
        self.assertEqual(result["status"], "failed")
        self.assertIn("no longer exists", result["error"])
        self.assertEqual(self.gh.requests, [])


class CancelTests(RemoteCase):
    def test_stopping_a_job_stops_the_run_on_github_and_cleans_up(self):
        self.gh.hold.clear()
        cancel = threading.Event()

        def sleep(seconds):
            self.sleep(seconds)
            if self.gh.runs and next(iter(self.gh.runs.values())).polls >= 3:
                cancel.set()
        job = self.run_job(cancel=cancel, sleep=sleep)
        self.assertEqual(job["status"], "cancelled")
        self.assertTrue(next(iter(self.gh.runs.values())).cancelled)
        self.assertIn("Stopping the GitHub run", job["log"])
        self.assertFalse(self.export_dir(job).exists())
        self.assert_github_clean()

    def test_stopping_before_the_workflow_starts_never_starts_it(self):
        cancel = threading.Event()
        cancel.set()
        job = self.run_job(cancel=cancel)
        self.assertEqual(job["status"], "cancelled")
        self.assertEqual(self.gh.runs, {})
        self.assert_github_clean()

    def test_a_run_that_ignores_the_stop_request_is_given_up_on_after_a_grace_period(self):
        self.gh.hold.clear()
        self.gh.inject("POST", r"/cancel$", 500, times=100)
        cancel = threading.Event()

        def sleep(seconds):
            self.sleep(seconds)
            if self.gh.runs and next(iter(self.gh.runs.values())).polls >= 3:
                cancel.set()
        job = self.run_job(cancel=cancel, sleep=sleep)
        self.assertEqual(job["status"], "cancelled")
        self.assertIn("did not take the stop request", job["log"])


class ResumeTests(RemoteCase):
    def crash_after_dispatch(self):
        self.gh.hold.clear()  # the run is still going on GitHub when the API "dies"
        job = self.new_job()
        with self.assertRaises(Crash):
            run_remote_job(self.env.service, job["id"], None, client=self.client(),
                           sleep=lambda s: (_ for _ in ()).throw(Crash()), clock=lambda: self.now[0])
        return job

    def test_a_job_running_on_github_survives_a_restart_and_finishes_when_followed_again(self):
        job = self.crash_after_dispatch()
        self.assertEqual(self.get(job["id"])["status"], "running")
        self.assertTrue(self.gh.releases, "the package is still on GitHub while the run needs it")

        interrupted = repo.interrupt_active(self.env.conn, keep_remote=True)
        self.assertEqual(interrupted, 0)
        self.assertEqual([j["id"] for j in repo.remote_jobs(self.env.conn)], [job["id"]])

        self.gh.hold.set()  # GitHub finishes while the API is back
        resume_remote_job(self.env.service, job["id"], None, client=self.client(), sleep=self.sleep, clock=lambda: self.now[0])
        done = self.get(job["id"])
        self.assertEqual(done["status"], "succeeded", done["error"])
        self.assertIn("following the GitHub run again", done["log"])
        data = json.loads((self.export_dir(done) / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(data["render"]["width"], 640)
        self.assertIn("timeline", data, "the project file written before the render is kept across the restart")
        self.assert_github_clean()
        self.assertEqual(repo.remote_jobs(self.env.conn), [])

    def test_only_jobs_that_were_already_started_on_github_are_kept_by_a_restart(self):
        started = self.crash_after_dispatch()
        queued_remote = self.env.conn.execute  # noqa: F841  (readability: the three below are made by hand)
        project_id = started["project_id"]
        mk = lambda executor: repo.create_job(self.env.conn, project_id, "preview", "h", {}, executor)  # noqa: E731
        queued_github, running_local, running_github_unsent = mk("github"), mk("local"), mk("github")
        repo.mark_running(self.env.conn, running_local["id"])
        repo.mark_running(self.env.conn, running_github_unsent["id"])
        self.assertEqual(repo.interrupt_active(self.env.conn, keep_remote=True), 3)
        statuses = {name: self.get(j["id"])["status"] for name, j in
                    [("started", started), ("queued", queued_github), ("local", running_local), ("unsent", running_github_unsent)]}
        self.assertEqual(statuses, {"started": "running", "queued": "failed", "local": "failed", "unsent": "failed"})
        self.assertEqual(repo.interrupt_active(self.env.conn), 1, "without keep_remote everything active is interrupted")

    def test_following_a_job_after_github_was_unconfigured_fails_it_with_what_to_set(self):
        job = self.crash_after_dispatch()
        self.use(GitHubConfig())
        resume_remote_job(self.env.service, job["id"], None, sleep=self.sleep, clock=lambda: self.now[0])
        done = self.get(job["id"])
        self.assertEqual(done["status"], "failed")
        self.assertIn("GITHUB_RENDER_TOKEN", done["error"])

    def test_resuming_a_job_that_is_not_running_does_nothing(self):
        job = self.run_job()
        before = self.get(job["id"])
        resume_remote_job(self.env.service, job["id"], None, client=self.client(), sleep=self.sleep, clock=lambda: self.now[0])
        self.assertEqual(self.get(job["id"]), before)


class CallbackApplicationTests(RemoteCase):
    def running(self, stage="github-render", executor="github"):
        job = repo.create_job(self.env.conn, self.env.project_id, "preview", "h", {}, executor)
        repo.mark_running(self.env.conn, job["id"])
        repo.raise_progress(self.env.conn, job["id"], stage, 0.31)
        return job["id"]

    def test_it_moves_the_bar_inside_the_render_band_and_adds_the_log_line(self):
        job_id = self.running()
        self.assertEqual(apply_callback(self.env.conn, job_id, "frames", 0.5, "Drawing 330 frames"), "accepted")
        job = self.get(job_id)
        self.assertEqual(job["stage"], "frames")
        self.assertAlmostEqual(job["progress"], RENDER_START + (RENDER_END - RENDER_START) * 0.5)
        self.assertIn("Drawing 330 frames", job["log"])

    def test_it_never_moves_the_bar_back_and_clamps_nonsense(self):
        job_id = self.running()
        apply_callback(self.env.conn, job_id, "encode", 0.9, None)
        high = self.get(job_id)["progress"]
        apply_callback(self.env.conn, job_id, "frames", 0.1, None)
        self.assertEqual(self.get(job_id)["progress"], high)
        apply_callback(self.env.conn, job_id, "finish", 7.0, None)
        self.assertLessEqual(self.get(job_id)["progress"], RENDER_END)

    def test_it_can_never_finish_a_job(self):
        job_id = self.running()
        for stage in ("finish", "done", "succeeded"):
            apply_callback(self.env.conn, job_id, stage, 1.0, "all done")
        self.assertEqual(self.get(job_id)["status"], "running")

    def test_after_the_render_step_a_late_message_only_adds_a_log_line(self):
        job_id = self.running(stage="github-upload")
        apply_callback(self.env.conn, job_id, "encode", 0.99, "late")
        job = self.get(job_id)
        self.assertEqual(job["stage"], "github-upload")
        self.assertIn("late", job["log"])

    def test_unknown_local_finished_and_unstarted_jobs_are_treated_as_they_should(self):
        self.assertEqual(apply_callback(self.env.conn, "nope", "frames", 0.5, None), "unknown")
        self.assertEqual(apply_callback(self.env.conn, self.running(executor="local"), "frames", 0.5, "x"), "ignored")
        queued = repo.create_job(self.env.conn, self.env.project_id, "preview", "h", {}, "github")
        self.assertEqual(apply_callback(self.env.conn, queued["id"], "frames", 0.5, "x"), "ignored")
        self.assertEqual(self.get(queued["id"])["log"], "")

    def test_the_stages_a_callback_may_set_are_all_known_to_the_screen(self):
        self.assertTrue({"check", "frames", "transitions", "audio", "encode", "finish"} <= set(CALLBACK_STAGES))


class StepStateTests(unittest.TestCase):
    def test_before_any_known_step_there_is_no_state_and_unknown_steps_are_ignored(self):
        self.assertIsNone(step_state([]))
        self.assertIsNone(step_state([{"name": "Set up job", "status": "completed"}, {"name": "Check out the code", "status": "queued"}]))

    def test_the_latest_started_step_decides_stage_and_progress(self):
        steps = [{"name": "Set up job", "status": "completed"}, {"name": "Check out the code", "status": "completed"},
                 {"name": "Set up Python", "status": "in_progress"}]
        stage, progress, key = step_state(steps)
        self.assertEqual((stage, key), ("github-setup", ("Set up Python", "in_progress")))
        self.assertEqual(progress, 0.18)
        steps[-1]["status"] = "completed"
        self.assertEqual(step_state(steps)[1], 0.21)

    def test_the_bar_values_of_the_steps_chain_without_gaps_or_overlap(self):
        for (_, _, _, end), (_, _, start, _) in zip(STEPS, STEPS[1:]):
            self.assertEqual(end, start)
        self.assertEqual(STEPS[0][2], 0.15)
        self.assertEqual(STEPS[-1][3], 0.92)
        self.assertEqual((RENDER_START, RENDER_END), (STEPS[3][2], STEPS[3][3]))


class ServiceTests(RemoteCase):
    def test_a_github_job_cannot_be_made_until_the_settings_exist_and_the_message_names_them(self):
        self.use(GitHubConfig())
        with self.assertRaisesRegex(RenderNotReadyError, "GITHUB_RENDER_TOKEN, GITHUB_RENDER_REPO"):
            self.env.service.create_job(self.env.project, "preview", "github")

    def test_an_unknown_executor_is_refused(self):
        with self.assertRaisesRegex(RenderSettingsError, "executor"):
            self.env.service.create_job(self.env.project, "preview", "cloud")

    def test_rendering_on_github_does_not_need_ffmpeg_on_this_machine(self):
        with mock.patch.object(service_module, "_ffmpeg_problem", return_value="FFmpeg is not installed."):
            with self.assertRaisesRegex(RenderNotReadyError, "FFmpeg"):
                self.env.service.create_job(self.env.project, "preview", "local")
            job = self.env.service.create_job(self.env.project, "preview", "github")
            overview = self.env.service.overview(self.env.project)
        self.assertEqual(job["executor"], "github")
        self.assertFalse(overview["ready"])
        self.assertTrue(overview["github"]["ready"])

    def test_the_overview_says_what_github_rendering_lacks(self):
        self.use(GitHubConfig())
        summary = self.env.service.overview(self.env.project)["github"]
        self.assertEqual((summary["configured"], summary["ready"], summary["callbacks"]), (False, False, False))
        self.assertEqual(summary["missing"], ["GITHUB_RENDER_TOKEN", "GITHUB_RENDER_REPO"])
        self.use(GitHubConfig(token="t", repo="a/b", callback_url="https://x", callback_secret="s"))
        summary = self.env.service.overview(self.env.project)["github"]
        self.assertEqual((summary["configured"], summary["ready"], summary["callbacks"], summary["repo"]), (True, True, True, "a/b"))

    def test_a_local_job_is_unchanged_by_all_this(self):
        job = self.env.service.create_job(self.env.project, "preview")
        self.assertEqual(job["executor"], "local")
        self.assertIsNone(self.env.service.job_out(job)["github_run_url"])


@unittest.skipUnless(READY, "ffmpeg with SVG support is required")
class RealRenderThroughFakeGitHubTests(RemoteCase):
    """The whole path, including a real render by the real runner program, with callbacks."""

    def setUp(self):
        super().setUp()
        self.gh.execute = True
        self.gh.callback_secret = "s3cret"
        self.db_path = self.env.root / "db.sqlite3"
        self.rejected, self.applied = [], []
        case = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                try:
                    verify("s3cret", self.headers.get(TIMESTAMP_HEADER), self.headers.get(SIGNATURE_HEADER), body)
                except CallbackError:
                    case.rejected.append(body)
                    self.send_response(401)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                data = json.loads(body)
                conn = connect(case.db_path)
                try:
                    apply_callback(conn, data["job_id"], data.get("stage"), data.get("progress"), data.get("message"))
                    job = repo.get_job(conn, data["job_id"])
                    case.applied.append((data.get("stage"), job["stage"], job["progress"]))
                finally:
                    conn.close()
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.use(dataclasses.replace(self.cfg, callback_url=f"http://127.0.0.1:{self.server.server_address[1]}",
                                     callback_secret="s3cret"))

    def test_a_real_video_is_rendered_on_the_fake_github_and_comes_back_with_live_progress(self):
        job = self.run_job()
        self.assertEqual(job["status"], "succeeded", job["error"])
        out = self.export_dir(job)
        self.assertGreater((out / "video.mp4").stat().st_size, 10_000)
        self.assertGreater((out / "narration.wav").stat().st_size, 1000)
        self.assertIn("-->", (out / "captions.srt").read_text(encoding="utf-8"))
        video = job["result"]["video"]
        self.assertEqual((video["width"], video["height"], video["fps"]), (640, 360, 12))
        self.assertEqual(json.loads((out / "project.json").read_text(encoding="utf-8"))["render"]["width"], 640)

        self.assertEqual(self.rejected, [], "every callback the runner sent was authentic")
        self.assertIn("frames", {a for a, _, _ in self.applied})
        bars = [p for _, _, p in self.applied]
        self.assertEqual(bars, sorted(bars), "the bar never went backwards")
        self.assertTrue(all(RENDER_START <= p <= RENDER_END + 1e-9 for p in bars))
        self.assertEqual(job["log"].count("Package received"), 1, "callback lines and the runner's log are not both added")
        self.assert_github_clean()
        run = next(iter(self.gh.runs.values()))
        self.assertEqual(run.inputs["callback_url"], self.cfg.callback_url)
        self.assertNotIn("s3cret", json.dumps(run.inputs), "the secret travels only as a repository secret")

    def test_the_same_job_rendered_without_callbacks_is_complete_too(self):
        self.use(dataclasses.replace(self.cfg, callback_url="", callback_secret=""))
        self.gh.callback_secret = ""
        job = self.run_job()
        self.assertEqual(job["status"], "succeeded", job["error"])
        self.assertEqual(self.applied, [])
        self.assertIn("Package received", job["log"], "without callbacks the log still comes from the downloaded result")


@NEEDS_YAML
class WorkflowContractTests(RemoteCase):
    """The workflow file and the code have to agree on names; nothing else checks that before a real run."""

    def setUp(self):
        super().setUp()
        self.workflow = load_workflow()
        self.steps = self.workflow["jobs"]["render"]["steps"]

    def test_the_inputs_the_backend_sends_are_exactly_the_inputs_the_workflow_declares(self):
        job = self.run_job()
        run = next(iter(self.gh.runs.values()))
        self.assertEqual(set(run.inputs), set(workflow_inputs(self.workflow)))
        self.assertEqual(self.get(job["id"])["status"], "succeeded")

    def test_the_progress_steps_are_the_workflows_steps_in_the_same_order(self):
        names = [s["name"] for s in self.steps]
        self.assertEqual([name for name, *_ in STEPS], names)

    def test_the_artifact_and_the_run_title_are_what_the_backend_looks_for(self):
        upload = next(s for s in self.steps if s["name"] == "Upload the result")
        self.assertEqual(upload["with"]["name"], "render-${{ inputs.job_id }}")
        self.assertEqual(artifact_name("abc"), "render-abc")
        self.assertIn("${{ inputs.job_id }}", self.workflow["run-name"])
        self.assertEqual(str(upload["if"]).replace(" ", ""), "${{always()}}")
        self.assertEqual(upload["with"]["path"], "render-out/")

    def test_the_workflow_asks_for_no_more_than_it_needs(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        job = self.workflow["jobs"]["render"]
        self.assertEqual(job["timeout-minutes"], GitHubConfig().timeout_minutes)
        self.assertRegex(job["runs-on"], r"^ubuntu-\d+\.\d+$", "a pinned image, not 'latest'")
        for step in self.steps:
            if "uses" in step:
                self.assertRegex(step["uses"], r"^actions/[\w-]+@v\d+$")
        self.assertNotIn("secrets.GITHUB", json.dumps(self.workflow))

    def test_the_only_secret_the_workflow_reads_is_the_callback_secret(self):
        import re
        used = set(re.findall(r"secrets\.(\w+)", json.dumps(self.workflow)))
        self.assertEqual(used, {"STVAS_CALLBACK_SECRET"})

    def test_the_package_checksum_is_of_the_zip_that_was_uploaded(self):
        digests = []
        original = GitHubClient.upload_asset

        def spy(client, release, file, name, content_type="application/zip"):
            digests.append(sha256_file(file))
            return original(client, release, file, name, content_type)
        with mock.patch.object(GitHubClient, "upload_asset", spy):
            self.run_job()
        self.assertEqual(digests, [next(iter(self.gh.runs.values())).inputs["package_sha256"]])


if __name__ == "__main__":
    unittest.main()
