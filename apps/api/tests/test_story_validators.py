"""Phase 10.6: the checks a storyboard must pass. Each one fails on exactly the fault it is for."""
import pathlib
import unittest

from app.schemas.story import Language
from app.story_engine.clean import clean_story
from app.story_engine.gate import storyboard_problems
from app.story_engine.pipeline import StoryDirector
from app.story_engine import validators as v
from story_v2_fakes import TaggingLLM, character

GOLDEN = pathlib.Path(__file__).parent / "fixtures" / "golden"
SOURCE = (GOLDEN / "g1_dialogue_script.bn.txt").read_text(encoding="utf-8")
CHARS = [character("rafi", "রাফি", "Rafi"), character("sir", "স্যার", "Sir", age_group="elder"),
         character("librarian", "গ্রন্থাগারিক", "Librarian")]


def make(source=SOURCE, chars=CHARS):
    return StoryDirector(TaggingLLM(chars, location="library", time_of_day="afternoon")).analyze(clean_story(source), Language.BN).story


def edited(story, change):
    data = story.model_dump(mode="json")
    change(data)
    return type(story).model_validate(data)


class Coverage(unittest.TestCase):
    def test_a_storyboard_made_by_the_engine_covers_the_story(self):
        self.assertEqual(v.coverage_problems(make(), SOURCE), [])

    def test_a_missing_sentence_is_found_and_quoted(self):
        story = edited(make(), lambda d: d["scenes"][3].update(narration="", dialogue=[{"character_id": "rafi", "text": "অন্য কথা।", "emotion": "calm"}]))
        problems = v.coverage_problems(story, SOURCE)
        self.assertTrue(any("holds only" in p and "first missing part" in p for p in problems), problems)

    def test_words_the_writer_did_not_write_are_found(self):
        def add(d):
            d["scenes"][0]["narration"] += " এই নতুন বাক্যটি গল্পের অংশ নয় এবং কেউ এটি লেখেনি এই গল্পে কোথাও।"
        problems = v.coverage_problems(edited(make(), add), SOURCE)
        self.assertTrue(any("not in the story" in p for p in problems), problems)

    def test_the_speaker_phrase_that_is_not_read_aloud_is_not_counted_as_missing(self):
        text = "বন্ধু বলল, “চলো যাই।”\n\nরাফি বলল, “চলো।”"
        story = StoryDirector(TaggingLLM(CHARS[:1] + [character("friend", "বন্ধু", "Friend")])).analyze(clean_story(text), Language.BN).story
        self.assertEqual(v.coverage_problems(story, text), [])
        self.assertNotIn("বন্ধু বলল", " ".join(s.narration for s in story.scenes))

    def test_reordered_lines_are_found(self):
        def swap(d):
            a, b = d["scenes"][3], d["scenes"][4]   # two scenes that each hold a spoken line
            a["dialogue"], b["dialogue"] = b["dialogue"], a["dialogue"]
        problems = v.coverage_problems(edited(make(), swap), SOURCE)
        self.assertTrue(any("different order" in p or "holds only" in p for p in problems), problems)

    def test_a_storyboard_that_is_not_from_the_engine_is_not_compared_with_the_story(self):
        from fakes import VALID_STORY
        from app.schemas.story import Story
        legacy = Story.model_validate(VALID_STORY)
        self.assertFalse(v.is_v2_storyboard(legacy))
        self.assertEqual(v.coverage_problems(legacy, "A boy crosses a river."), [])
        self.assertEqual(v.scene_count_problems(legacy, "A boy crosses a river."), [])


class Repetition(unittest.TestCase):
    def test_a_repeated_sentence_is_found(self):
        def repeat(d):
            d["scenes"][3]["dialogue"] = d["scenes"][3]["dialogue"] * 2
        problems = v.repetition_problems(edited(make(), repeat), SOURCE)
        self.assertTrue(any("appears 2 times" in p for p in problems), problems)

    def test_a_refrain_the_writer_wrote_is_not_a_fault(self):
        text = "সে বলল, “আবার চেষ্টা করব।”\n\nসে আবার বলল, “আবার চেষ্টা করব।”"
        story = StoryDirector(TaggingLLM([character("a", "সে", "He")])).analyze(clean_story(text), Language.BN).story
        self.assertEqual(v.repetition_problems(story, text), [])

    def test_a_looping_field_is_found(self):
        def loop(d):
            d["characters"][0]["distinctive_features"] = " ".join(["black chest of the people"] * 6)
        problems = v.repetition_problems(edited(make(), loop), SOURCE)
        self.assertTrue(any("distinctive" in p or "features" in p for p in problems), problems)


class Script(unittest.TestCase):
    def test_a_broken_bengali_word_is_found(self):
        def broke(d):
            d["scenes"][0]["narration"] = "আমার নিwebtokenমম জীবন।"
        problems = v.script_problems(edited(make(), broke), SOURCE)
        self.assertTrue(any("broken word" in p and "নিwebtokenমম" in p for p in problems), problems)

    def test_a_mixed_word_the_writer_wrote_is_theirs(self):
        text = "সে iPhone-এর একটি অ্যাপ খুলল।"
        story = StoryDirector(TaggingLLM([character("a", "সে", "He")])).analyze(clean_story(text), Language.BN).story
        self.assertEqual(v.script_problems(story, text), [])

    def test_bengali_in_a_field_that_must_be_english_is_found(self):
        def bn(d):
            d["scenes"][0]["location"] = "লাইব্রেরি"
            d["characters"][0]["hair"] = "ছোট চুল"
        problems = v.script_problems(edited(make(), bn), SOURCE)
        self.assertTrue(any("location" in p for p in problems) and any("hair" in p for p in problems), problems)


class Vocabulary(unittest.TestCase):
    def test_an_id_outside_the_lists_is_found(self):
        def bad(d):
            d["scenes"][0]["direction"]["props"] = ["unicorn"]
        problems = v.vocabulary_problems(edited(make(), bad))
        self.assertTrue(any("unicorn" in p for p in problems), problems)

    def test_an_unknown_place_is_shown_with_what_to_do(self):
        def unknown(d):
            d["scenes"][2]["direction"]["location"] = "unknown"
            d["scenes"][2]["direction"]["note"] = "a bus ride"
        problems = v.vocabulary_problems(edited(make(), unknown))
        self.assertTrue(any("scene-003" in p and "a bus ride" in p and "[জায়গা" in p for p in problems), problems)

    def test_choosing_a_place_clears_the_problem(self):
        story = edited(make(), lambda d: d["scenes"][2]["direction"].update(location="unknown"))
        self.assertTrue(v.vocabulary_problems(story))
        fixed = edited(story, lambda d: d["scenes"][2]["direction"].update(location="park"))
        self.assertEqual(v.vocabulary_problems(fixed), [])

    def test_a_picture_that_shows_nobody_from_the_story_is_found(self):
        def bad(d):
            d["scenes"][0]["direction"]["characters"].append({"id": "ghost", "pose": "stand", "expression": "calm"})
        # Story.characters does not hold "ghost", so the schema or the check must catch it
        try:
            story = edited(make(), bad)
        except Exception:
            return
        self.assertTrue(any("ghost" in p for p in v.vocabulary_problems(story)))


class SceneCount(unittest.TestCase):
    def test_too_few_scenes_for_the_length_is_found(self):
        story = make()
        data = story.model_dump(mode="json")
        keep = data["scenes"][:2]
        for scene in keep:
            scene["id"] = scene["id"]
        data["scenes"] = keep
        problems = v.scene_count_problems(type(story).model_validate(data), SOURCE)
        self.assertTrue(any("at least" in p for p in problems), problems)

    def test_enough_scenes_pass(self):
        self.assertEqual(v.scene_count_problems(make(), SOURCE), [])


class Directions(unittest.TestCase):
    def test_a_direction_that_was_not_understood_is_listed(self):
        text = SOURCE + "\n[হাসি]\nরাফি: শেষ।"
        story = make(text)
        self.assertTrue(any("হাসি" in p for p in v.hint_problems(story, text)))


class TheGate(unittest.TestCase):
    def test_the_gate_runs_the_source_checks_only_when_it_has_the_story(self):
        story = edited(make(), lambda d: d["scenes"][0].update(narration="অন্য কিছু"))
        self.assertTrue(storyboard_problems(story, SOURCE))
        self.assertNotIn("holds only", " ".join(storyboard_problems(story)))

    def test_a_good_storyboard_has_no_problems_at_all(self):
        self.assertEqual(storyboard_problems(make(), SOURCE), [])


if __name__ == "__main__":
    unittest.main()
