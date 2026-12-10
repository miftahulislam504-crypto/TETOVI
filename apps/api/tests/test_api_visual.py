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

from app.visual_engine.raster import FrameRasterizer
from api_helpers import analyze
from fakes import FakeLLM, valid_story_json
from test_visual_svg import PNG_1PX

PROJECT = {"title": "River", "story_text": "A boy crosses a river.", "language": "en"}


@unittest.skipIf(TestClient is None, "fastapi, pydantic and httpx are required")
class VisualApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.frames_dir = Path(tmp.name) / "frames"
        db_path = Path(tmp.name) / "api.sqlite3"
        init_db(db_path)
        settings = Settings(database_path=db_path, ollama_base_url="http://unused", ollama_model="fake-model",
                            ollama_timeout_seconds=1, ollama_num_ctx=1024, llm_max_retries=1, cors_origins=(),
                            frames_dir=self.frames_dir)
        self.app = create_app()
        self.app.dependency_overrides[get_settings] = lambda: settings
        self.app.dependency_overrides[get_llm] = lambda: FakeLLM([valid_story_json()])
        self.client = TestClient(self.app)

    def project_with_storyboard(self):
        project = self.client.post("/api/projects", json=PROJECT).json()
        self.assertEqual(analyze(self.client, project['id'])["status"], "succeeded")
        return project["id"]

    def test_state_needs_a_project_with_a_storyboard(self):
        self.assertEqual(self.client.get("/api/projects/nope/visual").status_code, 404)
        project = self.client.post("/api/projects", json=PROJECT).json()
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}/visual").status_code, 409)

    def test_visuals_do_not_need_approval(self):
        pid = self.project_with_storyboard()
        state = self.client.get(f"/api/projects/{pid}/visual").json()
        self.assertEqual([s["status"] for s in state["scenes"]], ["pending", "pending"])
        self.assertEqual(len(state["catalog"]["backgrounds"]), 24)

    def test_generate_then_everything_is_ready(self):
        pid = self.project_with_storyboard()
        body = self.client.post(f"/api/projects/{pid}/visual/generate", json={}).json()
        self.assertEqual((body["attempted"], body["generated"], body["failures"]), (2, 2, []))
        self.assertEqual((body["job"]["kind"], body["job"]["status"]), ("generate_visuals", "succeeded"))
        self.assertTrue(body["state"]["ready"])
        self.assertEqual(self.client.post(f"/api/projects/{pid}/visual/generate").json()["attempted"], 0)

    def test_generate_rejects_a_bad_scene_id(self):
        pid = self.project_with_storyboard()
        self.assertEqual(self.client.post(f"/api/projects/{pid}/visual/generate", json={"scene_id": "x"}).status_code, 422)
        self.assertEqual(self.client.post(f"/api/projects/{pid}/visual/generate", json={"scene_id": "scene-009"}).status_code, 404)

    def test_frame_svg_is_served_safely(self):
        pid = self.project_with_storyboard()
        response = self.client.get(f"/api/projects/{pid}/visual/scenes/scene-001/frame.svg")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("image/svg+xml"))
        self.assertIn("default-src 'none'", response.headers["content-security-policy"])
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertTrue(response.text.startswith("<svg"))
        animated = self.client.get(f"/api/projects/{pid}/visual/scenes/scene-001/frame.svg?animated=true")
        self.assertIn("@keyframes cam", animated.text)
        self.assertEqual(self.client.get(f"/api/projects/{pid}/visual/scenes/scene-001/frame.svg?progress=2").status_code, 422)
        self.assertEqual(self.client.get(f"/api/projects/{pid}/visual/scenes/scene-009/frame.svg").status_code, 404)

    @unittest.skipUnless(FrameRasterizer().available(), "ffmpeg with SVG support is required")
    def test_png_after_generating(self):
        pid = self.project_with_storyboard()
        url = f"/api/projects/{pid}/visual/scenes/scene-001/frame.png"
        self.assertEqual(self.client.get(url).status_code, 409)
        self.client.post(f"/api/projects/{pid}/visual/generate")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b"\x89PNG"))

    def test_choices(self):
        pid = self.project_with_storyboard()
        url = f"/api/projects/{pid}/visual/scenes/scene-001"
        state = self.client.put(url, json={"background": "sea", "props": ["rock"],
                                           "characters": {"nila": {"expression": "happy"}}}).json()
        scene = state["scenes"][0]
        self.assertEqual((scene["background"]["id"], scene["background"]["source"]), ("sea", "override"))
        self.assertEqual(self.client.put(url, json={"background": "moon"}).status_code, 422)
        self.assertEqual(self.client.put(url, json={"colour": "red"}).status_code, 422)
        self.assertEqual(self.client.put(f"/api/projects/{pid}/visual/scenes/scene-009", json={}).status_code, 404)
        reset = self.client.put(url, json={}).json()
        self.assertEqual(reset["scenes"][0]["background"]["source"], "auto")

    def test_composition_for_the_renderer(self):
        pid = self.project_with_storyboard()
        data = self.client.get(f"/api/projects/{pid}/visual/scenes/scene-001/composition").json()
        self.assertEqual(data["composition"]["canvas"]["width"], 1920)
        self.assertIn("keyframes", data["motion"]["camera"])

    def test_uploaded_image_round_trip(self):
        pid = self.project_with_storyboard()
        upload = self.client.put(f"/api/projects/{pid}/visual/assets?kind=background&filename=river.png",
                                 content=PNG_1PX, headers={"Content-Type": "image/png"})
        self.assertEqual(upload.status_code, 200)
        asset = upload.json()
        shown = self.client.get(f"/api/projects/{pid}/visual/assets/{asset['id']}")
        self.assertEqual((shown.status_code, shown.headers["content-type"], shown.content), (200, "image/png", PNG_1PX))

        state = self.client.put(f"/api/projects/{pid}/visual/scenes/scene-001", json={"background": f"custom:{asset['id']}"}).json()
        self.assertEqual(state["scenes"][0]["background"]["id"], "custom")
        self.assertEqual(self.client.delete(f"/api/projects/{pid}/visual/assets/{asset['id']}").status_code, 204)
        self.assertEqual(self.client.get(f"/api/projects/{pid}/visual/assets/{asset['id']}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/projects/{pid}/visual").json()["scenes"][0]["background"]["source"], "auto")

    def test_bad_uploads(self):
        pid = self.project_with_storyboard()
        url = f"/api/projects/{pid}/visual/assets"
        self.assertEqual(self.client.put(f"{url}?kind=background", content=b"<svg/>").status_code, 422)
        self.assertEqual(self.client.put(f"{url}?kind=banner", content=PNG_1PX).status_code, 422)
        self.assertEqual(self.client.put(url, content=PNG_1PX).status_code, 422)  # kind is required
        self.assertEqual(self.client.put("/api/projects/nope/visual/assets?kind=background", content=PNG_1PX).status_code, 404)

    def test_deleting_the_project_removes_its_frames(self):
        pid = self.project_with_storyboard()
        self.client.post(f"/api/projects/{pid}/visual/generate")
        self.assertTrue((self.frames_dir / pid).exists())
        self.assertEqual(self.client.delete(f"/api/projects/{pid}").status_code, 204)
        self.assertFalse((self.frames_dir / pid).exists())

    def test_editing_the_storyboard_outdates_the_frame(self):
        pid = self.project_with_storyboard()
        self.client.post(f"/api/projects/{pid}/visual/generate")
        scene = self.client.get(f"/api/projects/{pid}").json()["storyboard"]["scenes"][0]
        scene["time_of_day"] = "night"
        self.assertEqual(self.client.put(f"/api/projects/{pid}/scenes/scene-001", json=scene).status_code, 200)
        statuses = [s["status"] for s in self.client.get(f"/api/projects/{pid}/visual").json()["scenes"]]
        self.assertEqual(statuses, ["stale", "ready"])


if __name__ == "__main__":
    unittest.main()
