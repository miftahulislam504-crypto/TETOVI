"""Phase 8: rendering several projects one after another."""
import copy
import unittest
from pathlib import Path

from fakes import VALID_STORY
from render_fixtures import Env
from app.render_engine.batch import (
    BatchInputError, BatchNothingToDoError, BatchNotFoundError, BatchService, derive_status,
)
from app.render_engine.service import RenderNotReadyError, RenderSettingsError
from app.repositories import batches as repo
from app.repositories import projects as projects_repo
from app.repositories import renders as renders_repo
from app.visual_engine.raster import FrameRasterizer
from app.voice_engine.audio import AudioProcessor

READY = AudioProcessor().available() and FrameRasterizer().available()


def batch(items, cancel=False):
    return {"cancel_requested": cancel, "items": [{"status": s} for s in items]}


class StatusTests(unittest.TestCase):
    def test_table(self):
        cases = [
            (["queued", "queued"], False, "queued"),
            (["running", "queued"], False, "running"),
            (["succeeded", "queued"], False, "running"),
            (["succeeded", "succeeded"], False, "succeeded"),
            (["succeeded", "failed"], False, "partial"),
            (["succeeded", "skipped"], False, "partial"),
            (["failed", "failed"], False, "failed"),
            (["failed", "skipped"], False, "failed"),
            (["cancelled", "cancelled"], False, "cancelled"),
            (["succeeded", "cancelled"], True, "cancelled"),
            (["succeeded", "cancelled"], False, "partial"),
        ]
        for items, cancel, expected in cases:
            self.assertEqual(derive_status(batch(items, cancel)), expected, (items, cancel))


class BatchEnv(Env):
    """Several projects in one database, each with voice, plus a stand-in worker for the render jobs."""

    def __init__(self, test, extra=2):
        super().__init__(test)
        self.ids = [self.project_id]
        for number in range(extra):
            self.ids.append(self.add_project(f"Story {number + 2}"))
        self.batches = BatchService(self.conn, self.service)
        self.outcomes = []  # what the next started jobs do: "succeeded", "failed", or "hold" (stays running)
        self.started = []

    def add_project(self, title, voice=True, status="approved"):
        project = projects_repo.create_project(self.conn, title=title, story_text="A story.", language="en",
                                               aspect_ratio="16:9", voice_id="placeholder-en")
        projects_repo.save_storyboard(self.conn, project["id"], copy.deepcopy(VALID_STORY))
        projects_repo.set_status(self.conn, project["id"], "approved")  # voice can only be made for an approved storyboard
        if voice:
            self.voice.generate(projects_repo.get_project(self.conn, project["id"]))
        if status != "approved":
            projects_repo.set_status(self.conn, project["id"], status)
        return project["id"]

    def start_job(self, job_id):
        self.started.append(job_id)
        outcome = self.outcomes.pop(0) if self.outcomes else "succeeded"
        renders_repo.mark_running(self.conn, job_id)
        if outcome == "hold":
            return
        if outcome == "failed":
            renders_repo.finish(self.conn, job_id, "failed", error="The encoder crashed.")
        else:
            renders_repo.finish(self.conn, job_id, "succeeded", result={})

    def run(self, batch_id, **kw):
        self.cancelled_jobs = []
        kw.setdefault("sleep", lambda seconds: None)
        self.batches.run(batch_id, self.start_job, self.cancelled_jobs.append, poll_seconds=0, **kw)
        return self.batches.get(batch_id)

    def statuses(self, batch_id):
        return [item["status"] for item in self.batches.get(batch_id)["items"]]


@unittest.skipUnless(READY, "ffmpeg with librsvg is required")
class CreateTests(unittest.TestCase):
    def setUp(self):
        self.env = BatchEnv(self)

    def test_ready_projects_are_queued_in_the_order_given(self):
        result = self.env.batches.create(list(reversed(self.env.ids)), "preview")
        self.assertEqual([i["project_id"] for i in result["items"]], list(reversed(self.env.ids)))
        self.assertEqual(result["status"], "queued")
        self.assertEqual((result["total"], result["counts"]["queued"], result["quality"], result["executor"]),
                         (3, 3, "preview", "local"))

    def test_the_default_name_counts_the_projects(self):
        self.assertEqual(self.env.batches.create(self.env.ids, "preview")["name"], "Batch of 3 projects")
        self.assertEqual(self.env.batches.create(self.env.ids[:1], "preview")["name"], "Batch of 1 project")
        self.assertEqual(self.env.batches.create(self.env.ids, "preview", name="  Friday run ")["name"], "Friday run")

    def test_a_project_that_is_not_ready_is_skipped_with_the_reason(self):
        not_ready = self.env.add_project("No voice", voice=False)
        result = self.env.batches.create(self.env.ids + [not_ready], "preview")
        skipped = result["items"][-1]
        self.assertEqual((skipped["status"], skipped["project_title"]), ("skipped", "No voice"))
        self.assertIn("voice", skipped["error"].lower())
        self.assertEqual(result["counts"]["skipped"], 1)
        self.assertEqual(result["progress"], round(1 / 4, 4))  # the skipped item is settled, the rest are not started

    def test_nothing_ready_is_refused_and_says_why_for_each(self):
        a = self.env.add_project("Alpha", voice=False)
        b = self.env.add_project("Beta", status="draft")
        with self.assertRaises(BatchNothingToDoError) as caught:
            self.env.batches.create([a, b], "preview")
        message = str(caught.exception)
        self.assertIn("Alpha", message)
        self.assertIn("Beta", message)
        self.assertEqual(repo.list_batches(self.env.conn), [])

    def test_bad_input(self):
        create = self.env.batches.create
        with self.assertRaises(BatchInputError):
            create([], "preview")
        with self.assertRaises(BatchInputError):
            create(self.env.ids[:1] * 2, "preview")
        with self.assertRaises(BatchInputError):
            create(["no-such-project"], "preview")
        with self.assertRaises(BatchInputError):
            create(["p"] * 1 + [f"x{i}" for i in range(50)], "preview")
        with self.assertRaises(RenderSettingsError):
            create(self.env.ids, "ultra")
        with self.assertRaises(RenderSettingsError):
            create(self.env.ids, "preview", "mainframe")
        self.assertEqual(repo.list_batches(self.env.conn), [])

    def test_github_must_be_set_up(self):
        with self.assertRaises(RenderNotReadyError):
            self.env.batches.create(self.env.ids, "preview", "github")

    def test_unknown_batch(self):
        with self.assertRaises(BatchNotFoundError):
            self.env.batches.get("nope")


@unittest.skipUnless(READY, "ffmpeg with librsvg is required")
class DriverTests(unittest.TestCase):
    def setUp(self):
        self.env = BatchEnv(self)

    def test_items_render_in_order_each_with_its_own_job_and_the_batch_quality(self):
        created = self.env.batches.create(self.env.ids, "standard")
        result = self.env.run(created["id"])
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual([i["project_id"] for i in result["items"]], self.env.ids)
        jobs = [renders_repo.get_job(self.env.conn, j) for j in self.env.started]
        self.assertEqual([j["project_id"] for j in jobs], self.env.ids)
        self.assertEqual({j["quality"] for j in jobs}, {"standard"})
        self.assertEqual([i["job_id"] for i in result["items"]], self.env.started)
        self.assertEqual(result["progress"], 1.0)

    def test_a_failure_does_not_stop_the_others(self):
        self.env.outcomes = ["succeeded", "failed", "succeeded"]
        result = self.env.run(self.env.batches.create(self.env.ids, "preview")["id"])
        self.assertEqual([i["status"] for i in result["items"]], ["succeeded", "failed", "succeeded"])
        self.assertEqual(result["items"][1]["error"], "The encoder crashed.")
        self.assertEqual(result["status"], "partial")

    def test_a_project_that_stopped_being_ready_fails_alone(self):
        created = self.env.batches.create(self.env.ids, "preview")
        projects_repo.set_status(self.env.conn, self.env.ids[1], "draft")
        result = self.env.run(created["id"])
        self.assertEqual([i["status"] for i in result["items"]], ["succeeded", "failed", "succeeded"])
        self.assertIn("approve", result["items"][1]["error"].lower())
        self.assertEqual(len(self.env.started), 2)

    def test_a_deleted_project_fails_alone(self):
        created = self.env.batches.create(self.env.ids, "preview")
        projects_repo.delete_project(self.env.conn, self.env.ids[0])
        result = self.env.run(created["id"])
        self.assertEqual([i["status"] for i in result["items"]], ["failed", "succeeded", "succeeded"])
        self.assertEqual(result["items"][0]["error"], "The project no longer exists.")
        self.assertEqual(result["items"][0]["project_title"], "River")  # the history keeps the title

    def test_a_project_busy_with_another_render_is_waited_for(self):
        busy = renders_repo.create_job(self.env.conn, self.env.ids[0], "final", "h", {}, "local")
        created = self.env.batches.create(self.env.ids[:1], "preview")
        waits = []

        def sleep(seconds):
            waits.append(seconds)
            renders_repo.finish(self.env.conn, busy["id"], "succeeded", result={})  # the other render ends

        result = self.env.run(created["id"], sleep=sleep)
        self.assertEqual(waits, [0])
        self.assertEqual(result["items"][0]["status"], "succeeded")
        self.assertEqual(len(self.env.started), 1)

    def test_stopped_before_starting_nothing_is_rendered(self):
        created = self.env.batches.create(self.env.ids, "preview")
        repo.request_cancel(self.env.conn, created["id"])
        result = self.env.run(created["id"])
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(self.env.started, [])
        self.assertIn("stopped", result["items"][0]["error"])

    def test_stopping_during_an_item_stops_its_render_and_the_rest(self):
        self.env.outcomes = ["hold"]
        created = self.env.batches.create(self.env.ids, "preview")

        def sleep(seconds):
            if not repo.cancel_requested(self.env.conn, created["id"]):
                self.env.batches.cancel(created["id"])  # the user presses Stop while item 1 renders
            elif self.env.cancelled_jobs:  # the driver has passed the stop on to the worker, which ends the job
                renders_repo.finish(self.env.conn, self.env.started[0], "cancelled", error="The render was stopped.")

        result = self.env.run(created["id"], sleep=sleep)
        self.assertEqual([i["status"] for i in result["items"]], ["cancelled"] * 3)
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(self.env.cancelled_jobs, [self.env.started[0]])
        self.assertEqual(len(self.env.started), 1)

    def test_an_item_stopped_just_before_it_starts_stays_cancelled(self):
        # The race the first real test run found: Stop lands after the driver read the item as
        # queued but before it started the item. The item must stay cancelled and render nothing.
        created = self.env.batches.create(self.env.ids[:1], "preview")
        item = repo.get_batch(self.env.conn, created["id"])["items"][0]
        self.env.batches.cancel(created["id"])
        self.env.batches._run_item(repo.get_batch(self.env.conn, created["id"]), item,
                                   self.env.start_job, lambda job_id: None, 0, lambda seconds: None)
        self.assertEqual(self.env.statuses(created["id"]), ["cancelled"])
        self.assertEqual(self.env.started, [])

    def test_start_item_only_starts_a_queued_item(self):
        created = self.env.batches.create(self.env.ids[:1], "preview")
        self.assertTrue(repo.start_item(self.env.conn, created["id"], 1, "t1"))
        self.assertFalse(repo.start_item(self.env.conn, created["id"], 1, "t2"))  # already running
        self.assertEqual(self.env.statuses(created["id"]), ["running"])

    def test_an_item_that_never_started_cannot_hang_a_batch_whose_project_vanished_mid_run(self):
        created = self.env.batches.create(self.env.ids[:1], "preview")
        self.env.outcomes = ["hold"]

        def sleep(seconds):
            projects_repo.delete_project(self.env.conn, self.env.ids[0])  # the job goes with the project

        result = self.env.run(created["id"], sleep=sleep)
        self.assertEqual(result["items"][0]["status"], "failed")
        self.assertIn("no longer exists", result["items"][0]["error"])

    def test_running_a_batch_twice_does_not_render_again(self):
        created = self.env.batches.create(self.env.ids[:1], "preview")
        self.env.run(created["id"])
        self.env.run(created["id"])
        self.assertEqual(len(self.env.started), 1)


@unittest.skipUnless(READY, "ffmpeg with librsvg is required")
class ReadingTests(unittest.TestCase):
    def setUp(self):
        self.env = BatchEnv(self)

    def test_progress_follows_the_running_job(self):
        created = self.env.batches.create(self.env.ids, "preview")
        first = renders_repo.create_job(self.env.conn, self.env.ids[0], "preview", "h", {}, "local")
        renders_repo.mark_running(self.env.conn, first["id"])
        renders_repo.update_progress(self.env.conn, first["id"], "frames", 0.6)
        repo.set_item(self.env.conn, created["id"], 1, status="running", job_id=first["id"])
        result = self.env.batches.get(created["id"])
        self.assertEqual(result["status"], "running")
        self.assertEqual(result["progress"], round(0.6 / 3, 4))
        self.assertEqual(result["items"][0]["job"]["stage"], "frames")

    def test_the_list_leaves_jobs_out_and_the_detail_includes_them(self):
        created = self.env.batches.create(self.env.ids, "preview")
        self.env.run(created["id"])
        self.assertTrue(all(i["job"] is None for i in self.env.batches.list()[0]["items"]))
        self.assertTrue(all(i["job"] is not None for i in self.env.batches.get(created["id"])["items"]))

    def test_the_newest_batch_is_listed_first(self):
        first = self.env.batches.create(self.env.ids[:1], "preview")
        second = self.env.batches.create(self.env.ids[:1], "preview")
        self.assertEqual([b["id"] for b in self.env.batches.list()], [second["id"], first["id"]])

    def test_a_job_that_ended_with_nobody_driving_is_picked_up_on_read(self):
        created = self.env.batches.create(self.env.ids[:1], "preview")
        job = renders_repo.create_job(self.env.conn, self.env.ids[0], "preview", "h", {}, "github")
        renders_repo.mark_running(self.env.conn, job["id"])
        repo.set_item(self.env.conn, created["id"], 1, status="running", job_id=job["id"])
        renders_repo.finish(self.env.conn, job["id"], "succeeded", result={})
        self.assertEqual(self.env.batches.get(created["id"])["status"], "succeeded")

    def test_a_restart_cancels_what_never_started_and_keeps_what_has_a_job(self):
        created = self.env.batches.create(self.env.ids, "preview")
        job = renders_repo.create_job(self.env.conn, self.env.ids[0], "preview", "h", {}, "local")
        repo.set_item(self.env.conn, created["id"], 1, status="running", job_id=job["id"])
        repo.set_item(self.env.conn, created["id"], 2, status="running")  # about to get its job
        renders_repo.interrupt_active(self.env.conn, keep_remote=True)
        repo.interrupt_unstarted(self.env.conn)
        result = self.env.batches.get(created["id"])
        self.assertEqual([i["status"] for i in result["items"]], ["failed", "failed", "cancelled"])
        self.assertIn("restarted", result["items"][0]["error"])
        self.assertEqual(result["status"], "failed")

    def test_cancel_marks_queued_items_and_asks_the_running_render_to_stop(self):
        created = self.env.batches.create(self.env.ids, "preview")
        job = renders_repo.create_job(self.env.conn, self.env.ids[0], "preview", "h", {}, "local")
        renders_repo.mark_running(self.env.conn, job["id"])
        repo.set_item(self.env.conn, created["id"], 1, status="running", job_id=job["id"])
        result = self.env.batches.cancel(created["id"])
        self.assertEqual([i["status"] for i in result["items"]], ["running", "cancelled", "cancelled"])
        self.assertTrue(renders_repo.get_job(self.env.conn, job["id"])["cancel_requested"])
        self.assertTrue(result["cancel_requested"])


@unittest.skipUnless(READY, "ffmpeg with librsvg is required")
class RetryTests(unittest.TestCase):
    def setUp(self):
        self.env = BatchEnv(self)

    def test_retry_takes_only_what_did_not_succeed(self):
        self.env.outcomes = ["succeeded", "failed", "succeeded"]
        created = self.env.batches.create(self.env.ids, "standard")
        self.env.run(created["id"])
        again = self.env.batches.retry(created["id"])
        self.assertEqual([i["project_id"] for i in again["items"]], [self.env.ids[1]])
        self.assertEqual((again["quality"], again["name"]), ("standard", "Batch of 3 projects (again)"))
        self.assertNotEqual(again["id"], created["id"])

    def test_retry_of_a_batch_that_all_succeeded_has_nothing_to_do(self):
        created = self.env.batches.create(self.env.ids, "preview")
        self.env.run(created["id"])
        with self.assertRaises(BatchNothingToDoError):
            self.env.batches.retry(created["id"])

    def test_retry_leaves_out_deleted_projects(self):
        self.env.outcomes = ["failed", "failed", "failed"]
        created = self.env.batches.create(self.env.ids, "preview")
        self.env.run(created["id"])
        projects_repo.delete_project(self.env.conn, self.env.ids[0])
        again = self.env.batches.retry(created["id"])
        self.assertEqual([i["project_id"] for i in again["items"]], self.env.ids[1:])


@unittest.skipUnless(READY, "ffmpeg with librsvg is required")
class RealRenderTests(unittest.TestCase):
    def test_two_projects_are_really_rendered_one_after_the_other(self):
        env = BatchEnv(self, extra=1)
        created = env.batches.create(env.ids, "preview")
        order = []

        def start_job(job_id):  # the worker, run on the spot: a real render
            order.append(job_id)
            env.service.run_job(job_id)

        env.batches.run(created["id"], start_job, lambda job_id: None, poll_seconds=0, sleep=lambda s: None)
        result = env.batches.get(created["id"])
        self.assertEqual(result["status"], "succeeded", [i["error"] for i in result["items"]])
        for item in result["items"]:
            files = {f["name"] for f in item["job"]["files"]}
            self.assertIn("video.mp4", files)
            self.assertTrue(Path(renders_repo.get_job(env.conn, item["job_id"])["output_dir"], "video.mp4").is_file())
            self.assertEqual((item["job"]["video"]["width"], item["job"]["video"]["height"]), (640, 360))
        self.assertEqual(len(order), 2)


if __name__ == "__main__":
    unittest.main()
