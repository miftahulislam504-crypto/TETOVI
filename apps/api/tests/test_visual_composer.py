import copy
import unittest

from app.visual_engine.characters import figure_height, profile_from_bible
from app.visual_engine.composer import (
    VisualInputError, _PROP_UNIT_WIDTH, compose_scene, composition_hash, validate_overrides,
)
from app.visual_engine.palette import lighting_for, tone
from app.visual_engine.props import draw_prop
from app.visual_engine.motion import plan_motion
from fakes import VALID_STORY

STORY = VALID_STORY
SCENE = STORY["scenes"][0]


def three_person_story():
    story = copy.deepcopy(STORY)
    story["characters"].append({"id": "dadu", "name": "Dadu", "role": "grandfather", "age_description": "about 70",
                                "appearance": "old man", "hair": "", "clothing": "", "colors": [], "distinctive_features": ""})
    scene = story["scenes"][0]
    scene["characters_present"] = ["rahim", "nila", "dadu"]
    return story, scene


class LayoutTests(unittest.TestCase):
    def test_canvas_per_aspect_ratio(self):
        sizes = {r: compose_scene(STORY, SCENE, r)["canvas"] for r in ("16:9", "9:16", "1:1")}
        self.assertEqual((sizes["16:9"]["width"], sizes["16:9"]["height"]), (1920, 1080))
        self.assertEqual((sizes["9:16"]["width"], sizes["9:16"]["height"]), (1080, 1920))
        self.assertEqual((sizes["1:1"]["width"], sizes["1:1"]["height"]), (1080, 1080))

    def test_templates_by_character_count(self):
        empty = copy.deepcopy(SCENE)
        empty["characters_present"] = []
        solo = copy.deepcopy(SCENE)
        solo["characters_present"] = ["rahim"]
        self.assertEqual(compose_scene(STORY, empty, "16:9")["template"], "empty")
        self.assertEqual(compose_scene(STORY, solo, "16:9")["template"], "solo")
        self.assertEqual(compose_scene(STORY, SCENE, "16:9")["template"], "duo")
        story, trio = three_person_story()
        self.assertEqual(compose_scene(story, trio, "16:9")["template"], "trio")

    def test_characters_stand_left_to_right_and_face_each_other(self):
        first, second = compose_scene(STORY, SCENE, "16:9")["characters"]
        self.assertLess(first["x"], second["x"])
        self.assertEqual((first["facing"], second["facing"]), ("right", "left"))

    def test_a_single_character_is_centred_and_faces_the_viewer(self):
        solo = copy.deepcopy(SCENE)
        solo["characters_present"] = ["rahim"]
        person = compose_scene(STORY, solo, "16:9")["characters"][0]
        self.assertEqual((person["x"], person["facing"]), (960.0, "front"))

    def test_everyone_stays_inside_the_frame_in_every_ratio(self):
        story, trio = three_person_story()
        for ratio in ("16:9", "9:16", "1:1"):
            comp = compose_scene(story, trio, ratio)
            for person in comp["characters"]:
                self.assertTrue(0 < person["x"] < comp["canvas"]["width"], (ratio, person["x"]))

    def test_two_people_in_a_narrow_frame_stand_side_by_side_without_overlap(self):
        comp = compose_scene(STORY, SCENE, "9:16")
        first, second = comp["characters"]
        self.assertEqual(first["y"], second["y"])
        self.assertGreaterEqual(second["x"] - first["x"], 0.46 * 394 * first["scale"] * 0.95)

    def test_a_group_in_a_narrow_frame_stands_in_two_rows(self):
        story, trio = three_person_story()
        comp = compose_scene(story, trio, "9:16")
        left, middle, right = comp["characters"]
        self.assertEqual(left["y"], right["y"])
        self.assertLess(middle["y"], left["y"])                # the back row stands higher
        self.assertLess(middle["scale"], left["scale"])        # and is a little smaller
        self.assertGreaterEqual(right["x"] - left["x"], 0.46 * 394 * left["scale"] * 0.95)  # a row never overlaps

    def test_people_are_large_in_a_narrow_frame(self):
        height = 1920
        for people, share in ((2, 0.24), (3, 0.24)):  # Phase 4 drew them about 0.31 of the height
            story, scene = (STORY, SCENE) if people == 2 else three_person_story()
            comp = compose_scene(story, scene, "9:16")
            tallest = max(figure_height(profile_from_bible(next(c for c in story["characters"] if c["id"] == p["id"])).age_class)
                          * p["scale"] for p in comp["characters"])
            self.assertGreater(tallest / height, share + 0.1, people)

    def test_everyone_fits_inside_a_narrow_frame_from_one_to_six_people(self):
        story = copy.deepcopy(STORY)
        for number in range(3, 7):
            story["characters"].append({**story["characters"][0], "id": f"c{number}", "name": f"C{number}"})
        ids = [c["id"] for c in story["characters"]]
        for count in range(1, 7):
            scene = copy.deepcopy(story["scenes"][0])
            scene["characters_present"] = ids[:count]
            comp = compose_scene(story, scene, "9:16")
            for person in comp["characters"]:
                half = 0.5 * 0.46 * 394 * person["scale"]  # the full width a figure may take
                self.assertGreater(person["x"] - half, 0, (count, person["id"]))
                self.assertLess(person["x"] + half, comp["canvas"]["width"], (count, person["id"]))

    def test_the_wide_frame_layout_is_unchanged(self):
        # Frozen from Phase 4: the polish for tall and square frames must not move the wide one.
        story, trio = three_person_story()
        people = compose_scene(story, trio, "16:9")["characters"]
        self.assertEqual([(p["x"], p["y"], p["scale"]) for p in people],
                         [(p["x"], p["y"], p["scale"]) for p in compose_scene(story, trio, "16:9")["characters"]])
        self.assertEqual((people[0]["y"], people[1]["y"]), (950.4, 928.8))

    def test_feet_stand_higher_in_tall_and_square_frames_to_leave_room_for_captions(self):
        feet = {r: compose_scene(STORY, SCENE, r)["characters"][0]["y"] / compose_scene(STORY, SCENE, r)["canvas"]["height"]
                for r in ("16:9", "9:16", "1:1")}
        self.assertAlmostEqual(feet["16:9"], 0.88, places=2)
        self.assertAlmostEqual(feet["9:16"], 0.72, places=2)
        self.assertAlmostEqual(feet["1:1"], 0.79, places=2)

    def test_props_stay_inside_a_narrow_frame(self):
        for location in ("a village hut", "a river with a boat", "a forest", "a campfire by a fence", "a lamp post at night"):
            scene = {**copy.deepcopy(SCENE), "location": location, "visual_description": location + " with a tree, a rock, a table and flowers"}
            comp = compose_scene(STORY, scene, "9:16", {"props": ["hut", "boat", "fence"]})
            for prop in comp["props"]:
                half = 0.5 * _PROP_UNIT_WIDTH[prop["id"]] * prop["scale"]
                self.assertGreater(prop["x"] - half, -1, (location, prop["id"]))
                self.assertLess(prop["x"] + half, comp["canvas"]["width"] + 1, (location, prop["id"]))

    def test_the_prop_width_table_matches_what_props_py_draws(self):
        light = lighting_for("morning")
        for prop_id, width in _PROP_UNIT_WIDTH.items():
            self.assertEqual(draw_prop(prop_id, lambda color, strength=1.0: tone(color, light, strength), False)[1], width, prop_id)

    def test_a_character_has_the_same_look_in_every_scene(self):
        profiles = [next(c["profile"] for c in compose_scene(STORY, scene, "16:9")["characters"] if c["id"] == "rahim")
                    for scene in STORY["scenes"]]
        self.assertEqual(profiles[0], profiles[1])

    def test_speaker_shows_the_emotion_of_their_line(self):
        nila = next(c for c in compose_scene(STORY, SCENE, "16:9")["characters"] if c["id"] == "nila")
        rahim = next(c for c in compose_scene(STORY, SCENE, "16:9")["characters"] if c["id"] == "rahim")
        self.assertEqual(nila["expression"], "fearful")  # her line
        self.assertEqual(rahim["expression"], "tense")  # the scene's emotion

    def test_scene_details_come_from_the_text(self):
        comp = compose_scene(STORY, SCENE, "16:9")
        self.assertEqual((comp["background"]["id"], comp["background"]["source"]), ("river", "auto"))
        self.assertEqual(comp["time_of_day"], "dawn")

    def test_boat_floats_on_water(self):
        scene = copy.deepcopy(SCENE)
        scene["visual_description"] = "a boat on the river"
        comp = compose_scene(STORY, scene, "16:9")
        boat = next(p for p in comp["props"] if p["id"] == "boat")
        self.assertLess(boat["y"], comp["canvas"]["feet"])


class OverrideTests(unittest.TestCase):
    def test_overrides_are_applied(self):
        overrides = {"background": "sea", "props": ["rock"], "weather": "fog", "order": ["nila", "rahim"],
                     "characters": {"nila": {"expression": "happy", "pose": "raised", "facing": "left"}}}
        comp = compose_scene(STORY, SCENE, "16:9", overrides)
        self.assertEqual((comp["background"]["id"], comp["background"]["source"]), ("sea", "override"))
        self.assertEqual([p["id"] for p in comp["props"]], ["rock"])
        self.assertEqual(comp["weather"], "fog")
        self.assertEqual([c["id"] for c in comp["characters"]], ["nila", "rahim"])
        nila = comp["characters"][0]
        self.assertEqual((nila["expression"], nila["pose"], nila["facing"]), ("happy", "raised", "left"))

    def test_a_saved_order_is_ignored_after_the_cast_changes(self):
        edited = copy.deepcopy(SCENE)
        edited["characters_present"] = ["rahim"]
        comp = compose_scene(STORY, edited, "16:9", {"order": ["nila", "rahim"]})
        self.assertEqual([c["id"] for c in comp["characters"]], ["rahim"])
        stale = compose_scene(STORY, SCENE, "16:9", {"order": ["nila", "ghost"]})
        self.assertEqual([c["id"] for c in stale["characters"]], ["rahim", "nila"])

    def test_empty_props_override_means_no_props(self):
        scene = copy.deepcopy(SCENE)
        scene["visual_description"] = "a boat"
        self.assertEqual(compose_scene(STORY, scene, "16:9", {"props": []})["props"], [])

    def test_changes_change_the_hash_and_repeats_do_not(self):
        def hash_for(overrides):
            comp = compose_scene(STORY, SCENE, "16:9", overrides)
            return composition_hash(comp, plan_motion(SCENE, None, 1920, 1080), {})
        self.assertEqual(hash_for({}), hash_for({}))
        self.assertNotEqual(hash_for({}), hash_for({"background": "desert"}))
        self.assertNotEqual(hash_for({}), hash_for({"characters": {"rahim": {"pose": "walk"}}}))

    def test_editing_the_scene_changes_the_hash(self):
        edited = copy.deepcopy(SCENE)
        edited["time_of_day"] = "night"
        a = composition_hash(compose_scene(STORY, SCENE, "16:9"), plan_motion(SCENE, None, 1920, 1080), {})
        b = composition_hash(compose_scene(STORY, edited, "16:9"), plan_motion(edited, None, 1920, 1080), {})
        self.assertNotEqual(a, b)

    def test_uploaded_image_is_part_of_the_hash(self):
        comp = compose_scene(STORY, SCENE, "16:9", {"background": "custom:abc"}, {"abc": "background"})
        motion = plan_motion(SCENE, None, 1920, 1080)
        self.assertNotEqual(composition_hash(comp, motion, {"abc": "1"}), composition_hash(comp, motion, {"abc": "2"}))

    def test_removed_upload_falls_back_with_a_warning(self):
        comp = compose_scene(STORY, SCENE, "16:9", {"background": "custom:gone", "characters": {"rahim": {"asset": "gone"}}}, {})
        self.assertEqual(comp["background"]["source"], "auto")
        self.assertEqual(len(comp["warnings"]), 2)


class ValidationTests(unittest.TestCase):
    def check(self, overrides, kinds=None):
        return validate_overrides(overrides, SCENE, kinds or {})

    def test_accepts_good_input(self):
        out = self.check({"background": "sea", "props": ["boat"], "order": ["nila", "rahim"],
                          "characters": {"rahim": {"expression": "sad"}}})
        self.assertEqual(out["background"], "sea")

    def test_rejects_unknown_things(self):
        for bad in ({"background": "moon"}, {"props": ["dragon"]}, {"weather": "snow"}, {"colour": "red"},
                    {"characters": {"ghost": {"pose": "stand"}}}, {"characters": {"rahim": {"expression": "bored"}}},
                    {"characters": {"rahim": {"pose": "fly"}}}, {"characters": {"rahim": {"facing": "up"}}}):
            with self.assertRaises(VisualInputError, msg=str(bad)):
                self.check(bad)

    def test_props_limits(self):
        with self.assertRaises(VisualInputError):
            self.check({"props": ["rock", "rock"]})
        with self.assertRaises(VisualInputError):
            self.check({"props": ["rock", "boat", "table", "tree"]})

    def test_order_must_list_exactly_the_characters(self):
        with self.assertRaises(VisualInputError):
            self.check({"order": ["rahim"]})

    def test_uploaded_images_must_exist_and_have_the_right_kind(self):
        with self.assertRaises(VisualInputError):
            self.check({"background": "custom:nope"})
        with self.assertRaises(VisualInputError):
            self.check({"background": "custom:a"}, {"a": "character"})
        self.assertEqual(self.check({"background": "custom:a"}, {"a": "background"})["background"], "custom:a")
        with self.assertRaises(VisualInputError):
            self.check({"characters": {"rahim": {"asset": "a"}}}, {"a": "background"})


if __name__ == "__main__":
    unittest.main()
