import copy
import unittest
import xml.dom.minidom

from app.visual_engine.characters import (
    AGE_CLASSES, CharacterProfile, draw_figure, figure_height, profile_from_bible,
)
from app.visual_engine.library import EXPRESSIONS, POSES
from fakes import VALID_STORY

IDENTITY = lambda color, strength=1.0: color


def bible(**changes):
    base = {"id": "x", "name": "X", "role": "r", "age_description": "", "appearance": "a person", "hair": "",
            "clothing": "", "colors": [], "distinctive_features": ""}
    base.update(changes)
    return base


class ProfileTests(unittest.TestCase):
    def test_reads_the_bible(self):
        rahim, nila = (profile_from_bible(c) for c in VALID_STORY["characters"])
        self.assertEqual((rahim.age_class, rahim.outfit, rahim.hair_style), ("child", "shorts", "short"))
        self.assertEqual(rahim.top_color, "#3a6fb0")  # blue shirt
        self.assertEqual(rahim.bottom_color, "#7a4f32")  # brown shorts
        self.assertEqual((nila.outfit, nila.hair_style), ("dress", "braids"))
        self.assertEqual(nila.top_color, "#c23b32")  # red dress

    def test_same_bible_gives_the_same_look_every_time(self):
        first = profile_from_bible(VALID_STORY["characters"][0])
        second = profile_from_bible(copy.deepcopy(VALID_STORY["characters"][0]))
        self.assertEqual(first, second)

    def test_unspecified_look_is_still_stable_and_differs_between_characters(self):
        a1, a2 = profile_from_bible(bible(id="aa")), profile_from_bible(bible(id="aa"))
        self.assertEqual(a1, a2)
        looks = {profile_from_bible(bible(id=f"c{i}")).skin for i in range(12)}
        self.assertGreater(len(looks), 1)

    def test_age_from_number_or_words(self):
        self.assertEqual(profile_from_bible(bible(age_description="about 8")).age_class, "child")
        self.assertEqual(profile_from_bible(bible(age_description="16")).age_class, "teen")
        self.assertEqual(profile_from_bible(bible(age_description="about 35")).age_class, "adult")
        self.assertEqual(profile_from_bible(bible(age_description="about 70")).age_class, "elder")
        self.assertEqual(profile_from_bible(bible(role="grandmother")).age_class, "elder")
        self.assertEqual(profile_from_bible(bible(appearance="a young girl")).age_class, "child")
        self.assertEqual(profile_from_bible(bible()).age_class, "adult")

    def test_accessories_and_hair(self):
        p = profile_from_bible(bible(appearance="a man with a beard and round glasses", hair="long grey hair",
                                     clothing="a red cap and a long robe"))
        self.assertTrue(p.beard and p.glasses)
        self.assertEqual((p.hair_style, p.hair_color), ("long", "#b6b6b6"))
        self.assertEqual((p.hat, p.outfit), ("#c23b32", "long"))

    def test_bengali_colours_and_skin(self):
        p = profile_from_bible(bible(clothing="লাল শাড়ি", appearance="ফর্সা মহিলা"))
        self.assertEqual((p.top_color, p.outfit, p.skin), ("#c23b32", "long", "#f1c9a5"))

    def test_hair_colour_is_not_taken_as_clothing_colour(self):
        p = profile_from_bible(bible(hair="black hair", clothing="", colors=["black", "green"]))
        self.assertEqual(p.top_color, "#4d8a4f")

    def test_round_trip_through_a_dict(self):
        p = profile_from_bible(VALID_STORY["characters"][1])
        self.assertEqual(CharacterProfile.from_dict(p.to_dict()), p)


class FigureTests(unittest.TestCase):
    def test_every_expression_pose_and_age_is_valid_svg(self):
        for age in AGE_CLASSES:
            profile = profile_from_bible(bible(age_description={"child": "8", "teen": "15", "adult": "35", "elder": "70"}[age],
                                               appearance="a bearded man with glasses", clothing="a green cap"))
            for expression in EXPRESSIONS:
                for pose in POSES:
                    svg = draw_figure(profile, expression, pose, "left", IDENTITY)
                    xml.dom.minidom.parseString(f'<svg xmlns="http://www.w3.org/2000/svg">{svg}</svg>')

    def test_drawing_is_deterministic(self):
        p = profile_from_bible(VALID_STORY["characters"][0])
        self.assertEqual(draw_figure(p, "sad", "stand", "front", IDENTITY), draw_figure(p, "sad", "stand", "front", IDENTITY))

    def test_expression_changes_the_face_but_pose_keeps_the_outfit(self):
        p = profile_from_bible(VALID_STORY["characters"][0])
        self.assertNotEqual(draw_figure(p, "happy", "stand", "front", IDENTITY), draw_figure(p, "angry", "stand", "front", IDENTITY))
        for pose in POSES:
            self.assertIn(p.top_color, draw_figure(p, "neutral", pose, "front", IDENTITY))

    def test_children_are_shorter_than_adults(self):
        self.assertLess(figure_height("child"), figure_height("teen"))
        self.assertLess(figure_height("teen"), figure_height("adult"))


if __name__ == "__main__":
    unittest.main()
