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
class RenderApiTests(unittest.TestCase):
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
        registry = VoiceRegistry(list(BUILTIN_VOICES))
        self.app = create_app()
        self.app.dependency_overrides[get_settings] = lambda: settings
        self.app.dependency_overrides[get_voice_registry] = lambda: registry
        self.app.dependency_overrides[get_llm] = lambda: FakeLLM([valid_story_json()])
        self.client = TestClient(self.app)
        self.started = []
        self.addCleanup(self.wait_for_started_jobs)

    def wait_for_started_jobs(self):
        for job_id in self.started:
            self.wait(job_id)

    def wait(self, job_id, timeout=180):
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = self.client.get(f"/api/render-jobs/{job_id}").json()
            if job["status"] in ("succeeded", "failed", "cancelled"):
                return job
            time.sleep(0.3)
        self.fail("the render did not finish in time")

    def project(self, voice=True):
        pid = self.client.post("/api/projects", json=PROJECT).json()["id"]
        self.assertEqual(analyze(self.client, pid)["status"], "succeeded")
        self.assertEqual(self.client.post(f"/api/projects/{pid}/approve-storyboard").status_code, 200)
        if voice:
            self.assertEqual(self.client.post(f"/api/projects/{pid}/voice/generate", json={}).status_code, 200)
        return pid

    def start(self, pid, quality="preview"):
        response = self.client.post(f"/api/projects/{pid}/render", json={"quality": quality})
        if response.status_code == 202:
            self.started.append(response.json()["id"])
        return response

    def test_unknown_things_are_404(self):
        self.assertEqual(self.client.get("/api/projects/nope/render").status_code, 404)
        self.assertEqual(self.client.post("/api/projects/nope/render", json={}).status_code, 404)
        self.assertEqual(self.client.get("/api/render-jobs/nope").status_code, 404)
        self.assertEqual(self.client.get("/api/render-jobs/nope/log").status_code, 404)
        self.assertEqual(self.client.post("/api/render-jobs/nope/cancel").status_code, 404)
        self.assertEqual(self.client.post("/api/render-jobs/nope/retry").status_code, 404)
        self.assertEqual(self.client.get("/api/render-jobs/nope/files/video.mp4").status_code, 404)
        self.assertEqual(self.client.get("/api/projects/nope/exports").status_code, 404)

    def test_a_project_without_voice_says_what_is_missing_and_cannot_be_rendered(self):
        pid = self.project(voice=False)
        overview = self.client.get(f"/api/projects/{pid}/render").json()
        self.assertFalse(overview["ready"])
        self.assertIn("voice", [c["key"] for c in overview["checks"] if not c["ok"]])
        self.assertEqual(self.start(pid).status_code, 409)
        self.assertEqual(self.client.get(f"/api/projects/{pid}/exports").json(), {"job_id": None, "is_current": False, "files": []})

    def test_settings_are_validated_and_saved(self):
        pid = self.project(voice=False)
        self.assertEqual(self.client.put(f"/api/projects/{pid}/render/settings", json={"subtitles": "huge"}).status_code, 422)
        self.assertEqual(self.client.put(f"/api/projects/{pid}/render/settings", json={"music_volume": 2}).status_code, 422)
        self.assertEqual(self.client.put(f"/api/projects/{pid}/render/settings", json={"colour": "red"}).status_code, 422)
        self.assertEqual(self.client.put(f"/api/projects/{pid}/render/settings",
                                         json={"music": "file", "music_file": "nope.mp3"}).status_code, 422)
        body = self.client.put(f"/api/projects/{pid}/render/settings", json={"music": "off", "music_volume": 0.2}).json()
        self.assertEqual((body["settings"]["music"], body["settings"]["music_volume"]), ("off", 0.2))
        self.assertEqual(self.client.get(f"/api/projects/{pid}/render").json()["settings"]["music"], "off")

    def test_a_bad_quality_is_422(self):
        pid = self.project()
        self.assertEqual(self.client.post(f"/api/projects/{pid}/render", json={"quality": "ultra"}).status_code, 422)

    def test_render_watch_download_and_render_again(self):
        pid = self.project()
        overview = self.client.get(f"/api/projects/{pid}/render").json()
        self.assertTrue(overview["ready"], overview["checks"])
        self.assertEqual(len(overview["timeline"]["scenes"]), 2)

        response = self.start(pid)
        self.assertEqual(response.status_code, 202, response.text)
        job_id = response.json()["id"]
        self.assertEqual(self.start(pid).status_code, 409)  # one at a time per project
        job = self.wait(job_id)
        self.assertEqual((job["status"], job["error"]), ("succeeded", None), self.client.get(f"/api/render-jobs/{job_id}/log").text)
        self.assertEqual({f["name"] for f in job["files"]},
                         {"video.mp4", "narration.wav", "captions.srt", "storyboard.jpg", "project.json", "render.log"})
        self.assertIn("Finished.", self.client.get(f"/api/render-jobs/{job_id}/log").text)

        exports = self.client.get(f"/api/projects/{pid}/exports").json()
        self.assertEqual((exports["job_id"], exports["is_current"]), (job_id, True))
        self.assertTrue(all(f["url"].startswith(f"/api/render-jobs/{job_id}/files/") for f in exports["files"]))

        whole = self.client.get(f"/api/render-jobs/{job_id}/files/video.mp4")
        self.assertEqual((whole.status_code, whole.headers["content-type"]), (200, "video/mp4"))
        size = len(whole.content)
        self.assertGreater(size, 1000)
        part = self.client.get(f"/api/render-jobs/{job_id}/files/video.mp4", headers={"Range": "bytes=0-99"})
        self.assertEqual((part.status_code, len(part.content)), (206, 100))
        self.assertEqual(part.headers["content-range"], f"bytes 0-99/{size}")
        self.assertEqual(part.content, whole.content[:100])
        tail = self.client.get(f"/api/render-jobs/{job_id}/files/video.mp4", headers={"Range": "bytes=-50"})
        self.assertEqual(tail.content, whole.content[-50:])
        self.assertEqual(self.client.get(f"/api/render-jobs/{job_id}/files/video.mp4",
                                         headers={"Range": f"bytes={size + 10}-"}).status_code, 416)
        download = self.client.get(f"/api/render-jobs/{job_id}/files/captions.srt?download=true")
        self.assertIn("attachment", download.headers["content-disposition"])
        self.assertEqual(self.client.get(f"/api/render-jobs/{job_id}/files/secret.txt").status_code, 404)

        again = self.client.post(f"/api/render-jobs/{job_id}/retry")
        self.assertEqual((again.status_code, again.json()["quality"]), (202, "preview"))
        self.started.append(again.json()["id"])
        self.assertEqual(self.wait(again.json()["id"])["status"], "succeeded")

    def test_a_render_can_be_stopped(self):
        pid = self.project()
        job_id = self.start(pid, "final").json()["id"]
        stopped = self.client.post(f"/api/render-jobs/{job_id}/cancel")
        self.assertEqual(stopped.status_code, 200)
        self.assertTrue(stopped.json()["cancel_requested"])
        self.assertIn(self.wait(job_id)["status"], ("cancelled", "succeeded"))  # it may have finished first


if __name__ == "__main__":
    unittest.main()
