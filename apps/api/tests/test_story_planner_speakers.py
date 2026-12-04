"""Phase 10.5 and 10.2: scenes are packed by code; speakers are found by code before any model is asked."""
import unittest

from app.story_engine.clean import clean_story
from app.story_engine.planner import MAX_SCENES, plan_scenes, scene_floor, total_seconds
from app.story_engine.segmenter import segment
from app.story_engine.speakers import Named, match_label, match_tokens, resolve_speakers

STORY = "\n\n".join([
    "রাত ২টা। শহর নীরব। মাথায় হাজারো চিন্তা।",
    "জানালার পাশে বসে সে আকাশের দিকে তাকিয়ে ভাবছিল, জীবনে সে আসলে কী চায়?",
    "মানুষ কী বলবে?\nসমাজ কী ভাববে?\nপরিবার?\nঅন্যরা?",
    "সবাই গড়তে চেয়েছে, কিন্তু কেউ জানতে চায়নি সে আসলে কী হতে চায়।",
    "বন্ধু বলল, “তুই এত চিন্তা করিস কেন?”",
    "রাফি হেসে বলল, “সবাই একই পথে হাঁটলে নতুন রাস্তা কে বানাবে?”",
])


def plans_for(text, **kw):
    result = segment(clean_story(text))
    return result, plan_scenes(result.beats, "bn", **kw)


class PlannerTests(unittest.TestCase):
    def test_every_beat_is_in_exactly_one_scene_in_order(self):
        result, plans = plans_for(STORY)
        flat = [b.uid for p in plans for b in p.beats]
        self.assertEqual(flat, [b.uid for b in result.beats])
        self.assertEqual([p.index for p in plans], list(range(1, len(plans) + 1)))

    def test_a_list_is_never_split(self):
        _, plans = plans_for(STORY)
        holder = [p for p in plans if any(b.cluster is not None for b in p.beats)]
        self.assertEqual(len(holder), 1)
        self.assertEqual(len([b for b in holder[0].beats if b.cluster is not None]), 4)

    def test_scenes_are_short_and_there_are_enough_of_them(self):
        result, plans = plans_for(STORY)
        seconds = total_seconds(result.beats, "bn")
        self.assertGreaterEqual(len(plans), min(len(result.beats), -(-int(seconds) // 6)) - 1)
        self.assertTrue(all(p.seconds <= 9 for p in plans if not any(b.cluster is not None for b in p.beats)))

    def test_a_28_paragraph_story_is_not_two_scenes(self):
        text = "\n\n".join(f"এটি {i} নম্বর অনুচ্ছেদ। এখানে আরেকটি বাক্য আছে।" for i in range(28))
        result, plans = plans_for(text)
        self.assertGreaterEqual(len(plans), 14)
        self.assertGreaterEqual(len(plans), scene_floor(total_seconds(result.beats, "bn"), len(result.beats)))

    def test_narration_is_never_put_after_dialogue_in_one_scene(self):
        text = "— চলো। বন্ধু বলল।\nসে উঠে দাঁড়াল।\n— কোথায়? রাফি জিজ্ঞেস করল।"
        _, plans = plans_for(text)
        for plan in plans:
            kinds = [b.is_speech for b in plan.beats]
            self.assertEqual(kinds, sorted(kinds), plan.beat_uids)  # narration (False) first, then speech (True)

    def test_a_place_hint_starts_a_new_scene(self):
        text = "সে হাসল। সে হাঁটল।\n[জায়গা: পার্ক]\nসে গাছের নিচে বসল।"
        _, plans = plans_for(text)
        self.assertEqual(plans[-1].beats[0].text, "সে গাছের নিচে বসল।")
        self.assertEqual([h.key for h in plans[-1].hints], ["location"])

    def test_a_very_long_story_stays_inside_the_schema_limit(self):
        text = "\n\n".join(f"এটি {i} নম্বর অনুচ্ছেদ। এখানে আরেকটি বাক্য আছে। আর একটি।" for i in range(200))
        _, plans = plans_for(text)
        self.assertLessEqual(len(plans), MAX_SCENES)

    def test_the_floor_never_asks_for_more_scenes_than_there_are_beats(self):
        self.assertEqual(scene_floor(500, 3), 3)
        self.assertEqual(scene_floor(0, 0), 0)
        self.assertEqual(scene_floor(25, 40), 3)

    def test_no_beats_no_scenes(self):
        self.assertEqual(plan_scenes([], "bn"), [])


class SpeakerTests(unittest.TestCase):
    CHARS = [Named("rafi", "রাফি", "Rafi"), Named("friend", "বন্ধু", "Friend")]

    def test_a_name_with_a_suffix_is_the_same_person(self):
        self.assertEqual(match_tokens(["রাফির"], self.CHARS), "rafi")
        self.assertEqual(match_label("রাফি", self.CHARS), "rafi")
        self.assertIsNone(match_tokens(["সে"], self.CHARS))

    def test_the_first_named_word_in_the_tag_wins(self):
        self.assertEqual(match_tokens(["রাফি", "কিছুক্ষণ", "চুপ", "থেকে"], self.CHARS), "rafi")

    def test_tagged_lines_and_two_people_taking_turns(self):
        text = "বন্ধু বলল, “তুই এত চিন্তা করিস কেন?”\n\n“আমি ভাবছি,” রাফি বলল।\n\n“কী নিয়ে?”\n\n“জীবন নিয়ে।”"
        result = segment(clean_story(text))
        found = resolve_speakers(result, self.CHARS)
        speakers = [found[b.uid] for b in result.beats if b.is_speech]
        self.assertEqual([r.character_id for r in speakers], ["friend", "rafi", "friend", "rafi"])
        self.assertEqual([r.source for r in speakers], ["tag", "tag", "alternation", "alternation"])

    def test_a_line_nobody_can_place_stays_unresolved(self):
        result = segment(clean_story("“কে?”"))
        found = resolve_speakers(result, self.CHARS)
        self.assertIsNone(found[result.beats[0].uid].character_id)
        self.assertEqual(found[result.beats[0].uid].source, "none")

    def test_script_labels(self):
        result = segment(clean_story("রাফি: হ্যালো।\nবন্ধু: হাই।\nরাফি: কেমন আছ?\nবন্ধু: ভালো।"))
        found = resolve_speakers(result, self.CHARS)
        self.assertEqual([found[b.uid].character_id for b in result.beats], ["rafi", "friend", "rafi", "friend"])
        self.assertEqual({found[b.uid].source for b in result.beats}, {"label"})


if __name__ == "__main__":
    unittest.main()
