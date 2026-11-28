import tempfile
import unittest
from pathlib import Path

try:
    from fastapi.testclient import TestClient
    from app.config import Settings, get_settings
    from app.database import init_db
    from app.deps import get_llm
    from app.llm.base import LLMResponseError, LLMUnavailableError
    from app.main import create_app
except ImportError:  # fastapi, pydantic or httpx is not installed in this environment
    TestClient = None

from fakes import BENGALI_STORY_TEXT, FakeLLM, valid_story_json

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

    def use_llm(self, llm):
        self.app.dependency_overrides[get_llm] = lambda: llm
        return llm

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

    def test_analyze_story_stores_validated_storyboard(self):
        self.use_llm(FakeLLM([valid_story_json()]))
        project = self.create()
        response = self.client.post(f"/api/projects/{project['id']}/analyze-story")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["job"]["status"], "succeeded")
        self.assertEqual(body["storyboard"]["scenes"][0]["id"], "scene-001")
        self.assertEqual(body["warnings"], [])

        stored = self.client.get(f"/api/projects/{project['id']}/storyboard")
        self.assertEqual(stored.status_code, 200)
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}").json()["status"], "analyzed")

    def test_analyze_bengali_story(self):
        self.use_llm(FakeLLM([valid_story_json(language="bn")]))
        project = self.create(story_text=BENGALI_STORY_TEXT, language="bn")
        response = self.client.post(f"/api/projects/{project['id']}/analyze-story")
        self.assertEqual(response.json()["storyboard"]["language"], "bn")

    def test_storyboard_missing_before_analysis(self):
        project = self.create()
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}/storyboard").status_code, 404)

    def test_llm_unreachable_returns_503_and_keeps_project_draft(self):
        self.use_llm(FakeLLM([LLMUnavailableError("down")]))
        project = self.create()
        response = self.client.post(f"/api/projects/{project['id']}/analyze-story")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}").json()["status"], "draft")

    def test_llm_error_returns_502(self):
        self.use_llm(FakeLLM([LLMResponseError("model not found")]))
        project = self.create()
        response = self.client.post(f"/api/projects/{project['id']}/analyze-story")
        self.assertEqual(response.status_code, 502)
        self.assertIn("model not found", response.json()["detail"])

    def test_invalid_model_output_returns_502_after_retries(self):
        llm = self.use_llm(FakeLLM(["bad", "bad"]))
        project = self.create()
        response = self.client.post(f"/api/projects/{project['id']}/analyze-story")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(len(llm.calls), 2)  # llm_max_retries=1 gives two attempts
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}").json()["status"], "draft")

    def test_health_reports_ollama_status(self):
        self.use_llm(FakeLLM([]))
        body = self.client.get("/api/health").json()
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["ollama"]["model_available"])


if __name__ == "__main__":
    unittest.main()
