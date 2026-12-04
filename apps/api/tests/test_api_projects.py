import tempfile
import threading
import time
import unittest
from pathlib import Path

try:
    from fastapi.testclient import TestClient
    from app.config import Settings, get_settings
    from app.database import init_db
    from app.deps import get_llm
    from app.llm.base import LLMResponseError, LLMTimeoutError, LLMUnavailableError
    from app.database import connect
    from app.repositories import projects as repo
    from app.main import create_app
except ImportError:  # fastapi, pydantic or httpx is not installed in this environment
    TestClient = None

from api_helpers import analyze, wait_for_job
from fakes import BENGALI_STORY_TEXT, FakeLLM, valid_story_json

class GatedLLM(FakeLLM):
    """Answers only when `release` is set, so a test can look at a job that is still running."""

    def __init__(self, release, *responses):
        super().__init__(responses)
        self.release = release

    def chat_json(self, messages, json_schema=None):
        self.release.wait(timeout=20)
        return super().chat_json(messages, json_schema)


PROJECT = {"title": "River", "story_text": "A boy crosses a river.", "language": "en"}


@unittest.skipIf(TestClient is None, "fastapi, pydantic and httpx are required")
class ProjectApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / "api.sqlite3"
        init_db(db_path)
        settings = Settings(database_path=db_path, ollama_base_url="http://unused",
                            ollama_model="fake-model", ollama_timeout_seconds=1,
                            ollama_num_ctx=1024, llm_max_retries=1, cors_origins=())
        self.app = create_app()
        self.app.dependency_overrides[get_settings] = lambda: settings
        self.client = TestClient(self.app)
        self.conn = connect(db_path)
        self.addCleanup(self.conn.close)

    def use_llm(self, llm):
        self.app.dependency_overrides[get_llm] = lambda: llm
        return llm

    def wait(self, job_id):
        return wait_for_job(self.client, job_id)

    def create(self, **overrides):
        response = self.client.post("/api/projects", json={**PROJECT, **overrides})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_create_returns_defaults(self):
        project = self.create()
        self.assertEqual(project["status"], "draft")
        self.assertEqual(project["aspect_ratio"], "16:9")
        self.assertIsNone(project["storyboard"])

    def test_create_validation(self):
        for bad in ({"title": ""}, {"story_text": "   "}, {"language": "fr"},
                    {"aspect_ratio": "4:3"}, {"target_duration_seconds": 1}):
            response = self.client.post("/api/projects", json={**PROJECT, **bad})
            self.assertEqual(response.status_code, 422, bad)

    def test_list_get_update_delete(self):
        project = self.create()
        self.assertEqual(len(self.client.get("/api/projects").json()), 1)
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}").json()["title"], "River")

        updated = self.client.put(f"/api/projects/{project['id']}",
                                  json={**PROJECT, "title": "Renamed", "aspect_ratio": "9:16"})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["title"], "Renamed")

        self.assertEqual(self.client.delete(f"/api/projects/{project['id']}").status_code, 204)
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}").status_code, 404)

    def test_missing_project_returns_404(self):
        self.assertEqual(self.client.get("/api/projects/nope").status_code, 404)
        self.assertEqual(self.client.put("/api/projects/nope", json=PROJECT).status_code, 404)
        self.assertEqual(self.client.delete("/api/projects/nope").status_code, 404)
        self.assertEqual(self.client.get("/api/projects/nope/storyboard").status_code, 404)
        self.assertEqual(self.client.post("/api/projects/nope/analyze-story").status_code, 404)

    def test_analyze_story_starts_a_job_and_stores_the_validated_storyboard(self):
        self.use_llm(FakeLLM([valid_story_json()]))
        project = self.create()
        response = self.client.post(f"/api/projects/{project['id']}/analyze-story")
        self.assertEqual(response.status_code, 202, response.text)  # at once, never a long request
        body = response.json()
        self.assertEqual(body["job_id"], body["job"]["id"])
        self.assertIn(body["job"]["status"], ("queued", "running", "succeeded"))

        job = self.wait(body["job_id"])
        self.assertEqual((job["status"], job["progress"], job["warnings"]), ("succeeded", 1.0, []))
        self.assertEqual(job["kind"], "analyze_story")

        stored = self.client.get(f"/api/projects/{project['id']}/storyboard")
        self.assertEqual(stored.status_code, 200)
        self.assertEqual(stored.json()["scenes"][0]["id"], "scene-001")
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}").json()["status"], "analyzed")

    def test_analyze_bengali_story(self):
        self.use_llm(FakeLLM([valid_story_json(language="bn")]))
        project = self.create(story_text=BENGALI_STORY_TEXT, language="bn")
        self.assertEqual(analyze(self.client, project["id"])["status"], "succeeded")
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}/storyboard").json()["language"], "bn")

    def test_storyboard_missing_before_analysis(self):
        project = self.create()
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}/storyboard").status_code, 404)

    def test_llm_unreachable_fails_the_job_with_a_cause_and_a_next_step_and_keeps_the_project_draft(self):
        self.use_llm(FakeLLM([LLMUnavailableError("Cannot reach Ollama at http://localhost:11434: refused")]))
        project = self.create()
        job = analyze(self.client, project["id"])
        self.assertEqual(job["status"], "failed")
        self.assertIn("Cannot reach Ollama", job["error"])
        self.assertIn("ollama serve", job["error"])
        self.assertIn("System check", job["error"])
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}").json()["status"], "draft")

    def test_a_slow_model_says_so_and_does_not_look_like_an_outage(self):
        self.use_llm(FakeLLM([LLMTimeoutError("Ollama did not answer within 300 s. It may still be loading the model.")]))
        job = analyze(self.client, self.create()["id"])
        self.assertEqual(job["status"], "failed")
        self.assertIn("loading", job["error"])
        self.assertIn("try again", job["error"].lower())

    def test_llm_error_fails_the_job_and_a_missing_model_says_how_to_install_it(self):
        self.use_llm(FakeLLM([LLMResponseError("Ollama returned HTTP 404: model 'fake-model' not found")]))
        job = analyze(self.client, self.create()["id"])
        self.assertEqual(job["status"], "failed")
        self.assertIn("model 'fake-model' not found", job["error"])
        self.assertIn("ollama pull fake-model", job["error"])

    def test_invalid_model_output_fails_the_job_after_retries(self):
        llm = self.use_llm(FakeLLM(["bad", "bad"]))
        project = self.create()
        job = analyze(self.client, project["id"])
        self.assertEqual(job["status"], "failed")
        self.assertEqual((len(llm.calls), job["attempts"]), (2, 2))  # llm_max_retries=1 gives two attempts
        self.assertIn("2 attempts", job["error"])
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}").json()["status"], "draft")

    def test_a_second_tap_joins_the_running_analysis_instead_of_starting_another(self):
        release = threading.Event()
        self.use_llm(GatedLLM(release, valid_story_json()))
        project = self.create()
        first = self.client.post(f"/api/projects/{project['id']}/analyze-story").json()
        second = self.client.post(f"/api/projects/{project['id']}/analyze-story").json()
        self.assertEqual(first["job_id"], second["job_id"])
        active = self.client.get(f"/api/projects/{project['id']}/generation-jobs").json()
        self.assertEqual([j["id"] for j in active], [first["job_id"]])
        release.set()
        self.assertEqual(self.wait(first["job_id"])["status"], "succeeded")
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}/generation-jobs").json(), [])

    def test_the_page_can_read_progress_while_the_model_works(self):
        release = threading.Event()
        self.use_llm(GatedLLM(release, valid_story_json()))
        project = self.create()
        job_id = self.client.post(f"/api/projects/{project['id']}/analyze-story").json()["job_id"]
        deadline = time.time() + 10
        while time.time() < deadline:
            job = self.client.get(f"/api/generation-jobs/{job_id}").json()
            if job["stage"] == "asking_model":
                break
            time.sleep(0.01)
        self.assertEqual((job["status"], job["stage"]), ("running", "asking_model"))
        self.assertIn("Asking the model (attempt 1 of 2)", job["message"])
        self.assertTrue(0 < job["progress"] < 1)
        release.set()
        self.wait(job_id)

    def test_stopping_a_running_analysis_leaves_the_project_unchanged(self):
        release = threading.Event()
        self.use_llm(GatedLLM(release, valid_story_json()))
        project = self.create()
        job_id = self.client.post(f"/api/projects/{project['id']}/analyze-story").json()["job_id"]
        stopped = self.client.post(f"/api/generation-jobs/{job_id}/cancel")
        self.assertEqual(stopped.status_code, 200)
        self.assertTrue(stopped.json()["cancel_requested"])
        release.set()
        job = self.wait(job_id)
        self.assertEqual(job["status"], "cancelled")
        self.assertIn("not changed", job["message"])
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}").json()["status"], "draft")
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}/storyboard").status_code, 404)

    def test_stopping_an_analysis_that_is_still_waiting_cancels_it_at_once(self):
        release = threading.Event()
        self.use_llm(GatedLLM(release, valid_story_json()))
        busy = self.create(title="Busy")
        waiting = self.create(title="Waiting")
        first = self.client.post(f"/api/projects/{busy['id']}/analyze-story").json()["job_id"]
        second = self.client.post(f"/api/projects/{waiting['id']}/analyze-story").json()["job_id"]  # one worker: it waits
        self.assertEqual(self.client.post(f"/api/generation-jobs/{second}/cancel").json()["status"], "cancelled")
        release.set()
        self.assertEqual(self.wait(first)["status"], "succeeded")
        self.assertEqual(self.client.get(f"/api/generation-jobs/{second}").json()["status"], "cancelled")
        self.assertEqual(self.client.get(f"/api/projects/{waiting['id']}").json()["status"], "draft")

    def test_editing_the_story_while_it_is_analyzed_does_not_attach_a_stale_storyboard(self):
        release = threading.Event()
        self.use_llm(GatedLLM(release, valid_story_json()))
        project = self.create()
        job_id = self.client.post(f"/api/projects/{project['id']}/analyze-story").json()["job_id"]
        self.client.put(f"/api/projects/{project['id']}", json={**PROJECT, "story_text": "A different story."})
        release.set()
        job = self.wait(job_id)
        self.assertEqual(job["status"], "failed")
        self.assertIn("edited while", job["error"])
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}").json()["status"], "draft")

    def test_the_model_sees_the_story_without_formatting_marks_and_the_heading_becomes_the_title(self):
        llm = self.use_llm(FakeLLM([valid_story_json()]))
        project = self.create(story_text="### My Life, My Rules\n\n* **One** thing.\n* Two things.")
        self.assertEqual(analyze(self.client, project["id"])["status"], "succeeded")
        prompt = " ".join(m["content"] for m in llm.calls[0]["messages"])
        self.assertIn("One thing.\nTwo things.", prompt)
        self.assertNotIn("###", prompt)
        self.assertNotIn("**", prompt)
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}/storyboard").json()["title"], "My Life, My Rules")

    def test_an_empty_story_after_cleaning_fails_with_a_clear_message(self):
        self.use_llm(FakeLLM([]))
        job = analyze(self.client, self.create(story_text="###\n---")["id"])
        self.assertEqual(job["status"], "failed")
        self.assertIn("no text", job["error"])

    def test_story_stats_count_paragraphs_and_estimate_a_length(self):
        project = self.create(story_text="### T\n\nএক দুই তিন।\n\nচার পাঁচ।", language="bn")
        stats = self.client.get(f"/api/projects/{project['id']}/story-stats").json()
        self.assertEqual((stats["paragraphs"], stats["title"]), (2, "T"))
        self.assertGreater(stats["estimated_seconds"], 0)
        self.assertEqual(self.client.get("/api/projects/nope/story-stats").status_code, 404)

    def test_unknown_job_is_404(self):
        self.assertEqual(self.client.get("/api/generation-jobs/nope").status_code, 404)
        self.assertEqual(self.client.post("/api/generation-jobs/nope/cancel").status_code, 404)
        self.assertEqual(self.client.get("/api/projects/nope/generation-jobs").status_code, 404)

    def test_an_analysis_that_was_running_when_the_api_restarted_is_marked_failed(self):
        project = self.create()
        job = repo.create_job(self.conn, project["id"], "analyze_story", status="running")
        self.assertEqual(repo.interrupt_jobs(self.conn), 1)
        again = repo.get_job(self.conn, job["id"])
        self.assertEqual(again["status"], "failed")
        self.assertIn("restarted", again["error"])

    def test_health_reports_ollama_status(self):
        self.use_llm(FakeLLM([]))
        body = self.client.get("/api/health").json()
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["ollama"]["model_available"])


if __name__ == "__main__":
    unittest.main()
