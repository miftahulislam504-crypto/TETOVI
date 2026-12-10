"""Phase 14: add, delete and move scenes. A scene keeps its id for good; the story gate keeps watching the words."""
import copy
import pathlib
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import ValidationError

from fakes import VALID_STORY
from render_fixtures import three_scene_story
from story_v2_fakes import TaggingLLM, character
from api_helpers import analyze
from app.config import Settings
from app.database import connect, init_db
from app.deps import get_llm, get_settings
from app.main import create_app
from app.repositories import projects as repo
from app.repositories import visuals as visuals_repo
from app.schemas.story import Story
from app.story_engine.editing import (
    ItemNotFoundError, MAX_SCENE_NUMBER, NEW_SCENE_SECONDS, StoryEditError, add_scene, delete_scene, move_scene,
    next_scene_id,
)

GOLDEN = pathlib.Path(__file__).parent / "fixtures" / "golden"
SCRIPT = (GOLDEN / "g1_dialogue_script.bn.txt").read_text(encoding="utf-8")
CHARS = [character("rafi", "রাফি", "Rafi"), character("sir", "স্যার", "Sir", age_group="elder"),
         character("librarian", "গ্রন্থাগারিক", "Librarian")]


def story():
    return Story.model_validate(three_scene_story())


def ids(s):
    return [scene.id for scene in s.scenes]


class AddSceneTests(unittest.TestCase):
    def test_a_new_scene_takes_the_next_free_number_not_one_in_use(self):
        s = story()
        self.assertEqual(next_scene_id(s), "scene-004")
        without_middle = delete_scene(s, "scene-002")
        self.assertEqual(next_scene_id(without_middle), "scene-004")   # not scene-002 or scene-003, which is still here
        only_last_gone = delete_scene(s, "scene-003")
        self.assertEqual(next_scene_id(only_last_gone), "scene-003")   # the highest was removed, so its number is free

    def test_it_goes_after_the_scene_asked_for_or_at_the_end(self):
        s = story()
        self.assertEqual(ids(add_scene(s, "Later.", after="scene-001")), ["scene-001", "scene-004", "scene-002", "scene-003"])
        self.assertEqual(ids(add_scene(s, "Later.")), ["scene-001", "scene-002", "scene-003", "scene-004"])

    def test_it_continues_the_place_the_people_and_the_mood_and_holds_only_the_persons_words(self):
        s = story()
        before = s.scenes[1]
        new = add_scene(s, "  The water was cold.  ", after="scene-002").scenes[2]
        self.assertEqual(new.narration, "The water was cold.")
        self.assertEqual(new.dialogue, [])
        for field in ("location", "time_of_day", "emotion", "mood", "characters_present", "visual_description"):
            self.assertEqual(getattr(new, field), getattr(before, field), field)
        self.assertEqual((new.title, new.transition.value, new.camera.value), ("New scene", "cut", "static"))
        self.assertEqual(new.estimated_duration_seconds, NEW_SCENE_SECONDS)

    def test_the_tags_are_kept_but_marked_as_the_scene_befores(self):
        data = three_scene_story()
        data["scenes"][0]["direction"] = {"location": "library", "sources": {"location": "hint", "props": "model"},
                                          "flags": ["review:location", "x"]}
        new = add_scene(Story.model_validate(data), "More.", after="scene-001").scenes[1]
        self.assertEqual(new.direction.location, "library")
        self.assertEqual(set(new.direction.sources.values()), {"inherited"})
        self.assertEqual(new.direction.flags, ["x"])   # a review flag belonged to the other scene's own words

    def test_it_does_not_change_the_other_scenes(self):
        s = story()
        new = add_scene(s, "More.", after="scene-001")
        for old, same in zip([s.scenes[0], s.scenes[1], s.scenes[2]], [new.scenes[0], new.scenes[2], new.scenes[3]]):
            self.assertEqual(old, same)

    def test_empty_narration_an_unknown_place_and_too_many_scenes_are_refused(self):
        s = story()
        with self.assertRaises(StoryEditError):
            add_scene(s, "   ")
        with self.assertRaises(ItemNotFoundError):
            add_scene(s, "x", after="scene-009")
        data = three_scene_story()
        base = data["scenes"][0]
        data["scenes"] = [{**copy.deepcopy(base), "id": f"scene-{n:03d}"} for n in range(1, 61)]
        with self.assertRaises(ValidationError):   # the story's own limit of 60 scenes
            add_scene(Story.model_validate(data), "one too many")

    def test_the_highest_scene_number_is_a_limit_not_a_wrap(self):
        data = three_scene_story()
        data["scenes"][2]["id"] = f"scene-{MAX_SCENE_NUMBER:03d}"
        with self.assertRaisesRegex(StoryEditError, "no free scene number"):
            add_scene(Story.model_validate(data), "x")


class DeleteAndMoveTests(unittest.TestCase):
    def test_delete_removes_exactly_that_scene_and_keeps_the_ids_of_the_rest(self):
        self.assertEqual(ids(delete_scene(story(), "scene-002")), ["scene-001", "scene-003"])

    def test_the_last_scene_cannot_be_deleted_and_an_unknown_one_is_not_found(self):
        one = delete_scene(delete_scene(story(), "scene-001"), "scene-002")
        with self.assertRaisesRegex(StoryEditError, "at least one scene"):
            delete_scene(one, "scene-003")
        with self.assertRaises(ItemNotFoundError):
            delete_scene(story(), "scene-009")

    def test_move_swaps_neighbours_and_keeps_every_scene_whole(self):
        s = story()
        down = move_scene(s, "scene-001", "down")
        self.assertEqual(ids(down), ["scene-002", "scene-001", "scene-003"])
        self.assertEqual(down.scenes[1], s.scenes[0])
        self.assertEqual(ids(move_scene(down, "scene-001", "up")), ids(s))

    def test_a_scene_at_the_edge_cannot_go_further(self):
        with self.assertRaisesRegex(StoryEditError, "already first"):
            move_scene(story(), "scene-001", "up")
        with self.assertRaisesRegex(StoryEditError, "already last"):
            move_scene(story(), "scene-003", "down")
        with self.assertRaises(ItemNotFoundError):
            move_scene(story(), "scene-009", "up")


class ApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "t.sqlite3"
        init_db(self.db)
        settings = Settings(database_path=self.db, ollama_base_url="http://unused", ollama_model="fake-model",
                            ollama_timeout_seconds=1, ollama_num_ctx=1024, llm_max_retries=1, cors_origins=(), story_engine="v2")
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_llm] = lambda: TaggingLLM(CHARS, location="library", time_of_day="afternoon")
        self.client = TestClient(app)
        self.pid = self.client.post("/api/projects", json={"title": "T", "story_text": SCRIPT, "language": "bn",
                                                           "aspect_ratio": "9:16"}).json()["id"]
        self.assertEqual(analyze(self.client, self.pid)["status"], "succeeded")
        self.conn = connect(self.db)
        self.addCleanup(self.conn.close)

    def scenes(self):
        return [s["id"] for s in self.client.get(f"/api/projects/{self.pid}").json()["storyboard"]["scenes"]]

    def check(self):
        return self.client.get(f"/api/projects/{self.pid}/storyboard-check").json()

    def test_adding_a_scene_returns_201_and_puts_it_where_asked(self):
        before = self.scenes()
        response = self.client.post(f"/api/projects/{self.pid}/scenes", json={"narration": "A line of my own.", "after": before[1], "title": "Mine"})
        self.assertEqual(response.status_code, 201, response.text)
        scenes = response.json()["storyboard"]["scenes"]
        self.assertEqual([s["id"] for s in scenes][:3], [before[0], before[1], "scene-013"])
        self.assertEqual((scenes[2]["title"], scenes[2]["narration"]), ("Mine", "A line of my own."))
        self.assertEqual(len(scenes), len(before) + 1)

    def test_any_structural_edit_withdraws_an_approval(self):
        self.client.post(f"/api/projects/{self.pid}/approve-storyboard", json={"accept_problems": True})
        self.assertEqual(self.client.get(f"/api/projects/{self.pid}").json()["status"], "approved")
        self.client.post(f"/api/projects/{self.pid}/scenes/scene-002/move", json={"direction": "down"})
        self.assertEqual(self.client.get(f"/api/projects/{self.pid}").json()["status"], "analyzed")

    def test_the_gate_does_not_mind_the_ids_but_still_watches_the_words(self):
        """Moving, adding and deleting leave ids out of order; that alone is no problem. Words the story does not have,
        or story words no scene has, still are: the gate compares the storyboard with the story every time."""
        base = f"/api/projects/{self.pid}"
        self.assertEqual(self.check()["problems"], [])
        self.client.post(f"{base}/scenes/scene-002/move", json={"direction": "up"})
        self.assertEqual([p for p in self.check()["problems"] if "scene ids" in p], [])   # ids out of order: fine
        self.client.post(f"{base}/scenes/scene-002/move", json={"direction": "down"})      # back as it was
        self.client.delete(f"{base}/scenes/scene-003")
        problems = self.check()["problems"]
        self.assertTrue(any("holds only" in p and "of the story" in p for p in problems), problems)   # words are missing
        self.assertFalse(any("scene ids" in p for p in problems), problems)
        added = self.client.post(f"{base}/scenes", json={"narration": "Words that are nowhere in the story."})
        self.assertEqual(added.status_code, 201)
        problems = self.check()["problems"]
        self.assertTrue(any("not in the story" in p for p in problems), problems)          # words that were added
        approved = self.client.post(f"{base}/approve-storyboard", json={"accept_problems": True})
        self.assertEqual(approved.status_code, 200)                                         # still the person's call
        blocked = self.client.post(f"{base}/approve-storyboard", json={})
        self.assertEqual(blocked.status_code, 409)

    def test_moving_a_scene_back_to_where_it_was_leaves_nothing_to_fix(self):
        base = f"/api/projects/{self.pid}"
        self.client.post(f"{base}/scenes/scene-005/move", json={"direction": "up"})
        self.client.post(f"{base}/scenes/scene-005/move", json={"direction": "down"})
        self.assertEqual(self.check()["problems"], [])

    def test_a_model_answer_must_still_have_ordered_ids_even_though_the_gate_does_not(self):
        from app.story_engine.scene_builder import scene_problems
        data = three_scene_story()
        data["scenes"][0]["id"], data["scenes"][1]["id"] = "scene-002", "scene-001"
        shuffled = Story.model_validate(data)
        self.assertTrue(any("scene ids" in p for p in scene_problems(shuffled)))
        self.assertEqual([p for p in scene_problems(shuffled, ordered_ids=False) if "scene ids" in p], [])

    def test_deleting_a_scene_forgets_its_picture_choices(self):
        visuals_repo.set_overrides(self.conn, self.pid, "scene-002", {"background": {"id": "library"}})
        visuals_repo.set_overrides(self.conn, self.pid, "scene-003", {"background": {"id": "cafe"}})
        response = self.client.delete(f"/api/projects/{self.pid}/scenes/scene-002")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("scene-002", self.scenes())
        rows = visuals_repo.get_rows(self.conn, self.pid)
        self.assertNotIn("scene-002", rows)
        self.assertIn("scene-003", rows)     # the neighbour's choices are untouched

    def test_moving_keeps_a_scenes_picture_choices_with_it(self):
        visuals_repo.set_overrides(self.conn, self.pid, "scene-002", {"background": {"id": "library"}})
        self.client.post(f"/api/projects/{self.pid}/scenes/scene-002/move", json={"direction": "up"})
        self.assertEqual(self.scenes()[:2], ["scene-002", "scene-001"])
        self.assertEqual(visuals_repo.get_rows(self.conn, self.pid)["scene-002"]["overrides"], {"background": {"id": "library"}})

    def test_errors_are_plain_status_codes(self):
        base = f"/api/projects/{self.pid}"
        self.assertEqual(self.client.post(f"{base}/scenes", json={"narration": ""}).status_code, 422)
        self.assertEqual(self.client.post(f"{base}/scenes", json={"narration": "x", "after": "scene-900"}).status_code, 404)
        self.assertEqual(self.client.post(f"{base}/scenes", json={"narration": "x", "after": "nope"}).status_code, 422)
        self.assertEqual(self.client.post(f"{base}/scenes", json={"narration": "x", "extra": 1}).status_code, 422)
        self.assertEqual(self.client.delete(f"{base}/scenes/scene-900").status_code, 404)
        self.assertEqual(self.client.post(f"{base}/scenes/scene-001/move", json={"direction": "up"}).status_code, 422)
        self.assertEqual(self.client.post(f"{base}/scenes/scene-001/move", json={"direction": "left"}).status_code, 422)
        self.assertEqual(self.client.post(f"{base}/scenes/scene-900/move", json={"direction": "up"}).status_code, 404)
        self.assertEqual(self.client.post("/api/projects/nope/scenes", json={"narration": "x"}).status_code, 404)

    def test_no_storyboard_yet_is_a_404_not_a_crash(self):
        other = self.client.post("/api/projects", json={"title": "N", "story_text": "A story.", "language": "en"}).json()["id"]
        self.assertEqual(self.client.post(f"/api/projects/{other}/scenes", json={"narration": "x"}).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/projects/{other}/scenes/scene-001").status_code, 404)

    def test_every_scene_can_be_deleted_but_one(self):
        for scene_id in self.scenes()[1:]:
            self.assertEqual(self.client.delete(f"/api/projects/{self.pid}/scenes/{scene_id}").status_code, 200)
        self.assertEqual(self.scenes(), ["scene-001"])
        self.assertEqual(self.client.delete(f"/api/projects/{self.pid}/scenes/scene-001").status_code, 422)


if __name__ == "__main__":
    unittest.main()


from api_helpers import analyze as analyze_story   # noqa: E402  (used by the voice test below)
from app.deps import get_voice_registry   # noqa: E402
from app.tts.registry import BUILTIN_VOICES, VoiceRegistry   # noqa: E402
from app.voice_engine.audio import AudioProcessor   # noqa: E402
from fakes import FakeLLM, valid_story_json   # noqa: E402


@unittest.skipUnless(AudioProcessor().available(), "ffmpeg is required")
class VoiceSurvivesStructureEditsTests(unittest.TestCase):
    """The promise of a permanent scene id: what was made for a scene stays valid when the scene moves, and a scene that is
    added is the only thing left to make."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Path(tmp.name) / "v.sqlite3"
        init_db(db)
        settings = Settings(database_path=db, ollama_base_url="http://unused", ollama_model="fake-model",
                            ollama_timeout_seconds=1, ollama_num_ctx=1024, llm_max_retries=1, cors_origins=(),
                            audio_dir=Path(tmp.name) / "audio")
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_voice_registry] = lambda: VoiceRegistry(list(BUILTIN_VOICES))
        app.dependency_overrides[get_llm] = lambda: FakeLLM([valid_story_json()])
        self.client = TestClient(app)
        self.pid = self.client.post("/api/projects", json={"title": "River", "story_text": "A boy crosses a river.",
                                                           "language": "en", "voice_id": "placeholder-en"}).json()["id"]
        self.assertEqual(analyze_story(self.client, self.pid)["status"], "succeeded")
        self.client.post(f"/api/projects/{self.pid}/approve-storyboard", json={"accept_problems": True})
        made = self.client.post(f"/api/projects/{self.pid}/voice/generate", json={})
        self.assertEqual(made.status_code, 200, made.text)

    def voice(self):
        return self.client.get(f"/api/projects/{self.pid}/voice").json()

    def statuses(self):
        return {s["scene_id"]: s["status"] for s in self.voice()["scenes"]}

    def reapprove(self):
        self.client.post(f"/api/projects/{self.pid}/approve-storyboard", json={"accept_problems": True})

    def test_a_voice_made_for_every_scene_to_start_with(self):
        self.assertEqual(set(self.statuses().values()), {"ready"})

    def test_adding_a_scene_leaves_the_others_ready_and_the_new_one_to_make(self):
        before = self.statuses()
        self.client.post(f"/api/projects/{self.pid}/scenes", json={"narration": "She waved.", "after": "scene-001"})
        self.reapprove()
        after = self.statuses()
        for scene_id, status in before.items():
            self.assertEqual(after[scene_id], status, scene_id)    # nothing already made is made again
        self.assertEqual(after["scene-003"], "pending")
        self.assertEqual(self.client.post(f"/api/projects/{self.pid}/voice/generate", json={}).json()["generated"], 1)
        self.assertEqual(set(self.statuses().values()), {"ready"})

    def test_moving_a_scene_keeps_its_voice_and_changes_the_order_of_the_story(self):
        durations = {s["scene_id"]: s.get("duration_seconds") for s in self.voice()["scenes"]}
        self.client.post(f"/api/projects/{self.pid}/scenes/scene-001/move", json={"direction": "down"})
        self.reapprove()
        state = self.voice()
        self.assertEqual([s["scene_id"] for s in state["scenes"]], ["scene-002", "scene-001"])
        self.assertEqual(set(self.statuses().values()), {"ready"})
        self.assertEqual({s["scene_id"]: s.get("duration_seconds") for s in state["scenes"]}, durations)
        self.assertEqual(self.client.post(f"/api/projects/{self.pid}/voice/generate", json={}).json()["generated"], 0)

    def test_deleting_a_scene_drops_its_voice_and_keeps_the_other(self):
        self.client.delete(f"/api/projects/{self.pid}/scenes/scene-001")
        self.reapprove()
        self.assertEqual(self.statuses(), {"scene-002": "ready"})
        self.assertEqual(self.client.get(f"/api/projects/{self.pid}/voice/segments/scene-001-s01/audio").status_code, 404)
