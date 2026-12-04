"""Phase 10.2 and 11.2 seed: the closed vocabulary and the writer's hints."""
import json
import tempfile
import unittest
from pathlib import Path

from app.story_engine.hints import extract_hints, parse_hint, resolve_time
from app.story_engine.vocab import KINDS, UNKNOWN, VocabularyError, load_vocabulary


class VocabularyFiles(unittest.TestCase):
    def test_every_file_loads_and_ids_are_unique_and_never_unknown(self):
        vocab = load_vocabulary()
        for kind in KINDS:
            ids = vocab.ids(kind)
            self.assertGreater(len(ids), 1, kind)
            self.assertEqual(len(ids), len(set(ids)), kind)
            self.assertNotIn(UNKNOWN, ids)

    def test_the_plan_seeds_are_there(self):
        vocab = load_vocabulary()
        for place in ("bedroom_window", "tea_stall", "library", "city_skyline_night", "stage", "campus_gate", "river_ghat"):
            self.assertTrue(vocab.has("locations", place), place)
        for pose in ("sit_window", "think_chin", "write_type"):
            self.assertTrue(vocab.has("poses", pose), pose)
        self.assertEqual(len(vocab.ids("metaphors")), 12)
        self.assertEqual(len(vocab.ids("expressions")), 15)

    def test_every_look_label_is_words_the_visual_engine_understands(self):
        from app.visual_engine.characters import profile_from_bible  # noqa: F401  (the labels feed this)
        vocab = load_vocabulary()
        self.assertIn("glasses", vocab.get("accessories", "glasses").label_en)
        self.assertIn("beard", vocab.get("accessories", "beard").label_en)

    def test_a_missing_or_broken_file_says_which(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(VocabularyError) as ctx:
                load_vocabulary(Path(tmp))
            self.assertIn("locations.json", str(ctx.exception))
            self.assertIn("missing", str(ctx.exception))

    def test_a_duplicate_id_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            for kind in KINDS:
                entries = [{"id": "a", "label_en": "A"}, {"id": "a", "label_en": "A again"}] if kind == "locations" \
                    else [{"id": "ok", "label_en": "ok"}]
                Path(tmp, f"{kind}.json").write_text(json.dumps({"entries": entries}), encoding="utf-8")
            with self.assertRaises(VocabularyError) as ctx:
                load_vocabulary(Path(tmp))
            self.assertIn("repeated", str(ctx.exception))


class Matching(unittest.TestCase):
    def setUp(self):
        self.vocab = load_vocabulary()

    def test_bengali_english_and_ids_all_match(self):
        match = self.vocab.match
        self.assertEqual(match("locations", "লাইব্রেরি"), "library")
        self.assertEqual(match("locations", "লাইব্রেরিতে"), "library")       # a suffix
        self.assertEqual(match("locations", "tea stall"), "tea_stall")
        self.assertEqual(match("locations", "চায়ের দোকান"), "tea_stall")
        self.assertEqual(match("locations", "tea_stall"), "tea_stall")
        self.assertEqual(match("poses", "রাফি চিন্তা করছে"), "think_chin")

    def test_a_short_word_matches_only_as_a_whole_word(self):
        self.assertEqual(self.vocab.match("props", "চা"), "tea_cup")
        self.assertIsNone(self.vocab.match("props", "চাকরি"))

    def test_the_longest_synonym_wins(self):
        self.assertEqual(self.vocab.match("locations", "রাতের শহর"), "city_skyline_night")
        self.assertEqual(self.vocab.match("locations", "রান্নাঘরে"), "kitchen")

    def test_nothing_in_the_list_is_none_not_a_default(self):
        self.assertIsNone(self.vocab.match("locations", "মঙ্গল গ্রহ"))
        self.assertIsNone(self.vocab.match("locations", ""))


class Hints(unittest.TestCase):
    def test_keys_and_lists(self):
        hints = parse_hint("জায়গা: লাইব্রেরি, সময়: বিকেল")
        self.assertEqual([(h.key, h.values) for h in hints], [("location", ("লাইব্রেরি",)), ("time", ("বিকেল",))])
        self.assertEqual(parse_hint("জিনিস: বই, ল্যাপটপ")[0].values, ("বই", "ল্যাপটপ"))

    def test_english_keys_work_too(self):
        self.assertEqual(parse_hint("location: library")[0].key, "location")

    def test_an_unknown_key_or_bare_word_is_unknown_and_keeps_its_text(self):
        for raw in ("হাসি", "রং: লাল"):
            hint = parse_hint(raw)[0]
            self.assertFalse(hint.understood)
            self.assertIn(raw.split(":")[0], hint.values[0])

    def test_extracting_removes_the_brackets_and_tidies_spaces(self):
        text, hints = extract_hints("রাফি হাসল [ভঙ্গি: রাফি হাসছে] আর চলে গেল।")
        self.assertEqual(text, "রাফি হাসল আর চলে গেল।")
        self.assertEqual(len(hints), 1)

    def test_times_of_day(self):
        self.assertEqual(resolve_time("বিকেল"), "afternoon")
        self.assertEqual(resolve_time("রাতে"), "night")
        self.assertEqual(resolve_time("evening"), "evening")
        self.assertIsNone(resolve_time("কখনো"))


if __name__ == "__main__":
    unittest.main()
