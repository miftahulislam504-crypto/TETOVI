"""Phase 9.4: formatting marks are removed from a pasted story, and nothing else is touched."""
import re
import unittest

from app.story_engine.clean import clean_story, estimate_spoken_seconds, story_stats

PASTED = """### My Life, My Rules

রাত ২টা। শহর নীরব, কিন্তু রাফির মাথায় হাজারো চিন্তা।

জানালার পাশে বসে সে ভাবছিল:

* মানুষ কী বলবে?
* সমাজ কী ভাববে?
* **পরিবার** কী মনে করবে?

— তুই এত চিন্তা করিস কেন? বন্ধু বলল।
— সবাই একই পথে হাঁটলে নতুন রাস্তা কে বানাবে? রাফি হেসে উত্তর দিল।
"""


def words(text):
    return re.findall(r"\w+", text)


class CleanStoryTests(unittest.TestCase):
    def test_the_heading_becomes_the_title_and_leaves_the_story(self):
        story = clean_story(PASTED)
        self.assertEqual(story.title, "My Life, My Rules")
        self.assertNotIn("My Life", story.text)
        self.assertTrue(story.text.startswith("রাত ২টা।"))

    def test_list_marks_and_bold_marks_go_but_the_words_and_lines_stay(self):
        story = clean_story(PASTED)
        for line in ("মানুষ কী বলবে?", "সমাজ কী ভাববে?", "পরিবার কী মনে করবে?"):
            self.assertIn(line, story.text.split("\n"))
        self.assertNotIn("*", story.text)
        self.assertNotIn("#", story.text)

    def test_dialogue_dashes_are_kept(self):
        story = clean_story(PASTED)
        dashed = [line for line in story.text.split("\n") if line.startswith("—")]
        self.assertEqual(len(dashed), 2)

    def test_a_hyphen_dialogue_line_is_not_taken_for_a_list_bullet(self):
        story = clean_story("- Where are you going?\n- Home.")
        self.assertEqual(story.text, "- Where are you going?\n- Home.")

    def test_no_word_is_changed_merged_or_reordered(self):
        story = clean_story(PASTED)
        original = [w for w in words(PASTED) if w != "My" and w not in ("Life", "Rules")]
        self.assertEqual(words(story.text), original)

    def test_paragraphs_are_split_on_blank_lines_and_the_list_stays_one_paragraph(self):
        story = clean_story(PASTED)
        self.assertEqual(len(story.paragraphs), 4)
        self.assertEqual(story.paragraphs[2].count("\n"), 2)  # three list lines
        self.assertEqual(story.text, "\n\n".join(story.paragraphs))

    def test_extra_blank_lines_collapse_to_one(self):
        story = clean_story("এক।\n\n\n\n\nদুই।\n   \n\nতিন।")
        self.assertEqual(story.text, "এক।\n\nদুই।\n\nতিন।")

    def test_a_short_plain_line_under_the_heading_is_a_second_title(self):
        story = clean_story("### My Life, My Rules\nআমার জীবন, আমার নিয়ম\n\nরাত ২টা।")
        self.assertEqual(story.title, "My Life, My Rules")
        self.assertEqual(story.text, "রাত ২টা।")

    def test_a_story_that_does_not_start_with_a_heading_has_no_title_and_loses_no_line(self):
        story = clean_story("রাত ২টা\n\nশহর নীরব।")
        self.assertIsNone(story.title)
        self.assertEqual(story.text, "রাত ২টা\n\nশহর নীরব।")

    def test_a_sentence_right_under_the_heading_is_story_not_title(self):
        story = clean_story("# Title\nরাত ২টা, শহর নীরব।\nআরও এক লাইন।")
        self.assertEqual(story.text, "রাত ২টা, শহর নীরব।\nআরও এক লাইন।")

    def test_marks_in_the_middle_are_removed_and_their_words_kept(self):
        story = clean_story("এক।\n\n## দ্বিতীয় অংশ\n\n---\n\nদুই *জোর* দিয়ে। [লিঙ্ক](http://x.y) `কোড`।")
        self.assertEqual(story.text, "এক।\n\nদ্বিতীয় অংশ\n\nদুই জোর দিয়ে। লিঙ্ক কোড।")

    def test_windows_line_ends_and_invisible_characters_are_normalized(self):
        story = clean_story("\ufeffএক\u200b।\r\n\r\nদুই।\r\n")
        self.assertEqual(story.text, "এক।\n\nদুই।")
        self.assertIn("invisible characters", story.removed)

    def test_conjuncts_and_vowel_signs_survive(self):
        text = "ছাত্রছাত্রীরা সংস্কৃত ও বিদ্যালয়ের স্তব্ধ ক্ষণ।"
        self.assertEqual(clean_story(text).text, text)

    def test_what_was_removed_is_reported_in_plain_words(self):
        removed = clean_story(PASTED).removed
        self.assertIn("title line", removed)
        self.assertIn("list bullets", removed)
        self.assertIn("bold, italic or link marks", removed)
        self.assertEqual(clean_story("শুধু গল্প।").removed, ())

    def test_an_empty_or_marks_only_story_comes_out_empty(self):
        for raw in ("", "   \n\n", "###", "---\n***"):
            story = clean_story(raw)
            self.assertEqual((story.text, story.paragraphs), ("", ()), raw)

    def test_cleaning_twice_changes_nothing(self):
        once = clean_story(PASTED).text
        self.assertEqual(clean_story(once).text, once)


class StatsTests(unittest.TestCase):
    def test_stats_count_paragraphs_letters_and_estimate_a_length(self):
        stats = story_stats(PASTED, "bn")
        self.assertEqual(stats.paragraphs, 4)
        self.assertEqual(stats.title, "My Life, My Rules")
        self.assertGreater(stats.characters, 80)
        self.assertEqual(stats.estimated_seconds, round(stats.characters / 12.0))

    def test_the_estimate_does_not_count_spaces_or_marks(self):
        self.assertEqual(estimate_spoken_seconds("a b c d e f g h i j k l", "en"), 12 / 11.0)

    def test_an_unknown_language_still_gets_an_estimate(self):
        self.assertGreater(estimate_spoken_seconds("abcdefghijkl", "xx"), 0)


if __name__ == "__main__":
    unittest.main()
