import tempfile
import unittest
from pathlib import Path

from app.database import connect, init_db
from app.repositories import projects as projects_repo
from app.repositories import renders as repo


class RenderRepositoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        init_db(Path(tmp.name) / "t.sqlite3")
        self.conn = connect(Path(tmp.name) / "t.sqlite3")
        self.addCleanup(self.conn.close)
        self.pid = projects_repo.create_project(self.conn, title="T", story_text="s", language="en", aspect_ratio="16:9")["id"]

    def new_job(self, quality="preview"):
        return repo.create_job(self.conn, self.pid, quality, "hash1", {"music": "off"})

    def test_settings_round_trip_and_default_to_none(self):
        self.assertIsNone(repo.get_settings(self.conn, self.pid))
        repo.save_settings(self.conn, self.pid, {"music": "off"})
        repo.save_settings(self.conn, self.pid, {"music": "generated"})
        self.assertEqual(repo.get_settings(self.conn, self.pid), {"music": "generated"})

    def test_job_lifecycle(self):
        job = self.new_job()
        self.assertEqual((job["status"], job["progress"], job["executor"]), ("queued", 0, "local"))
        self.assertEqual(repo.active_job(self.conn, self.pid)["id"], job["id"])
        repo.mark_running(self.conn, job["id"])
        repo.update_progress(self.conn, job["id"], "frames", 0.4)
        repo.append_log(self.conn, job["id"], "one")
        repo.append_log(self.conn, job["id"], "two")
        running = repo.get_job(self.conn, job["id"])
        self.assertEqual((running["status"], running["stage"], running["progress"]), ("running", "frames", 0.4))
        self.assertEqual(running["log"], "one\ntwo\n")
        repo.finish(self.conn, job["id"], "succeeded", result={"video": {"width": 1}})
        done = repo.get_job(self.conn, job["id"])
        self.assertEqual((done["status"], done["progress"], done["result"]), ("succeeded", 1.0, {"video": {"width": 1}}))
        self.assertIsNone(repo.active_job(self.conn, self.pid))
        self.assertEqual(repo.latest_success(self.conn, self.pid)["id"], job["id"])

    def test_progress_is_ignored_once_a_job_has_finished(self):
        job = self.new_job()
        repo.mark_running(self.conn, job["id"])
        repo.finish(self.conn, job["id"], "failed", error="boom")
        repo.update_progress(self.conn, job["id"], "frames", 0.9)
        done = repo.get_job(self.conn, job["id"])
        self.assertEqual((done["status"], done["progress"], done["error"]), ("failed", 0, "boom"))

    def test_the_log_keeps_only_its_newest_lines(self):
        job = self.new_job()
        for number in range(repo.LOG_LIMIT // 10):
            repo.append_log(self.conn, job["id"], f"line {number:05d}")
        log = repo.get_job(self.conn, job["id"])["log"]
        self.assertLessEqual(len(log), repo.LOG_LIMIT)
        self.assertTrue(log.rstrip().endswith(f"line {repo.LOG_LIMIT // 10 - 1:05d}"))

    def test_cancel_only_applies_to_unfinished_jobs(self):
        job = self.new_job()
        self.assertTrue(repo.request_cancel(self.conn, job["id"]))
        self.assertTrue(repo.cancel_requested(self.conn, job["id"]))
        repo.finish(self.conn, job["id"], "cancelled")
        self.assertFalse(repo.request_cancel(self.conn, job["id"]))

    def test_stop_cannot_cancel_a_job_a_worker_has_already_started(self):
        # The race the first real test run found: a worker started the job just after Stop read it
        # as queued. Stop must then leave it running (its worker stops it), not report it cancelled.
        job = self.new_job()
        self.assertTrue(repo.mark_running(self.conn, job["id"]))
        self.assertFalse(repo.cancel_queued(self.conn, job["id"], "Stopped before it started."))
        self.assertEqual(repo.get_job(self.conn, job["id"])["status"], "running")

    def test_a_queued_job_is_cancelled_and_then_a_worker_cannot_start_it(self):
        job = self.new_job()
        self.assertTrue(repo.cancel_queued(self.conn, job["id"], "Stopped before it started."))
        stopped = repo.get_job(self.conn, job["id"])
        self.assertEqual((stopped["status"], stopped["error"]), ("cancelled", "Stopped before it started."))
        self.assertFalse(repo.mark_running(self.conn, job["id"]))
        self.assertEqual(repo.get_job(self.conn, job["id"])["status"], "cancelled")

    def test_a_restart_fails_unfinished_jobs_and_leaves_finished_ones(self):
        queued, finished = self.new_job(), self.new_job()
        repo.finish(self.conn, finished["id"], "succeeded")
        running = self.new_job()
        repo.mark_running(self.conn, running["id"])
        self.assertEqual(repo.interrupt_active(self.conn), 2)
        self.assertEqual(repo.get_job(self.conn, queued["id"])["status"], "failed")
        self.assertIn("restarted", repo.get_job(self.conn, running["id"])["error"])
        self.assertEqual(repo.get_job(self.conn, finished["id"])["status"], "succeeded")

    def test_deleting_a_project_removes_its_jobs(self):
        self.new_job()
        projects_repo.delete_project(self.conn, self.pid)
        self.assertEqual(repo.list_jobs(self.conn, self.pid), [])


if __name__ == "__main__":
    unittest.main()
