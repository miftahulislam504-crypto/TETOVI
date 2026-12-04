"""Phase 9.1: the background analysis worker, without HTTP."""
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from app.database import connect, init_db
from app.llm.base import LLMCancelledError, LLMHealth, LLMResponseError, LLMTimeoutError, LLMUnavailableError
from app.repositories import projects as repo
from app.story_engine.analysis_job import failure_text, run_analysis
from app.story_engine.analyzer import StoryAnalysisError, StoryAnalyzer
from fakes import FakeLLM, valid_story_json


class StreamingFakeLLM:
    """Like the Ollama client: `bind` returns a copy that reports the characters it has received
    and stops when the cancel event is set. `during_call` runs in the middle of the model call."""

    model = "fake-model"

    def __init__(self, answer, during_call=None, chunks=(300, 1500)):
        self.answer, self.during_call, self.chunks = answer, during_call, chunks
        self._cancel = self._on_stream = None

    def bind(self, *, cancel=None, on_stream=None):
        copy = StreamingFakeLLM(self.answer, self.during_call, self.chunks)
        copy._cancel, copy._on_stream = cancel, on_stream
        return copy

    def chat_json(self, messages, json_schema=None):
        for size in self.chunks:
            if self._cancel is not None and self._cancel.is_set():
                raise LLMCancelledError("stopped")
            if self._on_stream:
                self._on_stream(size)
            if self.during_call:
                self.during_call()
        if self._cancel is not None and self._cancel.is_set():
            raise LLMCancelledError("stopped")
        return self.answer

    def health(self):
        return LLMHealth(reachable=True, model=self.model, model_available=True)


class WorkerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "t.sqlite3"
        init_db(self.db)
        self.conn = connect(self.db)
        self.addCleanup(self.conn.close)
        self.project = repo.create_project(self.conn, title="T", story_text="A boy crosses a river.",
                                           language="en", aspect_ratio="16:9")

    def new_job(self):
        return repo.create_job(self.conn, self.project["id"], "analyze_story", status="queued")["id"]

    def run_job(self, llm, job_id=None, cancel=None, **kw):
        job_id = job_id or self.new_job()
        run_analysis(self.db, job_id, self.project["id"], llm, 1, cancel, stream_interval=0, **kw)
        return repo.get_job(self.conn, job_id)

    def test_progress_moves_with_the_characters_the_model_has_written(self):
        seen = []
        job_id = self.new_job()

        def look():
            job = repo.get_job(self.conn, job_id)
            seen.append((job["status"], job["stage"], round(job["progress"], 3), job["message"]))

        job = self.run_job(StreamingFakeLLM(valid_story_json(), during_call=look), job_id)
        self.assertEqual(job["status"], "succeeded")
        statuses = {status for status, *_ in seen}
        self.assertEqual(statuses, {"running"})
        bars = [progress for _, _, progress, _ in seen]
        self.assertEqual(bars, sorted(bars))                      # never goes back
        self.assertGreater(bars[-1], bars[0])                      # and moves while the model writes
        self.assertTrue(all(0.08 <= bar < 0.67 for bar in bars))  # the first of two attempts gets 70% of the model's part
        self.assertIn("1,500 characters so far", seen[-1][3])
        self.assertEqual(job["progress"], 1.0)

    def test_the_bar_reaches_most_of_the_way_during_a_single_successful_attempt(self):
        # With three attempts allowed the bar used to be split evenly, so one attempt that took
        # a minute left it near the start. The first attempt now carries most of the bar.
        bars = []
        job_id = self.new_job()
        llm = StreamingFakeLLM(valid_story_json(), chunks=(6000,),
                               during_call=lambda: bars.append(repo.get_job(self.conn, job_id)["progress"]))
        run_analysis(self.db, job_id, self.project["id"], llm, 2, stream_interval=0)  # max_retries=2: three attempts
        self.assertGreater(bars[-1], 0.5)

    def test_the_story_stages_are_named_in_order(self):
        stages = []
        original = repo.update_job

        def spy(conn, job_id, **kw):
            if kw.get("stage"):
                stages.append(kw["stage"])
            return original(conn, job_id, **kw)

        repo.update_job = spy
        try:
            self.run_job(FakeLLM([valid_story_json()]))
        finally:
            repo.update_job = original
        self.assertEqual(stages, ["reading", "cleaning", "asking_model", "checking", "saving"])

    def test_stopping_in_the_middle_of_the_model_call_stops_it_and_changes_nothing(self):
        cancel = threading.Event()
        job = self.run_job(StreamingFakeLLM(valid_story_json(), during_call=cancel.set), cancel=cancel)
        self.assertEqual(job["status"], "cancelled")
        self.assertIn("not changed", job["message"])
        self.assertEqual(repo.get_project(self.conn, self.project["id"])["status"], "draft")

    def test_a_stop_that_comes_after_the_model_finished_still_wins(self):
        cancel = threading.Event()

        class LateStop(FakeLLM):
            def chat_json(self_inner, messages, json_schema=None):  # noqa: N805
                answer = super().chat_json(messages, json_schema)
                cancel.set()
                return answer

        job = self.run_job(LateStop([valid_story_json()]), cancel=cancel)
        self.assertEqual(job["status"], "cancelled")
        self.assertIsNone(repo.get_project(self.conn, self.project["id"])["storyboard"])

    def test_a_stop_in_the_last_moment_before_saving_is_still_honoured(self):
        # The analyzer checks for a stop between its own steps. A stop that lands after its last
        # check, while the worker is about to save, must still win and leave the project alone.
        cancel = threading.Event()
        real = StoryAnalyzer.analyze

        def analyze_then_stop(self_inner, *args, **kwargs):  # noqa: N805
            result = real(self_inner, *args, **kwargs)
            cancel.set()
            return result

        with mock.patch.object(StoryAnalyzer, "analyze", analyze_then_stop):
            job = self.run_job(FakeLLM([valid_story_json()]), cancel=cancel)
        self.assertEqual(job["status"], "cancelled")
        self.assertIsNone(repo.get_project(self.conn, self.project["id"])["storyboard"])

    def test_a_job_cancelled_while_it_waited_is_not_run(self):
        job_id = self.new_job()
        self.assertTrue(repo.cancel_queued_job(self.conn, job_id, "Stopped before it started."))
        llm = FakeLLM([valid_story_json()])
        job = self.run_job(llm, job_id)
        self.assertEqual((job["status"], len(llm.calls)), ("cancelled", 0))

    def test_stopping_cannot_cancel_a_job_a_worker_already_claimed(self):
        job_id = self.new_job()
        self.assertTrue(repo.claim_job(self.conn, job_id))
        self.assertFalse(repo.cancel_queued_job(self.conn, job_id, "x"))
        self.assertEqual(repo.get_job(self.conn, job_id)["status"], "running")

    def test_a_bug_in_the_worker_ends_the_job_as_failed_not_running_forever(self):
        class Broken(FakeLLM):
            def chat_json(self, messages, json_schema=None):
                raise RuntimeError("boom")

        job = self.run_job(Broken([]))
        self.assertEqual(job["status"], "failed")
        self.assertIn("boom", job["error"])

    def test_the_project_deleted_mid_run_does_not_crash_the_worker(self):
        job_id = self.new_job()
        repo.delete_project(self.conn, self.project["id"])
        run_analysis(self.db, job_id, self.project["id"], FakeLLM([]), 1, stream_interval=0)  # must not raise


class FailureTextTests(unittest.TestCase):
    def test_every_failure_names_what_happened_and_what_to_do(self):
        cases = [
            (LLMUnavailableError("Cannot reach Ollama at http://x"), "Cannot reach Ollama", "ollama serve"),
            (LLMTimeoutError("Ollama did not answer within 300 s."), "did not answer within 300 s", "smaller model"),
            (LLMResponseError("model 'm' not found"), "not found", "ollama pull m"),
            (StoryAnalysisError("x", attempts=3, last_error="y"), "3 attempts", "larger model"),
            (ValueError("odd"), "Unexpected error: odd", "Try again"),
        ]
        for exc, cause, next_step in cases:
            text = failure_text(exc, "m")
            self.assertIn(cause, text)
            self.assertIn(next_step, text)

    def test_a_timeout_is_not_described_as_ollama_being_off(self):
        self.assertNotIn("ollama serve", failure_text(LLMTimeoutError("slow"), "m"))


class MigrationTests(unittest.TestCase):
    def test_a_database_made_before_phase_9_gets_the_job_columns_and_keeps_its_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "old.sqlite3"
            old = sqlite3.connect(path)
            old.executescript(
                "CREATE TABLE projects (id TEXT PRIMARY KEY, title TEXT NOT NULL, story_text TEXT NOT NULL,"
                " language TEXT NOT NULL, aspect_ratio TEXT NOT NULL, target_duration_seconds INTEGER,"
                " voice_id TEXT, status TEXT NOT NULL DEFAULT 'draft', storyboard_json TEXT,"
                " created_at TEXT NOT NULL, updated_at TEXT NOT NULL);"
                "CREATE TABLE generation_jobs (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, kind TEXT NOT NULL,"
                " status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, error TEXT, created_at TEXT NOT NULL,"
                " finished_at TEXT);"
                "INSERT INTO projects VALUES ('p','T','s','en','16:9',NULL,NULL,'draft',NULL,'t','t');"
                "INSERT INTO generation_jobs VALUES ('j','p','analyze_story','succeeded',1,NULL,'t','t');")
            old.commit()
            old.close()

            init_db(path)
            init_db(path)  # running it again is harmless

            conn = connect(path)
            try:
                job = repo.get_job(conn, "j")
                self.assertEqual((job["status"], job["stage"], job["progress"], job["warnings"]), ("succeeded", "", 0, []))
                repo.update_job(conn, repo.create_job(conn, "p", "analyze_story", "queued")["id"], progress=0.5)
            finally:
                conn.close()


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        init_db(Path(tmp.name) / "t.sqlite3")
        self.conn = connect(Path(tmp.name) / "t.sqlite3")
        self.addCleanup(self.conn.close)
        self.pid = repo.create_project(self.conn, title="T", story_text="s", language="en", aspect_ratio="16:9")["id"]

    def test_progress_is_kept_between_zero_and_one_and_stops_changing_once_the_job_is_finished(self):
        job = repo.create_job(self.conn, self.pid, "analyze_story")
        repo.update_job(self.conn, job["id"], progress=7, stage="x")
        self.assertEqual(repo.get_job(self.conn, job["id"])["progress"], 1.0)
        repo.finish_job(self.conn, job["id"], status="failed", attempts=1, error="e")
        repo.update_job(self.conn, job["id"], progress=0.2, message="late")
        after = repo.get_job(self.conn, job["id"])
        self.assertEqual((after["status"], after["message"], after["progress"]), ("failed", "", 1.0))

    def test_warnings_round_trip_with_bengali_text(self):
        job = repo.create_job(self.conn, self.pid, "analyze_story")
        repo.finish_job(self.conn, job["id"], status="succeeded", attempts=1, warnings=["রাফি: চুল নেই"])
        self.assertEqual(repo.get_job(self.conn, job["id"])["warnings"], ["রাফি: চুল নেই"])

    def test_only_unfinished_jobs_are_active_and_a_restart_fails_them(self):
        queued = repo.create_job(self.conn, self.pid, "analyze_story", status="queued")
        done = repo.create_job(self.conn, self.pid, "analyze_story")
        repo.finish_job(self.conn, done["id"], status="succeeded", attempts=1)
        self.assertEqual([j["id"] for j in repo.active_jobs(self.conn, self.pid)], [queued["id"]])
        self.assertEqual(repo.active_jobs(self.conn, self.pid, "other_kind"), [])
        self.assertEqual(repo.interrupt_jobs(self.conn), 1)
        self.assertEqual(repo.get_job(self.conn, done["id"])["status"], "succeeded")


if __name__ == "__main__":
    unittest.main()
