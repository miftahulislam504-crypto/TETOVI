"""Phase 10 end to end, with a scripted model: the story cannot change on the way, and a bad model is caught."""
import json
import pathlib
import re
import unittest

from app.llm.base import LLMAuthError, LLMInvalidOutputError, LLMRateLimitError, LLMResponseError
from app.schemas.story import Language
from app.story_engine.analyzer import AnalysisCancelled, StoryAnalysisError
from app.story_engine.clean import clean_story
from app.story_engine.gate import storyboard_problems
from app.story_engine.pipeline import StoryDirector
from app.story_engine.segmenter import segment
from app.story_engine.speakers import UNKNOWN_SPEAKER
from app.story_engine.textutil import compare_key, mixed_script_tokens
from story_v2_fakes import TaggingLLM, character

GOLDEN = pathlib.Path(__file__).parent / "fixtures" / "golden"
SCRIPT_CHARS = [character("rafi", "রাফি", "Rafi"), character("sir", "স্যার", "Sir", age_group="elder"),
                character("librarian", "গ্রন্থাগারিক", "Librarian")]
FOLK_CHARS = [character("mira", "মিরা", "Mira", gender="female", age_group="child", hair="braids", wardrobe="frock"),
              character("rahim", "রহিম", "Rahim", age_group="elder", hair="grey_short", wardrobe="lungi_shirt", role="boatman")]


def run(text, llm, **kw):
    return StoryDirector(llm, **kw).analyze(clean_story(text), Language.BN)


def spoken(story):
    narration = "".join(compare_key(s.narration) for s in story.scenes)
    dialogue = "".join(compare_key(l.text) for s in story.scenes for l in s.dialogue)
    return narration, dialogue


class WordsNeverChange(unittest.TestCase):
    """The storyboard's narration and dialogue are the writer's own words, whatever the model says."""

    def check(self, name, llm):
        text = (GOLDEN / name).read_text(encoding="utf-8")
        result = run(text, llm)
        beats = segment(clean_story(text)).beats
        narration, dialogue = spoken(result.story)
        self.assertEqual(narration, "".join(compare_key(b.text) for b in beats if not b.is_speech))
        self.assertEqual(dialogue, "".join(compare_key(b.text) for b in beats if b.is_speech))
        # And exactly, character for character, punctuation included (compare_key ignores punctuation).
        self.assertEqual(" ".join(s.narration for s in result.story.scenes if s.narration),
                         " ".join(b.text for b in beats if not b.is_speech))
        self.assertEqual([l.text for s in result.story.scenes for l in s.dialogue],
                         [b.text for b in beats if b.is_speech])
        return result

    def test_script_story(self):
        result = self.check("g1_dialogue_script.bn.txt", TaggingLLM(SCRIPT_CHARS, location="library", time_of_day="afternoon"))
        self.assertEqual(result.mode, "script")
        self.assertEqual(storyboard_problems(result.story, (GOLDEN / "g1_dialogue_script.bn.txt").read_text(encoding="utf-8")), [])
        self.assertEqual(result.warnings, ())

    def test_prose_story(self):
        result = self.check("g4_folk_prose.bn.txt", TaggingLLM(FOLK_CHARS, location="river_ghat", time_of_day="dawn"))
        self.assertEqual(result.mode, "prose")

    def test_a_model_that_writes_its_own_story_changes_nothing(self):
        """Even a model that answers with Bengali prose in every field cannot get it into the storyboard: such answers are refused."""
        def naughty(answer):
            for scene in answer["scenes"]:
                scene["title"] = "একটি নতুন গল্প"
            return answer
        llm = TaggingLLM(SCRIPT_CHARS, director=naughty)
        result = run((GOLDEN / "g1_dialogue_script.bn.txt").read_text(encoding="utf-8"), llm)
        self.assertTrue(all("নতুন গল্প" not in s.title for s in result.story.scenes))
        self.assertTrue(result.warnings)  # the refusal is reported


class StructureFromCode(unittest.TestCase):
    def test_a_long_story_is_not_two_scenes(self):
        text = "\n\n".join(f"এটি {i} নম্বর অনুচ্ছেদ। এখানে আরেকটি বাক্য আছে।" for i in range(28))
        result = run(text, TaggingLLM([character("a", "এটি", "It")]))
        self.assertGreaterEqual(result.scene_count, 14)
        self.assertGreaterEqual(result.scene_count, result.min_scenes)
        self.assertGreater(result.estimated_seconds, 60)

    def test_the_title_is_the_writers_heading_and_the_summary_is_english(self):
        result = run("### আমার নিজের শিরোনাম\n\nসে হাসল। সে গেল।", TaggingLLM([character("a", "সে", "He")], logline="He smiles and leaves."))
        self.assertEqual(result.story.title, "আমার নিজের শিরোনাম")
        self.assertEqual(result.story.summary, "He smiles and leaves.")

    def test_calls_are_few_and_small(self):
        llm = TaggingLLM(SCRIPT_CHARS, location="library")
        result = run((GOLDEN / "g1_dialogue_script.bn.txt").read_text(encoding="utf-8"), llm)
        self.assertEqual(result.attempts, len(llm.calls))
        self.assertLessEqual(len(llm.calls), 1 + result.scene_count)  # the card, then a few scenes per call
        self.assertLess(len(llm.calls), 1 + result.scene_count)
        self.assertEqual(llm.accepted, len(llm.calls))  # every good answer was accepted (and so cached)

    def test_the_model_is_never_shown_a_request_to_write_bengali(self):
        llm = TaggingLLM(SCRIPT_CHARS)
        run((GOLDEN / "g1_dialogue_script.bn.txt").read_text(encoding="utf-8"), llm)
        for messages in llm.calls:
            system = messages[0]["content"]
            self.assertIn("never", system.lower())
            self.assertIn("English", system)
            # the model is told to read Bengali, never to write it
            self.assertIsNone(re.search(r"(write|output|reply|answer)[^.\n]*in Bengali", system, re.IGNORECASE), system)


class SpeakersAndLooks(unittest.TestCase):
    def test_script_speakers_are_the_labels_and_the_narrator_has_no_dialogue(self):
        result = run((GOLDEN / "g1_dialogue_script.bn.txt").read_text(encoding="utf-8"), TaggingLLM(SCRIPT_CHARS))
        lines = [(l.character_id, l.text) for s in result.story.scenes for l in s.dialogue]
        self.assertEqual(lines[0][0], "rafi")
        self.assertEqual(lines[1][0], "sir")
        self.assertIn("librarian", [c for c, _ in lines])
        self.assertTrue(all(c != UNKNOWN_SPEAKER for c, _ in lines))

    def test_prose_speakers_come_from_the_tags_and_a_friend_is_a_character(self):
        text = "বন্ধু বলল, “তুই এত চিন্তা করিস কেন?”\n\nরাফি হেসে বলল, “ভাবি, কারণ ভাবতে ভালো লাগে।”"
        result = run(text, TaggingLLM([character("rafi", "রাফি", "Rafi"), character("friend", "বন্ধু", "Friend")]))
        self.assertEqual([l.character_id for s in result.story.scenes for l in s.dialogue], ["friend", "rafi"])
        self.assertEqual({c.id for c in result.story.characters}, {"rafi", "friend"})

    def test_a_line_nobody_can_place_is_asked_of_the_model_and_then_flagged_if_it_cannot_say(self):
        text = "“কে?”\n\nসে চুপ করে রইল।"
        def refuse(answer):
            for scene in answer["scenes"]:
                scene["speakers"] = []
            return answer
        result = run(text, TaggingLLM([character("rafi", "রাফি", "Rafi")], director=refuse))
        lines = [l for s in result.story.scenes for l in s.dialogue]
        self.assertEqual(lines[0].character_id, UNKNOWN_SPEAKER)
        self.assertTrue(any("no known speaker" in p for p in storyboard_problems(result.story, text)))

    def test_the_looks_come_from_the_closed_lists_and_pass_the_bible_check(self):
        result = run("মিরা হাসল।", TaggingLLM(FOLK_CHARS[:1]))
        mira = result.story.characters[0]
        self.assertEqual((mira.hair, mira.clothing), ("two black braids", "frock, a girl's dress"))
        self.assertEqual(mira.age_description, "child")
        self.assertEqual(storyboard_problems(result.story), [])


class WhenTheModelMisbehaves(unittest.TestCase):
    TEXT = "রাফি: হ্যালো।\nস্যার: এসো।\nরাফি: ঠিক আছে।\nস্যার: চলো।"
    CHARS = SCRIPT_CHARS[:2]

    def test_a_card_with_a_broken_word_is_asked_again_with_the_reason(self):
        good = TaggingLLM(self.CHARS).card()
        bad = json.loads(json.dumps(good, ensure_ascii=False))
        bad["characters"][0]["name_bn"] = "রাফিwebtokenমম"
        llm = TaggingLLM(self.CHARS, scripted=[json.dumps(bad, ensure_ascii=False)])
        result = run(self.TEXT, llm)
        self.assertEqual(result.warnings, ())
        retry = llm.calls[1]
        self.assertIn("rejected", retry[-1]["content"])
        self.assertIn("webtoken", retry[-1]["content"])

    def test_a_looping_answer_is_refused(self):
        loop = " ".join(["তার মানুষগুলোর প্রতি ভাবে"] * 6)
        bad = TaggingLLM(self.CHARS).card()
        bad["logline"] = loop
        llm = TaggingLLM(self.CHARS, scripted=[json.dumps(bad, ensure_ascii=False)])
        run(self.TEXT, llm)
        self.assertIn("Bengali letters", llm.calls[1][-1]["content"])  # a Bengali logline is refused before the loop is

    def test_only_the_failing_call_is_asked_again(self):
        text = (GOLDEN / "g1_dialogue_script.bn.txt").read_text(encoding="utf-8")
        probe = TaggingLLM(SCRIPT_CHARS)
        run(text, probe)
        clean_calls = len(probe.calls)
        llm = TaggingLLM(SCRIPT_CHARS, location="library", scripted=[json.dumps(TaggingLLM(SCRIPT_CHARS).card(), ensure_ascii=False), "not json"])
        run(text, llm)
        self.assertEqual(len(llm.calls), clean_calls + 1)

    def test_a_scene_that_fails_every_time_gets_safe_tags_a_flag_and_a_warning(self):
        text = "\n".join(l for l in (GOLDEN / "g1_dialogue_script.bn.txt").read_text(encoding="utf-8").splitlines()
                         if not l.startswith("["))   # without the writer's place hints, which would answer for the model
        card = json.dumps(TaggingLLM(SCRIPT_CHARS).card(), ensure_ascii=False)
        llm = TaggingLLM(SCRIPT_CHARS, location="library", scripted=[card, "oops", "oops", "oops"])
        result = run(text, llm, max_retries=2)
        first = result.story.scenes[0]
        self.assertIn("review:director_failed", first.direction.flags)
        self.assertEqual(first.direction.location, "unknown")
        self.assertTrue(any("could not tag" in w for w in result.warnings))
        self.assertTrue(any("place of this scene is not known" in p for p in storyboard_problems(result.story, text)))
        # the writer's words are still all there
        beats = segment(clean_story(text)).beats
        self.assertEqual(spoken(result.story)[1], "".join(compare_key(b.text) for b in beats if b.is_speech))

    def test_a_card_that_never_passes_falls_back_to_the_names_found_in_the_text(self):
        llm = TaggingLLM(self.CHARS, scripted=["x", "x", "x"])
        result = run(self.TEXT, llm, max_retries=2)
        self.assertEqual([c.name for c in result.story.characters], ["রাফি", "স্যার"])
        self.assertTrue(any("could not list the characters" in w for w in result.warnings))
        self.assertTrue(any("missing" in p for p in storyboard_problems(result.story)))  # the look must be filled in by hand

    def test_a_wrong_key_or_a_limit_is_not_retried_or_hidden(self):
        class Refusing(TaggingLLM):
            def __init__(self, error):
                super().__init__(SCRIPT_CHARS)
                self.error = error

            def chat_json(self, messages, json_schema=None):
                self.calls.append(messages)
                raise self.error

        for error in (LLMAuthError("key"), LLMRateLimitError("limit", retry_after=3600)):
            llm = Refusing(error)
            with self.assertRaises(type(error)):
                run(self.TEXT, llm)
            self.assertEqual(len(llm.calls), 1)

    def test_a_service_that_keeps_failing_stops_the_job_it_does_not_build_a_storyboard_from_nothing(self):
        class Broken(TaggingLLM):
            def chat_json(self, messages, json_schema=None):
                self.calls.append(messages)
                raise LLMResponseError("HTTP 500")

        llm = Broken(self.CHARS)
        with self.assertRaises(LLMResponseError):
            run(self.TEXT, llm, max_retries=1)
        self.assertEqual(len(llm.calls), 2)  # tried again once, then said so

    def test_a_model_that_cannot_make_valid_json_is_a_bad_answer_not_a_dead_service(self):
        class Fussy(TaggingLLM):
            def chat_json(self, messages, json_schema=None):
                self.calls.append(messages)
                raise LLMInvalidOutputError("json_validate_failed")

        result = run(self.TEXT, Fussy(self.CHARS), max_retries=1)   # falls back, with warnings
        self.assertTrue(result.warnings)
        self.assertIn("review:director_failed", result.story.scenes[0].direction.flags)

    def test_cancel_stops_before_the_next_call(self):
        llm = TaggingLLM(SCRIPT_CHARS)
        asked = {"n": 0}

        def stop():
            asked["n"] += 1
            return asked["n"] > 2

        with self.assertRaises(AnalysisCancelled):
            StoryDirector(llm).analyze(clean_story((GOLDEN / "g1_dialogue_script.bn.txt").read_text(encoding="utf-8")),
                                       Language.BN, should_cancel=stop)

    def test_no_text_is_a_clear_error(self):
        with self.assertRaises(StoryAnalysisError):
            run("   ", TaggingLLM(SCRIPT_CHARS))

    def test_a_story_that_is_too_long_for_60_scenes_says_so(self):
        text = "\n\n".join(f"এটি {i} নম্বর অনুচ্ছেদ। এখানে আরেকটি বাক্য আছে। আর একটি বড় বাক্য এখানে।" * 4 for i in range(400))
        with self.assertRaises(StoryAnalysisError) as ctx:
            run(text, TaggingLLM(SCRIPT_CHARS))
        self.assertIn("Split it", str(ctx.exception))


class HintsBeatTheModel(unittest.TestCase):
    def test_the_place_and_time_the_writer_wrote_hold_until_changed(self):
        text = ("[জায়গা: লাইব্রেরি, সময়: বিকেল]\nরাফি: হ্যালো।\nস্যার: এসো।\nরাফি: ঠিক।\nস্যার: চলো।\n"
                "[জায়গা: ক্যাম্পাস, সময়: সন্ধ্যা]\nরাফি: কেমন?\nস্যার: ভালো।\nরাফি: আচ্ছা।\nস্যার: যাই।")
        result = run(text, TaggingLLM(SCRIPT_CHARS[:2], location="kitchen", time_of_day="night"))
        places = [(s.direction.location, s.time_of_day, s.direction.sources["location"]) for s in result.story.scenes]
        self.assertEqual(places[0], ("library", "afternoon", "hint"))
        self.assertEqual(places[-1], ("university_campus", "evening", "hint"))
        self.assertNotIn("kitchen", [p[0] for p in places])

    def test_a_place_that_is_not_in_the_list_is_shown_not_replaced(self):
        text = "[জায়গা: মঙ্গল গ্রহ]\nরাফি: হ্যালো।\nস্যার: এসো।\nরাফি: ঠিক।\nস্যার: চলো।"
        result = run(text, TaggingLLM(SCRIPT_CHARS[:2], location="library"))
        flags = result.story.scenes[0].direction.flags
        self.assertTrue(any(f.startswith("review:hint_place_not_in_list") for f in flags), flags)


class TheOldProblems(unittest.TestCase):
    """The faults seen in the screenshots cannot come back with a model of any size."""

    def test_no_broken_word_and_no_repeated_sentence_reach_the_storyboard(self):
        text = (GOLDEN / "g4_folk_prose.bn.txt").read_text(encoding="utf-8")
        result = run(text, TaggingLLM(FOLK_CHARS, location="river_ghat"))
        everything = " ".join([result.story.title, result.story.summary] + [s.narration for s in result.story.scenes]
                              + [l.text for s in result.story.scenes for l in s.dialogue])
        self.assertEqual(mixed_script_tokens(everything), [])
        sentences = [compare_key(x) for x in everything.replace("।", "।\n").splitlines() if x.strip()]
        beats = segment(clean_story(text)).beats
        self.assertLessEqual(len(sentences), len(beats) + 12)

    def test_the_story_is_not_squeezed_into_a_few_scenes(self):
        text = (GOLDEN / "g4_folk_prose.bn.txt").read_text(encoding="utf-8")
        result = run(text, TaggingLLM(FOLK_CHARS))
        self.assertGreaterEqual(result.scene_count, result.min_scenes)
        self.assertGreater(result.scene_count, 5)


if __name__ == "__main__":
    unittest.main()
