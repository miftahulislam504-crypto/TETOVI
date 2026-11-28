import json
import tempfile
import unittest
from pathlib import Path

try:
    from fastapi.testclient import TestClient
    from app.config import Settings, get_settings
    from app.database import init_db
    from app.deps import get_llm
    from app.main import create_app
except ImportError:  # fastapi, pydantic or httpx is not installed in this environment
    TestClient = None

from fakes import FakeLLM, valid_story, valid_story_json

PROJECT = {"title": "River", "story_text": "A boy crosses a river.", "language": "en"}


@unittest.skipIf(TestClient is None, "fastapi, pydantic and httpx are required")
class StoryboardApiTests(unittest.TestCase):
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

    def project_with_storyboard(self, llm_responses=None):
        llm = FakeLLM(llm_responses or [valid_story_json()])
        self.app.dependency_overrides[get_llm] = lambda: llm
        project = self.client.post("/api/projects", json=PROJECT).json()
        response = self.client.post(f"/api/projects/{project['id']}/analyze-story")
        self.assertEqual(response.status_code, 200, response.text)
        return project["id"], response.json()

    def test_edit_scene_persists_and_returns_project(self):
        pid, _ = self.project_with_storyboard()
        scene = valid_story()["scenes"][0]
        scene.update(title="A river in flood", emotion="sad", narration="The water kept rising.")
        response = self.client.put(f"/api/projects/{pid}/scenes/scene-001", json=scene)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["storyboard"]["scenes"][0]["title"], "A river in flood")
        self.assertEqual(body["storyboard"]["scenes"][1]["id"], "scene-002")
        stored = self.client.get(f"/api/projects/{pid}/storyboard").json()
        self.assertEqual(stored["scenes"][0]["emotion"], "sad")

    def test_edit_scene_errors(self):
        pid, _ = self.project_with_storyboard()
        scene = valid_story()["scenes"][0]
        self.assertEqual(self.client.put(f"/api/projects/{pid}/scenes/scene-009", json={**scene, "id": "scene-009"}).status_code, 404)
        self.assertEqual(self.client.put(f"/api/projects/{pid}/scenes/scene-002", json=scene).status_code, 422)
        self.assertEqual(self.client.put(f"/api/projects/{pid}/scenes/scene-001", json={**scene, "emotion": "ecstatic"}).status_code, 422)
        unknown = self.client.put(f"/api/projects/{pid}/scenes/scene-001", json={**scene, "characters_present": ["ghost"]})
        self.assertEqual(unknown.status_code, 422)
        self.assertIn("ghost", unknown.json()["detail"])
        self.assertEqual(self.client.put("/api/projects/nope/scenes/scene-001", json=scene).status_code, 404)

    def test_edit_before_storyboard_exists_is_404(self):
        project = self.client.post("/api/projects", json=PROJECT).json()
        scene = valid_story()["scenes"][0]
        self.assertEqual(self.client.put(f"/api/projects/{project['id']}/scenes/scene-001", json=scene).status_code, 404)

    def test_edit_character(self):
        pid, _ = self.project_with_storyboard()
        character = {**valid_story()["characters"][0], "clothing": "green shirt", "colors": ["green"]}
        response = self.client.put(f"/api/projects/{pid}/characters/rahim", json=character)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["storyboard"]["characters"][0]["clothing"], "green shirt")
        self.assertEqual(self.client.put(f"/api/projects/{pid}/characters/nila", json=character).status_code, 422)
        self.assertEqual(self.client.put(f"/api/projects/{pid}/characters/ghost", json={**character, "id": "ghost"}).status_code, 404)

    def test_approve_then_edit_withdraws_approval(self):
        pid, _ = self.project_with_storyboard()
        approved = self.client.post(f"/api/projects/{pid}/approve-storyboard")
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.json()["status"], "approved")
        scene = {**valid_story()["scenes"][0], "title": "Edited after approval"}
        edited = self.client.put(f"/api/projects/{pid}/scenes/scene-001", json=scene)
        self.assertEqual(edited.json()["status"], "analyzed")

    def test_approve_without_storyboard_is_409(self):
        project = self.client.post("/api/projects", json=PROJECT).json()
        self.assertEqual(self.client.post(f"/api/projects/{project['id']}/approve-storyboard").status_code, 409)
        self.assertEqual(self.client.post("/api/projects/nope/approve-storyboard").status_code, 404)

    def test_regenerating_replaces_edits_and_approval(self):
        pid, _ = self.project_with_storyboard([valid_story_json(), valid_story_json()])
        self.client.post(f"/api/projects/{pid}/approve-storyboard")
        again = self.client.post(f"/api/projects/{pid}/analyze-story")
        self.assertEqual(again.status_code, 200)
        self.assertEqual(self.client.get(f"/api/projects/{pid}").json()["status"], "analyzed")

    def test_analyze_reports_unfixed_quality_problems_as_warnings(self):
        incomplete = valid_story()
        incomplete["characters"][1]["clothing"] = ""
        raw = json.dumps(incomplete)
        _, body = self.project_with_storyboard([raw, raw])  # llm_max_retries=1 gives two attempts
        self.assertEqual(len(body["warnings"]), 1)
        self.assertIn("nila", body["warnings"][0])


if __name__ == "__main__":
    unittest.main()
