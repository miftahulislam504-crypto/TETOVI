"""Phase 10.1 and 10.2: the story is cut into beats and speakers are found by code, with the writer's words intact."""
import unittest

from app.story_engine.clean import clean_story
from app.story_engine.segmenter import MODE_PROSE, MODE_SCRIPT, match_tag, segment, spoken_text
from app.story_engine.textutil import compare_key, split_sentences


def beats(text, **kw):
    return segment(clean_story(text), **kw)


def view(result):
    return [(b.kind, b.text) for b in result.beats]


class SentenceTests(unittest.TestCase):
    def test_bengali_and_english_sentences_keep_their_marks(self):
        self.assertEqual([s for s, _, _ in split_sentences("রাত ২টা। শহর নীরব? হ্যাঁ!")], ["রাত ২টা।", "শহর নীরব?", "হ্যাঁ!"])

    def test_a_decimal_and_an_initial_do_not_end_a_sentence(self):
        self.assertEqual(len(split_sentences("It costs 3.5 taka. A. Rahman came.")), 2)

    def test_a_closing_quote_stays_with_its_sentence(self):
        self.assertEqual([s for s, _, _ in split_sentences('সে বলল, "না।" তারপর গেল।')], ['সে বলল, "না।"', "তারপর গেল।"])


class ProseTests(unittest.TestCase):
    def test_each_sentence_is_a_beat_in_the_writers_order_and_words(self):
        result = beats("রাত ২টা। শহর নীরব।\n\nমাথায় হাজারো চিন্তা।")
        self.assertEqual(view(result), [("narration", "রাত ২টা।"), ("narration", "শহর নীরব।"), ("narration", "মাথায় হাজারো চিন্তা।")])
        self.assertEqual([b.paragraph for b in result.beats], [0, 0, 1])
        self.assertEqual(result.mode, MODE_PROSE)

    def test_a_list_of_short_lines_is_one_cluster(self):
        result = beats("ভূমিকা।\n\nমানুষ কী বলবে?\nসমাজ কী ভাববে?\nপরিবার?\nঅন্যরা?")
        lines = [b for b in result.beats if b.paragraph == 1]
        self.assertEqual(len(lines), 4)
        self.assertEqual({b.cluster for b in lines}, {1})
        self.assertIsNone(result.beats[0].cluster)

    def test_a_dash_line_is_speech_and_its_tag_is_kept_out_of_the_sound(self):
        result = beats("— তুই এত চিন্তা করিস কেন? বন্ধু বলল।")
        self.assertEqual(view(result), [("dialogue", "তুই এত চিন্তা করিস কেন?")])
        self.assertEqual(result.beats[0].speaker_tokens, ("বন্ধু",))
        self.assertEqual([d.text for d in result.dropped], ["বন্ধু বলল।"])

    def test_a_tag_on_its_own_line_before_the_speech(self):
        result = beats("রাফি কিছুক্ষণ চুপ থেকে বলল,\n— ভুল হলে শিখব।")
        self.assertEqual(view(result), [("dialogue", "ভুল হলে শিখব।")])
        self.assertEqual(result.beats[0].speaker_tokens[0], "রাফি")
        self.assertIn("চুপ থেকে", result.beats[0].tag_text)

    def test_a_line_that_ends_in_a_tag_leads_into_the_speech_on_the_next_line(self):
        result = beats("ঘাটে বসে ছিল ছোট্ট মিরা। সে মাঝির দিকে তাকিয়ে বলল,\n— দাদু, আজ কি ওপারে যাবেন?")
        self.assertEqual(view(result), [("narration", "ঘাটে বসে ছিল ছোট্ট মিরা।"), ("dialogue", "দাদু, আজ কি ওপারে যাবেন?")])
        self.assertEqual(result.beats[1].speaker_tokens[0], "সে")      # a pronoun: the speaker is worked out later
        self.assertEqual([d.text for d in result.dropped], ["সে মাঝির দিকে তাকিয়ে বলল,"])

    def test_the_verb_can_come_first(self):
        result = beats("— কেমন আছ? — জিজ্ঞেস করল রহিম।")
        self.assertEqual(result.beats[0].speaker_tokens, ("রহিম",))

    def test_quoted_speech_with_a_tag_before_it(self):
        result = beats("বন্ধু বলল, “তুই এত চিন্তা করিস কেন?”")
        self.assertEqual(view(result), [("dialogue", "তুই এত চিন্তা করিস কেন?")])
        self.assertEqual(result.beats[0].speaker_tokens, ("বন্ধু",))

    def test_narration_around_the_speech_stays_narration(self):
        result = beats("রাফি জানালা খুলে বলল, “ভোর হয়েছে।” তারপর সে হাসল।")
        self.assertEqual([b.kind for b in result.beats], ["dialogue", "narration"])
        self.assertEqual(result.beats[1].text, "তারপর সে হাসল।")

    def test_one_speech_split_by_a_tag_goes_to_one_speaker(self):
        result = beats("“আসব?” বলল সে। “না,” বলল মা, “এখন নয়।”")
        self.assertEqual([(b.text, b.speaker_tokens) for b in result.beats],
                         [("আসব?", ("সে",)), ("না,", ("মা",)), ("এখন নয়।", ("মা",))])

    def test_a_quoted_title_inside_narration_is_not_speech(self):
        result = beats('সে "My Life, My Rules"-এর মানে বুঝল।')
        self.assertEqual(view(result), [("narration", 'সে "My Life, My Rules"-এর মানে বুঝল।')])

    def test_a_sentence_that_only_ends_in_a_speech_verb_is_narration(self):
        self.assertEqual(view(beats("সবাই একই কথা বলল।")), [("narration", "সবাই একই কথা বলল।")])

    def test_english_tags(self):
        result = beats('He said, "Hello there." She asked, "Why now?"')
        self.assertEqual([(b.text, b.speaker_tokens) for b in result.beats], [("Hello there.", ("He",)), ("Why now?", ("She",))])

    def test_keeping_the_tags_reads_them_as_narration(self):
        result = beats("বন্ধু বলল, “চলো।”", drop_speaker_tags=False)
        self.assertEqual(view(result), [("narration", "বন্ধু বলল,"), ("dialogue", "চলো।")])
        self.assertEqual(result.dropped, [])

    def test_a_very_long_speech_is_cut_at_sentence_ends(self):
        speech = " ".join(f"এটি বাক্য নম্বর {i} এবং এটি একটু লম্বা একটি কথা।" for i in range(40))
        result = beats(f"— {speech} বন্ধু বলল।")
        self.assertGreater(len(result.beats), 1)
        self.assertTrue(all(len(b.text) <= 600 for b in result.beats))
        self.assertEqual(compare_key(" ".join(b.text for b in result.beats)), compare_key(speech))

    def test_match_tag_needs_the_whole_text_to_be_the_tag(self):
        self.assertIsNotNone(match_tag("বন্ধু বলল,"))
        self.assertIsNone(match_tag("বন্ধু আজ সকালে স্কুলে গিয়ে সবাইকে ডেকে বলল"))
        self.assertIsNone(match_tag("সে চলে গেল।"))


class ScriptTests(unittest.TestCase):
    SCRIPT = ("রাফি: স্যার, একটা প্রশ্ন করতে পারি?\nস্যার: অবশ্যই।\nজানালার বাইরে বৃষ্টি পড়ছে।\n"
              "রাফি: ধন্যবাদ।\nনারেটর: তারা হাঁটতে লাগল।")

    def test_names_make_script_mode_and_unlabelled_lines_are_the_narrator(self):
        result = beats(self.SCRIPT)
        self.assertEqual(result.mode, MODE_SCRIPT)
        self.assertEqual(result.speakers, ("রাফি", "স্যার"))
        self.assertEqual([(b.kind, b.speaker, b.text) for b in result.beats], [
            ("dialogue", "রাফি", "স্যার, একটা প্রশ্ন করতে পারি?"), ("dialogue", "স্যার", "অবশ্যই।"),
            ("narration", None, "জানালার বাইরে বৃষ্টি পড়ছে।"), ("dialogue", "রাফি", "ধন্যবাদ।"),
            ("narration", None, "তারা হাঁটতে লাগল।")])
        self.assertTrue(result.beats[-1].narrator_label)

    def test_one_colon_in_prose_is_not_script_mode(self):
        self.assertEqual(beats("সে বলল: চলো যাই। তারা গেল।").mode, MODE_PROSE)

    def test_a_clock_time_is_not_a_speaker(self):
        text = "রাত ২:৩০ বাজে। রাফি: হ্যাঁ।\nস্যার: না।\nরাফি: আচ্ছা।\nস্যার: ঠিক।"
        self.assertNotIn("রাত ২", beats(text).speakers)


class HintTests(unittest.TestCase):
    def test_hints_are_not_spoken_and_attach_to_the_next_line(self):
        result = beats("[জায়গা: লাইব্রেরি, সময়: বিকেল]\nরাফি: হ্যালো।\nস্যার: এসো। [ভঙ্গি: স্যার হাসছে]\nরাফি: ধন্যবাদ।\nস্যার: আচ্ছা।")
        self.assertEqual([b.text for b in result.beats], ["হ্যালো।", "এসো।", "ধন্যবাদ।", "আচ্ছা।"])
        self.assertEqual([h.key for h in result.beats[0].hints], ["location", "time"])
        self.assertEqual([h.key for h in result.beats[1].hints], ["pose"])
        self.assertNotIn("[", spoken_text(result))

    def test_an_unknown_direction_is_kept_as_a_problem_not_dropped(self):
        result = beats("রাফি: হ্যালো। [হাসি]\nস্যার: এসো।\nরাফি: ঠিক।\nস্যার: আচ্ছা।")
        self.assertEqual(len(result.hint_problems()), 1)
        self.assertIn("হাসি", result.hint_problems()[0])

    def test_a_direction_with_nothing_after_it_is_reported(self):
        result = beats("সে হাসল।\n\n[জায়গা: পার্ক]")
        self.assertEqual(len(result.stray_hints), 1)
        self.assertTrue(result.hint_problems())

    def test_the_text_is_unicode_normalised_but_not_otherwise_changed(self):
        result = beats("সে  হাসল।")  # a double space is tidied by the cleaner, the words stay
        self.assertEqual(result.beats[0].text, "সে হাসল।")


if __name__ == "__main__":
    unittest.main()
