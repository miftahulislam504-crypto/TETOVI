import unittest

from app.visual_engine.library import (
    BACKGROUNDS, catalog, classify_background, detect_props, detect_weather,
)


class BackgroundChoiceTests(unittest.TestCase):
    def test_location_decides(self):
        self.assertEqual(classify_background("river bank"), "river")
        self.assertEqual(classify_background("A small village"), "village")
        self.assertEqual(classify_background("the old school classroom"), "interior_room")

    def test_location_wins_over_description(self):
        self.assertEqual(classify_background("river bank", "children walk toward the village"), "river")

    def test_description_used_when_location_says_nothing(self):
        self.assertEqual(classify_background("somewhere", "a flooded river at dawn"), "river")

    def test_default_is_the_open_field(self):
        self.assertEqual(classify_background("a place", "nothing special"), "field")

    def test_latin_words_match_whole_words_only(self):
        self.assertEqual(classify_background("sandstone cave"), "field")  # not "sand"

    def test_bengali(self):
        self.assertEqual(classify_background("নদীর ঘাট"), "river")
        self.assertEqual(classify_background("গভীর বনে"), "forest")

    def test_bengali_word_inside_another_word_is_not_matched(self):
        # "জীবন" (life) contains "বন" (forest) but is not about a forest.
        self.assertEqual(classify_background("জীবনের গল্প"), "field")

    def test_every_choice_is_in_the_catalog(self):
        for background_id in {classify_background(word) for word in ("river", "sea", "city", "desert", "x")}:
            self.assertIn(background_id, BACKGROUNDS)


class PropAndWeatherTests(unittest.TestCase):
    def test_props_in_reading_order(self):
        text = "Two children stand next to a wooden boat and a lantern"
        self.assertEqual(detect_props("river bank", text, "river"), ["boat", "lantern"])

    def test_at_most_three(self):
        text = "a boat, a lantern, a table, a fence and a rock"
        self.assertEqual(len(detect_props("x", text, "field")), 3)

    def test_prop_the_background_already_draws_is_skipped(self):
        self.assertEqual(detect_props("village", "a hut", "village"), [])

    def test_weather(self):
        self.assertEqual(detect_weather("x", "heavy rain falls"), "rain")
        self.assertEqual(detect_weather("x", "thick fog", ""), "fog")
        self.assertEqual(detect_weather("x", "a sunny day"), "none")

    def test_catalog_lists_everything_the_editor_offers(self):
        data = catalog()
        self.assertEqual(len(data["backgrounds"]), 24)  # the ten of Phase 4 and the fourteen of Phase 11
        self.assertEqual(len(data["props"]), 36)  # the ten of Phase 4 and the twenty-six of Phase 11
        self.assertIn("determined", data["expressions"])
        self.assertEqual(len(data["expressions"]), 15)
        self.assertEqual(len(data["poses"]), 14)
        self.assertEqual(data["facings"], ["front", "left", "right"])


if __name__ == "__main__":
    unittest.main()
