"""Phase 10.3 and 10.4: the model's answers are checked against closed lists and the story itself."""
import json
import unittest

from app.schemas.story import Language
from app.story_engine.clean import clean_story
from app.story_engine.director import (
    Fixed, SceneTags, apply_fixed, chunk_plans, director_messages, director_schema, parse_director, resolve_hints,
    safe_tags, scene_uid,
)
from app.story_engine.planner import plan_scenes
from app.story_engine.segmenter import segment
from app.story_engine.speakers import Named
from app.story_engine.story_card import card_messages, card_schema, fallback_card, parse_card
from app.story_engine.vocab import load_vocabulary

VOCAB = load_vocabulary()
SOURCE = "রাফি আর বন্ধু কথা বলছিল। বন্ধু বলল, “চলো।”"


def card(**changes):
    base = {"title_en": "Talk", "logline": "Two friends talk.", "setting": "a city", "tone": "quiet",
            "characters": [
                {"id": "rafi", "name_bn": "রাফি", "name_en": "Rafi", "role": "protagonist", "gender": "male", "age_group": "adult",
                 "hair": "short_black", "skin": "brown", "wardrobe": "tshirt_jeans", "accessories": ["none"], "colors": ["blue", "black"]},
                {"id": "friend", "name_bn": "বন্ধু", "name_en": "Friend", "role": "friend", "gender": "male", "age_group": "adult",
                 "hair": "curly_black", "skin": "tan", "wardrobe": "shirt_trousers", "accessories": ["glasses"], "colors": ["green", "brown"]}],
            "groups": []}
    base.update(changes)
    return json.dumps(base, ensure_ascii=False)


class StoryCardTests(unittest.TestCase):
    def test_a_good_card_is_accepted(self):
        found, problems = parse_card(card(), SOURCE, VOCAB)
        self.assertEqual(problems, [])
        self.assertEqual([c.id for c in found.characters], ["rafi", "friend"])

    def test_a_name_the_story_does_not_have_is_refused(self):
        data = json.loads(card())
        data["characters"][0]["name_bn"] = "করিম"
        found, problems = parse_card(json.dumps(data, ensure_ascii=False), SOURCE, VOCAB)
        self.assertIsNone(found)
        self.assertTrue(any("not written in the story" in p for p in problems), problems)

    def test_a_broken_bengali_word_in_a_name_is_refused(self):
        data = json.loads(card())
        data["characters"][0]["name_bn"] = "রাফিwebtoken"
        _, problems = parse_card(json.dumps(data, ensure_ascii=False), "রাফিwebtoken বলল", VOCAB)
        self.assertTrue(any("mixes Bengali and Latin" in p for p in problems), problems)

    def test_bengali_in_an_english_field_is_refused(self):
        _, problems = parse_card(card(logline="দুই বন্ধু কথা বলে।"), SOURCE, VOCAB)
        self.assertTrue(any("logline must be English" in p for p in problems), problems)

    def test_a_look_outside_the_closed_list_is_refused(self):
        data = json.loads(card())
        data["characters"][0]["hair"] = "purple_mohawk"
        _, problems = parse_card(json.dumps(data, ensure_ascii=False), SOURCE, VOCAB)
        self.assertTrue(any("hair" in p and "allowed list" in p for p in problems), problems)

    def test_a_looping_logline_is_refused(self):
        loop = " ".join(["the people think about the people"] * 5)
        _, problems = parse_card(card(logline=loop), SOURCE, VOCAB)
        self.assertTrue(any("repeats itself" in p for p in problems), problems)

    def test_every_speaker_of_a_script_must_be_a_character(self):
        _, problems = parse_card(card(), SOURCE + " স্যার", VOCAB, required_names=("স্যার",))
        self.assertTrue(any("স্যার" in p for p in problems), problems)

    def test_not_json_is_a_problem_not_a_crash(self):
        found, problems = parse_card("sorry, here is the story", SOURCE, VOCAB)
        self.assertIsNone(found)
        self.assertTrue(problems)

    def test_the_schema_holds_the_closed_lists_as_enums(self):
        schema = card_schema(VOCAB)
        item = schema["properties"]["characters"]["items"]["properties"]
        self.assertEqual(item["hair"]["enum"], list(VOCAB.ids("hair")))
        self.assertEqual(item["gender"]["enum"], ["male", "female", "unknown"])

    def test_the_prompt_forbids_writing_the_story_and_shows_the_lists(self):
        text = card_messages("গল্প", Language.BN, VOCAB)[0]["content"]
        self.assertIn("never write, translate, summarize or rewrite", text)
        self.assertIn("short_black", text)
        self.assertNotIn("Write the title and summary in Bengali", text)

    def test_a_retry_shows_the_model_what_was_wrong(self):
        messages = card_messages("গল্প", Language.BN, VOCAB, previous="{}", error="hair is missing")
        self.assertIn("hair is missing", messages[-1]["content"])

    def test_the_fallback_card_has_the_names_and_no_invented_look(self):
        seg = segment(clean_story("রাফি: হ্যালো।\nস্যার: এসো।\nরাফি: ঠিক।\nস্যার: আচ্ছা।"))
        fallback = fallback_card(seg)
        self.assertTrue(fallback.fallback)
        self.assertEqual([c.name_bn for c in fallback.characters], ["রাফি", "স্যার"])
        self.assertTrue(all(c.hair == "" and not c.described for c in fallback.characters))


def chunk_for(text):
    seg = segment(clean_story(text))
    plans = plan_scenes(seg.beats, "bn")
    return seg, plans, chunk_plans(plans)


class DirectorTests(unittest.TestCase):
    def answer(self, **scene):
        base = {"uid": "s1", "title": "T", "location": "library", "time_of_day": "evening", "weather": "clear", "props": ["book"],
                "characters": [{"id": "rafi", "pose": "stand", "expression": "calm"}], "emotion": "calm", "mood": "quiet",
                "shot": "medium", "camera": "static", "metaphor": "none", "sfx": [], "music_mood": "none", "note": "",
                "dialogue_emotions": [], "speakers": []}
        base.update(scene)
        return json.dumps({"scenes": [base]}, ensure_ascii=False)

    def setUp(self):
        self.seg, self.plans, self.chunks = chunk_for("সে বই পড়ছিল।")

    def parse(self, raw, dialogue=(), unresolved=()):
        return parse_director(raw, self.chunks[0], VOCAB, ["rafi"], list(dialogue), list(unresolved))

    def test_a_good_answer(self):
        tags, problems = self.parse(self.answer())
        self.assertEqual(problems, [])
        self.assertEqual((tags[0].location, tags[0].props, tags[0].characters), ("library", ["book"], [("rafi", "stand", "calm")]))

    def test_an_id_outside_the_list_is_a_problem_not_a_default(self):
        tags, problems = self.parse(self.answer(location="mars_base"))
        self.assertEqual(tags, [])
        self.assertTrue(any("mars_base" in p for p in problems), problems)

    def test_unknown_is_allowed_for_a_place(self):
        tags, problems = self.parse(self.answer(location="unknown", note="a bus ride"))
        self.assertEqual((problems, tags[0].location, tags[0].note), ([], "unknown", "a bus ride"))

    def test_a_character_the_card_does_not_have_is_refused(self):
        _, problems = self.parse(self.answer(characters=[{"id": "stranger", "pose": "stand", "expression": "calm"}]))
        self.assertTrue(any("stranger" in p for p in problems), problems)

    def test_broken_or_bengali_text_in_a_tag_is_refused(self):
        _, problems = self.parse(self.answer(title="নিwebtokenমম"))
        self.assertTrue(any("title" in p for p in problems), problems)

    def test_a_scene_missing_from_the_answer_is_a_problem(self):
        _, problems = parse_director(json.dumps({"scenes": []}), self.chunks[0], VOCAB, ["rafi"], [], [])
        self.assertTrue(any("s1" in p and "missing" in p for p in problems), problems)

    def test_the_schema_limits_every_id_to_the_lists(self):
        schema = director_schema(VOCAB, ["rafi"], ["s1"], ["b001"], ["b001"])
        scene = schema["properties"]["scenes"]["items"]["properties"]
        self.assertIn("unknown", scene["location"]["enum"])
        self.assertEqual(scene["characters"]["items"]["properties"]["id"]["enum"], ["rafi"])
        self.assertEqual(scene["uid"]["enum"], ["s1"])

    def test_the_prompt_carries_the_writers_fixed_values(self):
        fixed = {"s1": Fixed(location="library", time_of_day="afternoon")}
        messages = director_messages(parse_card(card(), SOURCE, VOCAB)[0], self.chunks[0], VOCAB, previous_summary=None,
                                     speaker_of={}, fixed=fixed, language=Language.BN)
        payload = json.loads(messages[1]["content"].split("\n", 1)[1])
        self.assertEqual(payload["scenes"][0]["fixed"], {"location": "library", "time_of_day": "afternoon"})
        self.assertEqual(payload["scenes"][0]["beats"][0]["text"], "সে বই পড়ছিল।")

    def test_what_the_writer_fixed_wins_over_the_model(self):
        tags = SceneTags(uid="s1", location="kitchen", characters=[("rafi", "stand", "calm")])
        hints = segment(clean_story("[জায়গা: লাইব্রেরি, জিনিস: ল্যাপটপ, ভঙ্গি: রাফি চিন্তা করছে]\nসে বসল।")).beats[0].hints
        fixed = resolve_hints(hints, VOCAB, [Named("rafi", "রাফি")])
        apply_fixed(tags, fixed)
        self.assertEqual((tags.location, tags.sources["location"], tags.props), ("library", "hint", ["laptop"]))
        self.assertEqual(tags.characters, [("rafi", "think_chin", "calm")])

    def test_a_hint_that_names_nothing_in_the_list_becomes_a_review_flag(self):
        hints = segment(clean_story("[জায়গা: মঙ্গল গ্রহ]\nসে হাসল।")).beats[0].hints
        fixed = resolve_hints(hints, VOCAB, [])
        self.assertIsNone(fixed.location)
        self.assertTrue(any(f.startswith("review:hint_place_not_in_list") for f in fixed.flags), fixed.flags)

    def test_safe_tags_guess_nothing_and_say_so(self):
        tags = safe_tags(self.plans[0], None, ["rafi"])
        self.assertEqual(tags.location, "unknown")
        self.assertIn("review:director_failed", tags.flags)

    def test_safe_tags_keep_the_place_of_the_scene_before(self):
        before = SceneTags(uid="s1", location="library", time_of_day="evening")
        tags = safe_tags(self.plans[0], before, [])
        self.assertEqual((tags.location, tags.sources["location"]), ("library", "inherited"))

    def test_calls_are_small(self):
        text = "\n\n".join(f"বাক্য {i}।" for i in range(30))
        _, _, chunks = chunk_for(text)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 3)
            self.assertLessEqual(sum(len(p.beats) for p in chunk), 5 + 4)  # a list can make one scene longer


if __name__ == "__main__":
    unittest.main()
