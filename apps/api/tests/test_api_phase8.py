"""Phase 8 over HTTP: emotion model and credits, project templates, render batches.

Like the other API tests, these need fastapi, pydantic and httpx, and are skipped without them.
"""
import tempfile
import time
import unittest
from pathlib import Path

try:
    from fastapi.testclient import TestClient
    from app.config import Settings, get_settings
    from app.database import init_db
    from app.deps import get_llm, get_voice_registry
    from app.main import create_app
    from app.tts.elevenlabs import ElevenLabsSettings
    from app.tts.registry import BUILTIN_VOICES, VoiceRegistry
except ImportError:  # fastapi, pydantic or httpx is not installed in this environment
    TestClient = None

from app.visual_engine.raster import FrameRasterizer
from app.voice_engine.audio import AudioProcessor
from api_helpers import analyze
from fakes import FakeLLM, valid_story_json

PROJECT = {"title": "River", "story_text": "A boy crosses a river.", "language": "en", "voice_id": "placeholder-en"}
READY = AudioProcessor().available() and FrameRasterizer().available()


@unittest.skipIf(TestClient is None, "fastapi, pydantic and httpx are required")
@unittest.skipUnless(READY, "ffmpeg with SVG support is required")
class Phase8ApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        db_path = root / "api.sqlite3"
        init_db(db_path)
        settings = Settings(database_path=db_path, ollama_base_url="http://unused", ollama_model="fake-model",
                            ollama_timeout_seconds=1, ollama_num_ctx=1024, llm_max_retries=1, cors_origins=(),
                            audio_dir=root / "audio", frames_dir=root / "frames", render_dir=root / "render",
                            exports_dir=root / "exports", music_dir=root / "music", fonts_dir=root / "fonts")
        eleven = ElevenLabsSettings(api_key="k", monthly_credits=500, database_path=db_path)
        registry = VoiceRegistry(list(BUILTIN_VOICES), elevenlabs=eleven)
        self.app = create_app()
        self.app.dependency_overrides[get_settings] = lambda: settings
        self.app.dependency_overrides[get_voice_registry] = lambda: registry
        self.app.dependency_overrides[get_llm] = lambda: FakeLLM([valid_story_json()] * 6)
        self.client = TestClient(self.app)
        self.batches = []
        self.addCleanup(self.wait_for_batches)

    def wait_for_batches(self):
        for batch_id in self.batches:
            self.wait_batch(batch_id)

    def wait_batch(self, batch_id, timeout=240):
        deadline = time.time() + timeout
        while time.time() < deadline:
            batch = self.client.get(f"/api/render-batches/{batch_id}").json()
            if batch["status"] not in ("queued", "running"):
                return batch
            time.sleep(0.3)
        self.fail("the batch did not finish in time")

    def project(self, voice=True, title="River"):
        pid = self.client.post("/api/projects", json={**PROJECT, "title": title}).json()["id"]
        self.assertEqual(analyze(self.client, pid)["status"], "succeeded")
        self.assertEqual(self.client.post(f"/api/projects/{pid}/approve-storyboard").status_code, 200)
        if voice:
            self.assertEqual(self.client.post(f"/api/projects/{pid}/voice/generate", json={}).status_code, 200)
        return pid

    # ---- emotion model and credits ----------------------------------------------------------

    def test_the_emotion_model_defaults_to_basic_and_can_be_changed(self):
        pid = self.project(voice=False)
        self.assertEqual(self.client.get(f"/api/projects/{pid}/voice").json()["emotion_model"], "basic")
        response = self.client.put(f"/api/projects/{pid}/voice/emotion-model", json={"emotion_model": "contextual"})
        self.assertEqual((response.status_code, response.json()["emotion_model"]), (200, "contextual"))

    def test_an_unknown_emotion_model_is_422_and_an_unknown_project_404(self):
        pid = self.project(voice=False)
        self.assertEqual(self.client.put(f"/api/projects/{pid}/voice/emotion-model", json={"emotion_model": "x"}).status_code, 422)
        self.assertEqual(self.client.put("/api/projects/nope/voice/emotion-model", json={"emotion_model": "basic"}).status_code, 404)
        self.assertEqual(self.client.put(f"/api/projects/{pid}/voice/emotion-model", json={}).status_code, 422)

    def test_credits(self):
        credits = self.client.get("/api/voice/credits").json()
        self.assertEqual((credits["provider"], credits["configured"], credits["tracked"], credits["limit"], credits["used"]),
                         ("elevenlabs", True, True, 500, 0))
        response = self.client.put("/api/voice/credits", json={"used": 120})
        self.assertEqual((response.status_code, response.json()["remaining"]), (200, 380))
        self.assertEqual(self.client.put("/api/voice/credits", json={"used": -1}).status_code, 422)

    def test_the_project_credit_estimate_is_empty_without_a_metered_voice(self):
        pid = self.project(voice=False)
        estimate = self.client.get(f"/api/projects/{pid}/voice/credits").json()
        self.assertEqual((estimate["pending_segments"], estimate["pending_credits"], estimate["enough"]), (0, 0, True))
        self.assertEqual(self.client.get("/api/projects/nope/voice/credits").status_code, 404)

    def test_the_voice_list_says_which_voices_act_emotion(self):
        voices = self.client.get("/api/voices").json()["voices"]
        self.assertTrue(all(v["native_emotion"] is False for v in voices))

    # ---- templates --------------------------------------------------------------------------

    def test_the_built_in_templates_are_listed(self):
        templates = self.client.get("/api/templates").json()
        self.assertEqual(len(templates), 5)
        self.assertTrue(all(t["builtin"] for t in templates))

    def test_save_a_project_as_a_template_and_use_it(self):
        pid = self.project(voice=False)
        self.client.put(f"/api/projects/{pid}/render/settings", json={"subtitles": "soft", "music": "off"})
        saved = self.client.post("/api/templates", json={"project_id": pid, "name": "Quiet look", "description": "d"})
        self.assertEqual(saved.status_code, 201)
        body = saved.json()
        self.assertEqual((body["render_settings"]["subtitles"], body["render_settings"]["music"], body["builtin"]),
                         ("soft", "off", False))
        used = self.client.post(f"/api/templates/{body['id']}/projects", json={"title": "Next", "story_text": "Another story."})
        self.assertEqual(used.status_code, 201)
        project = used.json()["project"]
        self.assertEqual((project["title"], project["language"], project["status"]), ("Next", "en", "draft"))
        settings = self.client.get(f"/api/projects/{project['id']}/render").json()["settings"]
        self.assertEqual((settings["subtitles"], settings["music"]), ("soft", "off"))

    def test_template_errors(self):
        pid = self.project(voice=False)
        self.assertEqual(self.client.post("/api/templates", json={"project_id": "nope", "name": "X"}).status_code, 404)
        self.assertEqual(self.client.post("/api/templates", json={"project_id": pid, "name": ""}).status_code, 422)
        self.assertEqual(self.client.post("/api/templates", json={"project_id": pid, "name": "Square post"}).status_code, 409)
        self.assertEqual(self.client.put("/api/templates/builtin-square-post", json={"name": "Mine"}).status_code, 409)
        self.assertEqual(self.client.delete("/api/templates/builtin-square-post").status_code, 409)
        self.assertEqual(self.client.delete("/api/templates/nope").status_code, 404)
        self.assertEqual(self.client.post("/api/templates/nope/projects", json={"title": "T", "story_text": "S", "language": "en"}).status_code, 404)
        # a template that leaves the language open needs one
        self.assertEqual(self.client.post("/api/templates/builtin-square-post/projects",
                                          json={"title": "T", "story_text": "S"}).status_code, 422)
        self.assertEqual(self.client.post("/api/templates/builtin-square-post/projects",
                                          json={"title": "T", "story_text": "S", "language": "fr"}).status_code, 422)

    def test_rename_and_delete_a_saved_template(self):
        pid = self.project(voice=False)
        template_id = self.client.post("/api/templates", json={"project_id": pid, "name": "Old"}).json()["id"]
        renamed = self.client.put(f"/api/templates/{template_id}", json={"name": "New"})
        self.assertEqual((renamed.status_code, renamed.json()["name"]), (200, "New"))
        self.assertEqual(self.client.delete(f"/api/templates/{template_id}").status_code, 204)
        self.assertEqual(len(self.client.get("/api/templates").json()), 5)

    def test_a_built_in_template_makes_a_project_of_its_shape(self):
        response = self.client.post("/api/templates/builtin-vertical-short/projects",
                                    json={"title": "Short", "story_text": "A tale.", "language": "bn"})
        project = response.json()["project"]
        self.assertEqual((response.status_code, project["aspect_ratio"], project["target_duration_seconds"], project["language"]),
                         (201, "9:16", 60, "bn"))

    # ---- batches ----------------------------------------------------------------------------

    def start_batch(self, ids, **body):
        response = self.client.post("/api/render-batches", json={"project_ids": ids, "quality": "preview", **body})
        if response.status_code == 202:
            self.batches.append(response.json()["id"])
        return response

    def test_batch_errors(self):
        pid = self.project()
        self.assertEqual(self.start_batch([]).status_code, 422)
        self.assertEqual(self.start_batch(["nope"]).status_code, 422)
        self.assertEqual(self.start_batch([pid, pid]).status_code, 422)
        self.assertEqual(self.start_batch([pid], quality="ultra").status_code, 422)
        self.assertEqual(self.start_batch([pid], executor="github").status_code, 409)
        self.assertEqual(self.client.get("/api/render-batches/nope").status_code, 404)
        self.assertEqual(self.client.post("/api/render-batches/nope/cancel").status_code, 404)
        self.assertEqual(self.client.post("/api/render-batches/nope/retry").status_code, 404)

    def test_nothing_ready_is_409_with_the_reason(self):
        pid = self.project(voice=False)
        response = self.start_batch([pid])
        self.assertEqual(response.status_code, 409)
        self.assertIn("voice", response.json()["detail"].lower())

    def test_two_projects_render_one_after_the_other(self):
        first, second = self.project(title="One"), self.project(title="Two")
        response = self.start_batch([first, second], name="Pair")
        self.assertEqual(response.status_code, 202)
        batch = self.wait_batch(response.json()["id"])
        self.assertEqual((batch["status"], batch["name"], batch["progress"]), ("succeeded", "Pair", 1.0), batch)
        self.assertEqual([i["project_title"] for i in batch["items"]], ["One", "Two"])
        for item in batch["items"]:
            self.assertEqual(item["job"]["status"], "succeeded")
            self.assertIn("video.mp4", [f["name"] for f in item["job"]["files"]])
        listed = self.client.get("/api/render-batches").json()
        self.assertEqual(listed[0]["id"], batch["id"])
        self.assertNotIn("items", listed[0])

    def test_a_project_that_is_not_ready_is_skipped_and_the_rest_render(self):
        ready, not_ready = self.project(title="Ready"), self.project(voice=False, title="Silent")
        batch = self.wait_batch(self.start_batch([ready, not_ready]).json()["id"])
        self.assertEqual([i["status"] for i in batch["items"]], ["succeeded", "skipped"])
        self.assertEqual(batch["status"], "partial")
        self.assertIn("voice", batch["items"][1]["error"].lower())

    def test_stopping_a_batch(self):
        ids = [self.project(title=f"P{n}") for n in range(3)]
        batch_id = self.start_batch(ids).json()["id"]
        stopped = self.client.post(f"/api/render-batches/{batch_id}/cancel")
        self.assertEqual(stopped.status_code, 200)
        self.assertTrue(stopped.json()["cancel_requested"])
        final = self.wait_batch(batch_id)
        self.assertNotIn("queued", [i["status"] for i in final["items"]])
        self.assertIn(final["status"], ("cancelled", "partial", "succeeded"))

    def test_retry_makes_a_new_batch_of_what_did_not_succeed(self):
        ready, not_ready = self.project(title="Ready"), self.project(voice=False, title="Silent")
        batch = self.wait_batch(self.start_batch([ready, not_ready]).json()["id"])
        self.assertEqual(self.client.post(f"/api/render-batches/{batch['id']}/retry").status_code, 409)  # still not ready
        self.assertEqual(self.client.post(f"/api/projects/{not_ready}/voice/generate", json={}).status_code, 200)
        again = self.client.post(f"/api/render-batches/{batch['id']}/retry")
        self.assertEqual(again.status_code, 202)
        self.batches.append(again.json()["id"])
        self.assertEqual([i["project_id"] for i in again.json()["items"]], [not_ready])
        self.assertEqual(self.wait_batch(again.json()["id"])["status"], "succeeded")


if __name__ == "__main__":
    unittest.main()
