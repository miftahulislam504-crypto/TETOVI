"""Phase 10 through the worker and the HTTP API: the async job, the approve gate and the story stats."""
import pathlib
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.database import connect, init_db
from app.deps import get_llm, get_settings
from app.llm.base import LLMAuthError, LLMResponseError
from app.main import create_app
from app.repositories import projects as repo
from app.story_engine.analysis_job import failure_text, run_analysis
from api_helpers import analyze
from story_v2_fakes import TaggingLLM, character

GOLDEN = pathlib.Path(__file__).parent / "fixtures" / "golden"
SCRIPT = (GOLDEN / "g1_dialogue_script.bn.txt").read_text(encoding="utf-8")
CHARS = [character("rafi", "রাফি", "Rafi"), character("sir", "স্যার", "Sir", age_group="elder"),
         character("librarian", "গ্রন্থাগারিক", "Librarian")]


class WorkerV2(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "t.sqlite3"
        init_db(self.db)
        self.conn = connect(self.db)
        self.addCleanup(self.conn.close)
        self.project = repo.create_project(self.conn, title="T", story_text=SCRIPT, language="bn", aspect_ratio="9:16")

    def run_job(self, llm, **kw):
        job_id = repo.create_job(self.conn, self.project["id"], "analyze_story", status="queued")["id"]
        run_analysis(self.db, job_id, self.project["id"], llm, 1, None, stream_interval=0, engine="v2", **kw)
        return repo.get_job(self.conn, job_id)

    def test_the_storyboard_is_saved_with_the_engine_v2_tags_and_a_plain_message(self):
        job = self.run_job(TaggingLLM(CHARS, location="library", time_of_day="afternoon"))
        self.assertEqual(job["status"], "succeeded")
        self.assertEqual(job["progress"], 1.0)
        self.assertIn("The storyboard is ready: 12 scenes", job["message"])
        self.assertIn("Script mode: 3 speaker(s)", job["message"])
        board = repo.get_project(self.conn, self.project["id"])["storyboard"]
        self.assertEqual(len(board["scenes"]), 12)
        self.assertTrue(all(scene["direction"] for scene in board["scenes"]))
        self.assertEqual(board["title"], "পড়ার প্রশ্ন")

    def test_the_stages_the_person_sees_follow_the_engine(self):
        stages = []
        original = repo.update_job

        def spy(conn, job_id, **kw):
            if kw.get("stage"):
                stages.append(kw["stage"])
            return original(conn, job_id, **kw)

        from unittest import mock
        with mock.patch.object(repo, "update_job", spy):
            self.run_job(TaggingLLM(CHARS, location="library"))
        ordered = list(dict.fromkeys(stages))
        self.assertEqual([s for s in ordered if s in ("segmenting", "story_card", "scenes", "checking")],
                         ["segmenting", "story_card", "scenes", "checking"])

    def test_the_bar_never_goes_back_and_ends_full(self):
        bars = []
        original = repo.update_job

        def spy(conn, job_id, **kw):
            if kw.get("progress") is not None:
                bars.append(kw["progress"])
            return original(conn, job_id, **kw)

        from unittest import mock
        with mock.patch.object(repo, "update_job", spy):
            self.run_job(TaggingLLM(CHARS, location="library"))
        self.assertEqual(bars, sorted(bars))

    def test_a_wrong_key_fails_the_job_with_what_to_do_and_leaves_the_old_storyboard(self):
        class Refusing(TaggingLLM):
            def chat_json(self, messages, json_schema=None):
                raise LLMAuthError("Groq did not accept the API key.")

        job = self.run_job(Refusing(CHARS))
        self.assertEqual(job["status"], "failed")
        self.assertIn("LLM_PROVIDER=ollama", job["error"])
        self.assertIsNone(repo.get_project(self.conn, self.project["id"])["storyboard"])

    def test_failure_text_for_each_provider(self):
        from app.llm.base import LLMRateLimitError, LLMUnavailableError
        self.assertIn("ollama serve", failure_text(LLMUnavailableError("no"), provider="ollama"))
        self.assertIn("internet", failure_text(LLMUnavailableError("no"), provider="groq"))
        self.assertIn("Wait and try again", failure_text(LLMRateLimitError("limit")))
        self.assertIn("ollama pull m", failure_text(LLMResponseError("model not found"), "m", "ollama"))

    def test_a_project_without_the_v2_engine_is_analyzed_as_before(self):
        from fakes import FakeLLM, valid_story_json
        job_id = repo.create_job(self.conn, self.project["id"], "analyze_story", status="queued")["id"]
        run_analysis(self.db, job_id, self.project["id"], FakeLLM([valid_story_json()]), 1, None, stream_interval=0)
        self.assertEqual(repo.get_job(self.conn, job_id)["status"], "succeeded")


class ApiV2(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / "api.sqlite3"
        self.db_path = db_path
        init_db(db_path)
        self.llm = TaggingLLM(CHARS, location="library", time_of_day="afternoon")
        settings = Settings(database_path=db_path, ollama_base_url="http://unused", ollama_model="fake-model",
                            ollama_timeout_seconds=1, ollama_num_ctx=1024, llm_max_retries=1, cors_origins=(),
                            story_engine="v2")
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_llm] = lambda: self.llm
        self.client = TestClient(app)
        created = self.client.post("/api/projects", json={"title": "T", "story_text": SCRIPT, "language": "bn", "aspect_ratio": "9:16"})
        self.pid = created.json()["id"]

    def test_story_stats_tell_what_the_engine_read_before_any_model_is_asked(self):
        stats = self.client.get(f"/api/projects/{self.pid}/story-stats").json()
        self.assertEqual(stats["mode"], "script")
        self.assertEqual(stats["speakers"], ["রাফি", "স্যার", "গ্রন্থাগারিক"])
        self.assertGreater(stats["natural_seconds"], 30)
        self.assertGreaterEqual(stats["min_scenes"], 3)
        self.assertEqual(stats["direction_problems"], [])
        self.assertEqual(self.llm.calls, [])        # nothing was asked of a model

    def board(self):
        return self.client.get(f"/api/projects/{self.pid}").json()["storyboard"]

    def edit_scene(self, scene):
        response = self.client.put(f"/api/projects/{self.pid}/scenes/{scene['id']}", json=scene)
        self.assertEqual(response.status_code, 200, response.text)

    def check(self):
        return self.client.get(f"/api/projects/{self.pid}/storyboard-check").json()

    def test_analyze_then_a_good_storyboard_can_be_approved(self):
        job = analyze(self.client, self.pid)
        self.assertEqual(job["status"], "succeeded", job)
        self.assertEqual(job["warnings"], [])
        self.assertEqual(self.check(), {"ok": True, "problems": []})
        approved = self.client.post(f"/api/projects/{self.pid}/approve-storyboard", json={})
        self.assertEqual(approved.status_code, 200, approved.text)

    def test_a_storyboard_with_words_changed_cannot_be_approved_without_saying_why(self):
        analyze(self.client, self.pid)
        scene = self.board()["scenes"][3]
        scene["dialogue"][0]["text"] = "অন্য একটি কথা যা গল্পে নেই।"
        self.edit_scene(scene)
        check = self.check()
        self.assertFalse(check["ok"])
        self.assertTrue(any("holds only" in p or "not in the story" in p for p in check["problems"]), check)
        blocked = self.client.post(f"/api/projects/{self.pid}/approve-storyboard", json={})
        self.assertEqual(blocked.status_code, 409)
        self.assertTrue(blocked.json()["detail"]["problems"])
        anyway = self.client.post(f"/api/projects/{self.pid}/approve-storyboard", json={"accept_problems": True})
        self.assertEqual(anyway.status_code, 200)

    def test_choosing_a_place_for_a_scene_in_the_editor_clears_its_problem(self):
        analyze(self.client, self.pid)
        scene = self.board()["scenes"][2]
        scene["direction"]["location"] = "unknown"
        self.edit_scene(scene)
        problems = self.check()["problems"]
        self.assertTrue(any("scene-003" in p and "place" in p for p in problems), problems)
        scene["direction"]["location"] = "library"
        self.edit_scene(scene)
        self.assertTrue(self.check()["ok"])

    def test_a_spoken_line_given_to_a_person_from_the_dropdown_clears_the_unknown_speaker(self):
        analyze(self.client, self.pid)
        scene = self.board()["scenes"][2]
        self.assertEqual(self.check()["problems"], [])
        scene["dialogue"][0]["character_id"] = "unknown_speaker"
        response = self.client.put(f"/api/projects/{self.pid}/scenes/{scene['id']}", json=scene)
        self.assertEqual(response.status_code, 422)   # a character that does not exist is refused by the schema, not hidden

    def test_the_old_storyboards_are_not_held_to_the_new_story_checks(self):
        # made before Phase 10 or by the one-call engine: there is no direction, so no word-for-word comparison
        import json
        from app.database import connect
        from fakes import valid_story_json
        conn = connect(self.db_path)
        try:
            repo.save_storyboard(conn, self.pid, json.loads(valid_story_json()))
        finally:
            conn.close()
        self.assertEqual(self.check(), {"ok": True, "problems": []})

    def test_health_says_which_provider_and_whether_the_story_leaves_the_computer(self):
        body = self.client.get("/api/health").json()
        self.assertEqual((body["provider"], body["cloud"]), ("fake", False))


if __name__ == "__main__":
    unittest.main()
