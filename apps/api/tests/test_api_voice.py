import tempfile
import unittest
from pathlib import Path

try:
    from fastapi.testclient import TestClient
    from app.config import Settings, get_settings
    from app.database import init_db
    from app.deps import get_llm, get_voice_registry
    from app.main import create_app
    from app.tts.registry import BUILTIN_VOICES, VoiceRegistry
except ImportError:  # fastapi, pydantic or httpx is not installed in this environment
    TestClient = None

from app.voice_engine.audio import AudioProcessor
from fakes import FakeLLM, valid_story_json

PROJECT = {"title": "River", "story_text": "A boy crosses a river.", "language": "en", "voice_id": "placeholder-en"}


@unittest.skipIf(TestClient is None, "fastapi, pydantic and httpx are required")
@unittest.skipUnless(AudioProcessor().available(), "ffmpeg is required")
class VoiceApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.audio_dir = Path(tmp.name) / "audio"
        db_path = Path(tmp.name) / "api.sqlite3"
        init_db(db_path)
        settings = Settings(database_path=db_path, ollama_base_url="http://unused",
                            ollama_model="fake-model", ollama_timeout_seconds=1,
                            ollama_num_ctx=1024, llm_max_retries=1, cors_origins=(),
                            audio_dir=self.audio_dir)
        registry = VoiceRegistry(list(BUILTIN_VOICES))
        self.app = create_app()
        self.app.dependency_overrides[get_settings] = lambda: settings
        self.app.dependency_overrides[get_voice_registry] = lambda: registry
        self.app.dependency_overrides[get_llm] = lambda: FakeLLM([valid_story_json()])
        self.client = TestClient(self.app)

    def approved_project(self, **overrides):
        project = self.client.post("/api/projects", json={**PROJECT, **overrides}).json()
        self.assertEqual(self.client.post(f"/api/projects/{project['id']}/analyze-story").status_code, 200)
        self.assertEqual(self.client.post(f"/api/projects/{project['id']}/approve-storyboard").status_code, 200)
        return project["id"]

    def test_voice_list(self):
        body = self.client.get("/api/voices").json()
        self.assertTrue(body["ffmpeg_available"])
        ids = {v["id"]: v for v in body["voices"]}
        self.assertEqual(set(ids), {"placeholder-bn", "placeholder-en"})
        self.assertTrue(ids["placeholder-en"]["available"])
        self.assertFalse(ids["placeholder-en"]["verified"])

    def test_state_needs_a_project_with_a_storyboard(self):
        self.assertEqual(self.client.get("/api/projects/nope/voice").status_code, 404)
        project = self.client.post("/api/projects", json=PROJECT).json()
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}/voice").status_code, 409)

    def test_generate_requires_approval_and_a_matching_voice(self):
        project = self.client.post("/api/projects", json=PROJECT).json()
        self.client.post(f"/api/projects/{project['id']}/analyze-story")
        response = self.client.post(f"/api/projects/{project['id']}/voice/generate", json={})
        self.assertEqual((response.status_code, "Approve" in response.json()["detail"]), (409, True))
        pid = self.approved_project(voice_id="placeholder-bn")
        self.assertEqual(self.client.post(f"/api/projects/{pid}/voice/generate", json={}).status_code, 422)
        pid = self.approved_project(voice_id=None)
        self.assertEqual(self.client.post(f"/api/projects/{pid}/voice/generate", json={}).status_code, 409)

    def test_generate_preview_and_regenerate(self):
        pid = self.approved_project()
        response = self.client.post(f"/api/projects/{pid}/voice/generate", json={"scene_id": "scene-001"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual((body["attempted"], body["generated"], body["failures"]), (2, 2, []))
        self.assertEqual(body["job"]["status"], "succeeded")
        self.assertEqual([s["status"] for s in body["state"]["scenes"]], ["ready", "pending"])

        # no body at all means "everything"
        self.assertEqual(self.client.post(f"/api/projects/{pid}/voice/generate").json()["generated"], 1)
        state = self.client.get(f"/api/projects/{pid}/voice").json()
        self.assertTrue(state["ready"])
        self.assertGreater(state["total_duration_seconds"], 0)

        audio = self.client.get(f"/api/projects/{pid}/voice/segments/scene-001-s01/audio")
        self.assertEqual((audio.status_code, audio.headers["content-type"]), (200, "audio/wav"))
        self.assertEqual(audio.content[:4], b"RIFF")
        ranged = self.client.get(f"/api/projects/{pid}/voice/segments/scene-001-s01/audio", headers={"Range": "bytes=0-99"})
        self.assertEqual((ranged.status_code, len(ranged.content)), (206, 100))
        self.assertTrue(ranged.headers["content-range"].startswith("bytes 0-99/"))
        beyond = self.client.get(f"/api/projects/{pid}/voice/segments/scene-001-s01/audio",
                                 headers={"Range": f"bytes={len(audio.content)}-"})
        self.assertEqual(beyond.status_code, 416)
        self.assertEqual(self.client.get(f"/api/projects/{pid}/voice/scenes/scene-002/audio").content[:4], b"RIFF")
        self.assertEqual(self.client.get(f"/api/projects/{pid}/voice/scenes/scene-009/audio").status_code, 404)
        self.assertEqual(self.client.get(f"/api/projects/{pid}/voice/segments/scene-009-s01/audio").status_code, 404)

        again = self.client.post(f"/api/projects/{pid}/voice/segments/scene-001-s02/regenerate")
        self.assertEqual((again.status_code, again.json()["generated"]), (200, 1))
        self.assertEqual(self.client.post(f"/api/projects/{pid}/voice/segments/scene-009-s01/regenerate").status_code, 404)

    def test_scene_audio_before_generation_is_a_conflict(self):
        pid = self.approved_project()
        self.assertEqual(self.client.get(f"/api/projects/{pid}/voice/scenes/scene-001/audio").status_code, 409)
        self.assertEqual(self.client.get(f"/api/projects/{pid}/voice/segments/scene-001-s01/audio").status_code, 404)

    def test_overrides(self):
        pid = self.approved_project()
        self.client.post(f"/api/projects/{pid}/voice/generate")
        response = self.client.put(f"/api/projects/{pid}/voice/segments/scene-001-s01", json={"speed": 0.8, "pause_after": 1.0})
        self.assertEqual(response.status_code, 200, response.text)
        segments = {s["id"]: s for scene in response.json()["scenes"] for s in scene["segments"]}
        self.assertEqual(segments["scene-001-s01"]["status"], "stale")
        self.assertEqual(segments["scene-001-s01"]["overrides"], {"speed": 0.8, "pause_after": 1.0})
        self.assertEqual(self.client.put(f"/api/projects/{pid}/voice/segments/scene-001-s01", json={"speed": 3}).status_code, 422)
        self.assertEqual(self.client.put(f"/api/projects/{pid}/voice/segments/scene-001-s01", json={"volume": 3}).status_code, 422)
        self.assertEqual(self.client.put(f"/api/projects/{pid}/voice/segments/scene-009-s01", json={}).status_code, 404)
        reset = self.client.put(f"/api/projects/{pid}/voice/segments/scene-001-s01", json={})
        self.assertEqual(reset.status_code, 200)

    def test_subtitles(self):
        pid = self.approved_project()
        self.assertEqual(self.client.get(f"/api/projects/{pid}/subtitles.srt").status_code, 409)
        self.client.post(f"/api/projects/{pid}/voice/generate")
        response = self.client.get(f"/api/projects/{pid}/subtitles.srt")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.text.startswith("1\n00:00:0"))
        self.assertIn("captions.srt", response.headers["content-disposition"])

    def test_state_lists_the_cast(self):
        pid = self.approved_project()
        cast = {m["character_id"]: m for m in self.client.get(f"/api/projects/{pid}/voice").json()["cast"]}
        self.assertEqual(set(cast), {"rahim", "nila"})
        self.assertEqual((cast["nila"]["lines"], cast["nila"]["voice_id"]), (1, None))
        self.assertEqual(cast["nila"]["effective_voice_id"], "placeholder-en")

    def test_set_cast_replaces_and_clears(self):
        pid = self.approved_project()
        response = self.client.put(f"/api/projects/{pid}/voice/cast", json={"voices": {"nila": "placeholder-en"}})
        self.assertEqual(response.status_code, 200, response.text)
        nila = next(m for m in response.json()["cast"] if m["character_id"] == "nila")
        self.assertEqual(nila["voice_id"], "placeholder-en")
        response = self.client.put(f"/api/projects/{pid}/voice/cast", json={"voices": {"nila": None}})
        nila = next(m for m in response.json()["cast"] if m["character_id"] == "nila")
        self.assertIsNone(nila["voice_id"])

    def test_set_cast_rejects_bad_input(self):
        pid = self.approved_project()
        url = f"/api/projects/{pid}/voice/cast"
        self.assertEqual(self.client.put(url, json={"voices": {"ghost": "placeholder-en"}}).status_code, 422)
        self.assertEqual(self.client.put(url, json={"voices": {"nila": "nope"}}).status_code, 422)
        self.assertEqual(self.client.put(url, json={"voices": {"nila": "placeholder-bn"}}).status_code, 422)
        self.assertEqual(self.client.put(url, json={"voice": {}}).status_code, 422)  # unknown field
        self.assertEqual(self.client.put("/api/projects/nope/voice/cast", json={"voices": {}}).status_code, 404)
        draft = self.client.post("/api/projects", json=PROJECT).json()
        self.assertEqual(self.client.put(f"/api/projects/{draft['id']}/voice/cast", json={"voices": {}}).status_code, 409)

    def test_deleting_the_project_removes_its_audio(self):
        pid = self.approved_project()
        self.client.post(f"/api/projects/{pid}/voice/generate")
        self.assertTrue((self.audio_dir / pid).is_dir())
        self.assertEqual(self.client.delete(f"/api/projects/{pid}").status_code, 204)
        self.assertFalse((self.audio_dir / pid).exists())

    def test_editing_the_storyboard_marks_voice_stale(self):
        pid = self.approved_project()
        self.client.post(f"/api/projects/{pid}/voice/generate")
        scene = {**__import__("fakes").valid_story()["scenes"][1], "narration": "A new line of narration."}
        self.assertEqual(self.client.put(f"/api/projects/{pid}/scenes/scene-002", json=scene).status_code, 200)
        state = self.client.get(f"/api/projects/{pid}/voice").json()
        self.assertEqual([s["status"] for s in state["scenes"]], ["ready", "stale"])
        # the edit withdrew the approval, so generating needs a fresh approval
        self.assertEqual(self.client.post(f"/api/projects/{pid}/voice/generate").status_code, 409)


if __name__ == "__main__":
    unittest.main()
