"""Phase 12, second part: gender and age kept on characters (12.3), the cast suggestion, and the voice test (12.2)."""
import dataclasses
import tempfile
import unittest
from pathlib import Path

from fakes import valid_story
from app.database import connect, init_db
from app.schemas.story import Character, Story
from app.tts.base import VoiceSpec
from app.tts.placeholder import PlaceholderEngine
from app.tts.registry import BUILTIN_VOICES, VoiceRegistry
from app.voice_engine.audio import AudioProcessor
from app.voice_engine.cast_suggest import suggest_cast
from app.voice_engine.voice_test import (
    VERIFIED_SCORE, VoiceTestError, VoiceTester, apply_ratings, fingerprint,
)

try:
    from fastapi.testclient import TestClient
    from pydantic import ValidationError
    from app.config import Settings, get_settings
    from app.deps import get_llm, get_voice_registry
    from app.main import create_app
    from api_helpers import analyze
    from fakes import FakeLLM, valid_story_json
except ImportError:  # fastapi, pydantic or httpx is not installed in this environment
    TestClient = None

PROCESSOR = AudioProcessor()


def voice(vid, gender="", age="", language="bn", available=True, engine="piper", verified=False):
    return {"id": vid, "language": language, "available": available, "engine": engine, "gender": gender,
            "age": age, "verified": verified}


def person(cid, gender="unknown", age="adult", name=None):
    return {"id": cid, "name": name or cid, "gender": gender, "age_group": age}


class CharacterFieldTests(unittest.TestCase):
    def test_older_storyboards_read_unknown(self):
        story = Story.model_validate(valid_story())
        self.assertTrue(all((c.gender, c.age_group) == ("unknown", "unknown") for c in story.characters))

    def test_values_are_checked(self):
        base = {"id": "a", "name": "A", "role": "r", "appearance": "x"}
        self.assertEqual(Character(**base, gender="female", age_group="elder").age_group, "elder")
        for bad in ({"gender": "robot"}, {"age_group": "ancient"}):
            with self.assertRaises(ValidationError):
                Character(**base, **bad)

    def test_the_story_card_values_are_kept_and_a_missing_card_stays_unknown(self):
        from app.story_engine.assemble import to_character
        from app.story_engine.story_card import CardCharacter
        from app.story_engine.vocab import load_vocabulary
        vocab = load_vocabulary()
        described = CardCharacter(id="mira", name_bn="মিরা", name_en="Mira", role="protagonist", gender="female",
                                  age_group="child", hair="braids", skin="brown", wardrobe="frock")
        kept = to_character(described, vocab)
        self.assertEqual((kept.gender, kept.age_group), ("female", "child"))
        undescribed = CardCharacter(id="speaker_1", name_bn="X", name_en="Speaker 1", role="speaker", described=False)
        blank = to_character(undescribed, vocab)
        self.assertEqual((blank.gender, blank.age_group), ("unknown", "unknown"))
        unsure = dataclasses.replace(described, gender="unknown")
        self.assertEqual(to_character(unsure, vocab).gender, "unknown")


class SuggestCastTests(unittest.TestCase):
    def suggest(self, characters, voices, narrator=None, lines=None):
        return {s["character_id"]: s for s in
                suggest_cast(characters, voices, language="bn", narrator_voice_id=narrator, lines=lines)}

    def test_gender_must_match_and_age_decides_between_voices(self):
        voices = [voice("f-old", "female", "older"), voice("f-adult", "female", "adult"), voice("m", "male", "adult")]
        got = self.suggest([person("amma", "female", "elder"), person("rafi", "male", "adult")], voices)
        self.assertEqual((got["amma"]["voice_id"], got["rafi"]["voice_id"]), ("f-old", "m"))

    def test_nothing_is_guessed_when_the_story_gives_no_gender(self):
        got = self.suggest([person("x", "unknown")], [voice("f", "female", "adult")])
        self.assertIsNone(got["x"]["voice_id"])
        self.assertIn("does not say", got["x"]["reason"])

    def test_a_voice_without_gender_is_never_matched(self):
        got = self.suggest([person("x", "male")], [voice("v", "", "adult"), voice("n", "neutral", "adult")])
        self.assertIsNone(got["x"]["voice_id"])
        self.assertIn("gender", got["x"]["reason"])

    def test_placeholder_unavailable_and_other_language_voices_are_left_out(self):
        voices = [voice("p", "male", "adult", engine="placeholder"), voice("off", "male", "adult", available=False),
                  voice("en", "male", "adult", language="en"), voice("ok", "male", "adult")]
        self.assertEqual(self.suggest([person("x", "male")], voices)["x"]["voice_id"], "ok")

    def test_each_character_gets_its_own_voice_and_never_the_narrators_while_there_are_enough(self):
        voices = [voice("m1", "male", "adult"), voice("m2", "male", "adult"), voice("m3", "male", "adult")]
        got = self.suggest([person("a", "male"), person("b", "male")], voices, narrator="m1")
        self.assertEqual({got["a"]["voice_id"], got["b"]["voice_id"]}, {"m2", "m3"})

    def test_when_voices_run_out_one_is_shared_and_the_entry_says_so(self):
        got = self.suggest([person("a", "male"), person("b", "male")], [voice("m1", "male", "adult")])
        voices = {got["a"]["voice_id"], got["b"]["voice_id"]}
        self.assertEqual(voices, {"m1"})
        shared = [s for s in got.values() if s["shared_with"]]
        self.assertEqual(len(shared), 1)
        self.assertIn("shared", shared[0]["reason"])

    def test_the_narrators_voice_is_used_only_as_a_last_resort_and_named(self):
        got = self.suggest([person("a", "male")], [voice("m1", "male", "adult")], narrator="m1")
        self.assertEqual((got["a"]["voice_id"], got["a"]["shared_with"]), ("m1", ["narrator"]))

    def test_the_character_with_most_lines_chooses_first(self):
        voices = [voice("exact", "male", "adult"), voice("close", "male", "young")]
        chars = [person("minor", "male", "adult"), person("main", "male", "adult")]
        got = self.suggest(chars, voices, lines={"main": 9, "minor": 1})
        self.assertEqual((got["main"]["voice_id"], got["minor"]["voice_id"]), ("exact", "close"))

    def test_a_verified_voice_wins_a_tie(self):
        voices = [voice("a", "female", "adult"), voice("b", "female", "adult", verified=True)]
        self.assertEqual(self.suggest([person("x", "female")], voices)["x"]["voice_id"], "b")

    def test_the_result_keeps_the_order_of_the_characters(self):
        chars = [person("one", "male"), person("two", "female"), person("three")]
        out = suggest_cast(chars, [voice("m", "male"), voice("f", "female")], language="bn", narrator_voice_id=None)
        self.assertEqual([s["character_id"] for s in out], ["one", "two", "three"])


def piper_spec(vid="bn-test", **extra):
    values = dict(id=vid, label="Test voice", engine="piper", language="bn", model="/x/model.onnx")
    values.update(extra)
    return VoiceSpec(**values)


def make_registry(*specs):
    return VoiceRegistry(list(specs), factories={"piper": PlaceholderEngine})


@unittest.skipUnless(PROCESSOR.available(), "ffmpeg is required")
class VoiceTestTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        init_db(self.root / "t.sqlite3")
        self.conn = connect(self.root / "t.sqlite3")
        self.addCleanup(self.conn.close)

    def make_tester(self, registry):
        return VoiceTester(self.conn, registry, PROCESSOR, self.root / "audio")

    def test_three_lines_are_made_and_ready(self):
        tester = self.make_tester(make_registry(piper_spec()))
        before = tester.state("bn-test")
        self.assertEqual([line["ready"] for line in before["lines"]], [False] * 3)
        after = tester.generate("bn-test")
        self.assertEqual([line["ready"] for line in after["lines"]], [True] * 3)
        self.assertTrue(all(tester.sample_path("bn-test", n).stat().st_size > 1000 for n in (1, 2, 3)))

    def test_a_voice_cannot_be_rated_before_it_was_heard(self):
        tester = self.make_tester(make_registry(piper_spec()))
        with self.assertRaises(VoiceTestError) as caught:
            tester.rate("bn-test", 5)
        self.assertIn("Play the three", str(caught.exception))

    def test_four_or_more_verifies_and_three_does_not(self):
        registry = make_registry(piper_spec())
        tester = self.make_tester(registry)
        tester.generate("bn-test")
        self.assertFalse(tester.rate("bn-test", VERIFIED_SCORE - 1)["verified"])
        state = tester.rate("bn-test", VERIFIED_SCORE, "clear")
        self.assertEqual((state["verified"], state["rating"], state["note"]), (True, 4, "clear"))
        listed = apply_ratings(registry.describe(), __import__("app.repositories.voice_ratings", fromlist=["x"]).get_all(self.conn), registry)
        row = {v["id"]: v for v in listed}["bn-test"]
        self.assertEqual((row["verified"], row["verified_by"], row["rating"]), (True, "listening test", 4))

    def test_the_score_is_limited_to_one_to_five(self):
        tester = self.make_tester(make_registry(piper_spec()))
        tester.generate("bn-test")
        for bad in (0, 6, -1):
            with self.assertRaises(VoiceTestError):
                tester.rate("bn-test", bad)

    def test_a_placeholder_tone_can_never_be_verified(self):
        registry = VoiceRegistry(list(BUILTIN_VOICES))
        tester = self.make_tester(registry)
        tester.generate("placeholder-bn")
        with self.assertRaises(VoiceTestError) as caught:
            tester.rate("placeholder-bn", 5)
        self.assertIn("development", str(caught.exception))
        self.assertFalse(tester.state("placeholder-bn")["can_verify"])

    def test_a_changed_voice_makes_the_rating_and_the_samples_outdated(self):
        tester = self.make_tester(make_registry(piper_spec()))
        tester.generate("bn-test")
        tester.rate("bn-test", 5)
        changed = self.make_tester(make_registry(piper_spec(model="/x/other.onnx")))
        state = changed.state("bn-test")
        self.assertEqual((state["rating"], state["rating_outdated"], state["verified"]), (None, True, False))
        self.assertEqual([line["ready"] for line in state["lines"]], [False] * 3)
        with self.assertRaises(VoiceTestError):
            changed.rate("bn-test", 5)  # it has to be heard again first

    def test_a_voice_verified_in_the_config_stays_verified_without_a_rating(self):
        registry = make_registry(piper_spec(verified=True))
        listed = apply_ratings(registry.describe(), {}, registry)
        row = {v["id"]: v for v in listed}["bn-test"]
        self.assertEqual((row["verified"], row["verified_by"], row["rating"]), (True, "config", None))

    def test_clearing_a_rating_removes_the_tick(self):
        tester = self.make_tester(make_registry(piper_spec()))
        tester.generate("bn-test")
        tester.rate("bn-test", 5)
        state = tester.clear_rating("bn-test")
        self.assertEqual((state["rating"], state["verified"]), (None, False))

    def test_a_metered_voice_is_not_spoken_without_confirmation(self):
        class Metered(PlaceholderEngine):
            def estimate_credits(self, text):
                return len(text)

        registry = VoiceRegistry([piper_spec()], factories={"piper": Metered})
        tester = self.make_tester(registry)
        with self.assertRaises(VoiceTestError) as caught:
            tester.generate("bn-test")
        self.assertIn("credits", str(caught.exception))
        self.assertFalse(tester.sample_path("bn-test", 1).exists())
        self.assertTrue(all(line["ready"] for line in tester.generate("bn-test", allow_credits=True)["lines"]))

    def test_an_unknown_voice_is_refused(self):
        with self.assertRaises(VoiceTestError):
            self.make_tester(make_registry(piper_spec())).state("nope")

    def test_fingerprint_changes_with_the_model_and_speaker(self):
        a = fingerprint(piper_spec())
        self.assertNotEqual(a, fingerprint(piper_spec(model="/x/other.onnx")))
        self.assertNotEqual(a, fingerprint(piper_spec(speaker=2)))
        self.assertEqual(a, fingerprint(piper_spec(label="renamed")))


@unittest.skipIf(TestClient is None, "fastapi, pydantic and httpx are required")
@unittest.skipUnless(PROCESSOR.available(), "ffmpeg is required")
class ApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        init_db(root / "api.sqlite3")
        settings = Settings(database_path=root / "api.sqlite3", ollama_base_url="http://unused", ollama_model="fake",
                            ollama_timeout_seconds=1, ollama_num_ctx=1024, llm_max_retries=1, cors_origins=(),
                            audio_dir=root / "audio", pronunciation_path=root / "pron.json")
        en_f = piper_spec("en-f", language="en", gender="female", age="adult")
        en_m = piper_spec("en-m", language="en", gender="male", age="adult")
        self.registry = VoiceRegistry([BUILTIN_VOICES[0], BUILTIN_VOICES[1], piper_spec(), en_f, en_m],
                                      factories={"piper": PlaceholderEngine})
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_voice_registry] = lambda: self.registry
        app.dependency_overrides[get_llm] = lambda: FakeLLM([valid_story_json()])
        self.client = TestClient(app)

    def project(self):
        made = self.client.post("/api/projects", json={"title": "River", "story_text": "A boy crosses a river.",
                                                       "language": "en", "voice_id": "en-m"}).json()
        self.assertEqual(analyze(self.client, made["id"])["status"], "succeeded")
        return made["id"]

    def test_voice_test_over_http_from_nothing_to_verified(self):
        voices = {v["id"]: v for v in self.client.get("/api/voices").json()["voices"]}
        self.assertFalse(voices["bn-test"]["verified"])
        state = self.client.get("/api/voices/bn-test/test").json()
        self.assertEqual(len(state["lines"]), 3)
        self.assertEqual(self.client.put("/api/voices/bn-test/rating", json={"score": 5}).status_code, 409)
        made = self.client.post("/api/voices/bn-test/test", json={})
        self.assertEqual((made.status_code, [l["ready"] for l in made.json()["lines"]]), (200, [True] * 3))
        audio = self.client.get("/api/voices/bn-test/test/2/audio")
        self.assertEqual((audio.status_code, audio.headers["content-type"], audio.content[:4]),
                         (200, "audio/wav", b"RIFF"))
        self.assertEqual(self.client.get("/api/voices/bn-test/test/9/audio").status_code, 404)
        rated = self.client.put("/api/voices/bn-test/rating", json={"score": 4, "note": "good"})
        self.assertEqual((rated.status_code, rated.json()["verified"]), (200, True))
        voices = {v["id"]: v for v in self.client.get("/api/voices").json()["voices"]}
        self.assertEqual((voices["bn-test"]["verified"], voices["bn-test"]["verified_by"], voices["bn-test"]["rating"]),
                         (True, "listening test", 4))
        cleared = self.client.delete("/api/voices/bn-test/rating").json()
        self.assertFalse(cleared["verified"])

    def test_bad_input_gets_a_clear_status(self):
        self.assertEqual(self.client.get("/api/voices/nope/test").status_code, 404)
        self.assertEqual(self.client.post("/api/voices/nope/test", json={}).status_code, 404)
        self.assertEqual(self.client.put("/api/voices/bn-test/rating", json={"score": 9}).status_code, 422)
        self.client.post("/api/voices/placeholder-bn/test", json={})
        self.assertEqual(self.client.put("/api/voices/placeholder-bn/rating", json={"score": 5}).status_code, 422)

    def test_cast_suggestion_uses_the_gender_and_age_that_were_saved(self):
        pid = self.project()
        first = self.client.get(f"/api/projects/{pid}/voice/cast-suggestion").json()
        self.assertTrue(all(s["voice_id"] is None for s in first))  # the story gives no gender yet
        for cid, gender in (("rahim", "male"), ("nila", "female")):
            body = next(c for c in self.client.get(f"/api/projects/{pid}").json()["storyboard"]["characters"]
                        if c["id"] == cid)
            body.update(gender=gender, age_group="adult")
            self.assertEqual(self.client.put(f"/api/projects/{pid}/characters/{cid}", json=body).status_code, 200)
        got = {s["character_id"]: s for s in self.client.get(f"/api/projects/{pid}/voice/cast-suggestion").json()}
        self.assertEqual((got["rahim"]["voice_id"], got["nila"]["voice_id"]), ("en-m", "en-f"))
        self.assertEqual(got["rahim"]["shared_with"], ["narrator"])  # en-m is also the narrator's voice
        # a suggestion is only a proposal: nothing was saved
        state = self.client.get(f"/api/projects/{pid}/voice").json()
        self.assertTrue(all(m["voice_id"] is None for m in state["cast"]))
        self.assertEqual({m["character_id"]: (m["gender"], m["age_group"]) for m in state["cast"]},
                         {"rahim": ("male", "adult"), "nila": ("female", "adult")})


if __name__ == "__main__":
    unittest.main()
