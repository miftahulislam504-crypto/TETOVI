"""Phase 11: the asset kit, the registry, the resolver, the scene graph and the visual coverage gate."""
import copy
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    from fastapi.testclient import TestClient
    from app.config import Settings, get_settings
    from app.database import connect, init_db
    from app.repositories import projects as projects_repo
    from app.deps import get_llm
    from app.main import create_app
except ImportError:  # fastapi, pydantic or httpx is not installed in this environment
    TestClient = None

from app.story_engine.vocab import load_vocabulary
from app.visual_engine import registry
from app.visual_engine.backgrounds import BACKGROUND_DRAWERS, Ctx, draw_background
from app.visual_engine.characters import draw_figure, profile_from_bible
from app.visual_engine.composer import compose_scene
from app.visual_engine.coverage import visual_problems
from app.visual_engine.library import BACKGROUNDS, EXPRESSIONS, MAX_PROPS, POSES, PROPS
from app.visual_engine.metaphors import METAPHOR_DRAWERS, draw_metaphor
from app.visual_engine.motion import plan_motion
from app.visual_engine.palette import lighting_for
from app.visual_engine.places import PLACE_DRAWERS
from app.visual_engine.poses import HELD_ARMS, POSE_JOINTS, SEATED
from app.visual_engine.props import PROP_DRAWERS, draw_prop
from app.visual_engine.props_more import MORE_DRAWERS
from app.visual_engine.resolver import GREEN, RED, clock_time, resolve_scene, status_for
from app.visual_engine.rig import CLIPS, joints_at
from app.visual_engine.scene_graph import build_scene_graph, uid_for
from app.visual_engine.svg import render_frame

VOCAB = load_vocabulary()
STORY = {"title": "t", "language": "bn", "summary": "s", "scenes": [], "characters": [
    {"id": "rafi", "name": "Rafi", "role": "r", "age_description": "22", "appearance": "young man", "hair": "short black",
     "clothing": "grey t-shirt", "colors": ["grey"], "distinctive_features": ""},
    {"id": "friend", "name": "Friend", "role": "r", "age_description": "22", "appearance": "young man", "hair": "brown",
     "clothing": "green shirt", "colors": ["green"], "distinctive_features": "glasses"}]}


def direction(location="bedroom", props=(), people=(), metaphor=None, weather="clear", sources=None):
    return {"location": location, "weather": weather, "props": list(props), "shot": "medium", "metaphor": metaphor, "sfx": [],
            "music_mood": "none", "note": "", "flags": [], "characters": [{"id": c, "pose": p, "expression": e} for c, p, e in people],
            "sources": sources or {"location": "model", "props": "model", "characters": "model"}}


def scene(dirn=None, *, time="night", present=("rafi",), location="somewhere", narration="n", scene_id="scene-002"):
    out = {"id": scene_id, "title": "A scene", "location": location, "time_of_day": time, "mood": "quiet", "emotion": "calm",
           "narration": narration, "dialogue": [], "characters_present": list(present), "visual_description": "d",
           "camera": "static", "estimated_duration_seconds": 5, "transition": "cut"}
    if dirn is not None:
        out["direction"] = dirn
    return out


def compose(sc, aspect="16:9", overrides=None, kinds=None):
    return compose_scene(STORY, sc, aspect, overrides or {}, kinds or {})


class RegistryTests(unittest.TestCase):
    def test_every_place_with_art_is_a_real_drawer(self):
        for vocab_id, drawer in registry.LOCATION_ART.items():
            self.assertTrue(VOCAB.has("locations", vocab_id), vocab_id)
            self.assertIn(drawer, BACKGROUNDS, vocab_id)
            self.assertTrue(drawer in BACKGROUND_DRAWERS or drawer in PLACE_DRAWERS, drawer)

    def test_close_places_stand_in_with_a_yellow_confidence(self):
        for vocab_id, (drawer, confidence, why) in registry.LOCATION_CLOSE.items():
            self.assertTrue(VOCAB.has("locations", vocab_id), vocab_id)
            self.assertNotIn(vocab_id, registry.LOCATION_ART)
            self.assertIn(drawer, BACKGROUNDS)
            self.assertTrue(RED <= confidence < GREEN, vocab_id)
            self.assertTrue(why)

    def test_the_places_with_no_picture_are_exactly_the_ones_we_say(self):
        none = {e.id for e in VOCAB.entries("locations") if registry.art_level("locations", e.id) == "none"}
        self.assertEqual(none, {"kitchen", "hospital", "cafe", "mosque_front"})

    def test_every_prop_in_the_vocabulary_has_art(self):
        for entry in VOCAB.entries("props"):
            self.assertEqual(registry.art_level("props", entry.id), "exact", entry.id)

    def test_new_props_have_a_layout_a_size_and_a_label(self):
        self.assertEqual(set(MORE_DRAWERS), set(registry.PROP_LAYOUT))
        for prop_id in MORE_DRAWERS:
            self.assertIn(prop_id, PROPS)
            width, height = registry.UNIT_SIZE[prop_id]
            self.assertGreater(width, 0)
            self.assertGreater(height, 0)
            body, w, h = draw_prop(prop_id, lambda color, strength=1.0: color, False)
            self.assertTrue(body.startswith("<"))
            self.assertEqual((w, h), (width, height))
        self.assertFalse(set(MORE_DRAWERS) & set(PROP_DRAWERS))

    def test_every_pose_is_drawn_and_turn_back_is_the_only_gap(self):
        missing = [e.id for e in VOCAB.entries("poses") if e.id not in registry.POSE_ART]
        self.assertEqual(missing, ["turn_back"])
        for vocab_id, (drawn, confidence, face, _why) in registry.POSE_ART.items():
            self.assertIn(drawn, POSES, vocab_id)
            if face:
                self.assertIn(face, EXPRESSIONS)

    def test_every_face_in_the_vocabulary_is_drawn(self):
        self.assertEqual({e.id for e in VOCAB.entries("expressions")}, set(EXPRESSIONS))

    def test_the_kit_summary_counts_every_id_once(self):
        summary = registry.kit_summary(VOCAB)
        for kind, counts in summary.items():
            self.assertEqual(counts["exact"] + counts["close"] + counts["none"], counts["total"], kind)
        self.assertEqual(summary["locations"], {"exact": 23, "close": 7, "none": 4, "total": 34})
        self.assertEqual(summary["metaphors"]["exact"], len(METAPHOR_DRAWERS))

    def test_a_place_with_no_picture_is_offered_alternatives_that_never_draw_alone(self):
        for place, score in registry.similar_places(VOCAB, "kitchen"):
            self.assertIn(place, registry.LOCATION_ART)
            self.assertLess(score, RED)


class DrawingTests(unittest.TestCase):
    def test_every_place_draws_in_both_shapes_at_every_time_of_day(self):
        for aspect, (w, h) in (("16:9", (1920, 1080)), ("9:16", (1080, 1920))):
            for tod in ("morning", "night"):
                for drawer in PLACE_DRAWERS:
                    ctx = Ctx(seed=drawer, w=w, h=h, mx=40, my=40, horizon=h * (0.5 if aspect == "16:9" else 0.45),
                              feet=h * (0.88 if aspect == "16:9" else 0.72), light=lighting_for(tod))
                    layers = draw_background(drawer, ctx)
                    self.assertEqual(set(layers), {"sky", "far", "mid", "ground", "fore"}, drawer)
                    self.assertTrue(layers["sky"] or layers["ground"], drawer)

    def test_a_frame_with_each_new_place_is_valid_svg(self):
        for drawer in PLACE_DRAWERS:
            sc = scene(direction("bedroom", people=[("rafi", "stand", "calm")]))
            comp = compose(sc)
            comp["background"]["id"] = drawer
            svg = render_frame(comp, plan_motion(sc, None, 1920, 1080))
            ET.fromstring(svg)  # raises if the SVG is not well-formed

    def test_every_pose_and_face_draws_for_every_look(self):
        for bible in STORY["characters"]:
            profile = profile_from_bible(bible)
            for pose in POSES:
                for face in ("neutral", "pensive", "tired", "worried", "proud", "smile"):
                    ET.fromstring(f'<svg xmlns="http://www.w3.org/2000/svg">{draw_figure(profile, face, pose, "front", lambda c, s=1.0: c)}</svg>')

    def test_a_seated_pose_is_lower_than_a_standing_one(self):
        profile = profile_from_bible(STORY["characters"][0])
        tone = lambda c, s=1.0: c
        self.assertNotEqual(draw_figure(profile, "calm", "sit_chair", "front", tone), draw_figure(profile, "calm", "stand", "front", tone))
        self.assertIn("rx=\"8\"", draw_figure(profile, "calm", "sit_chair", "front", tone))  # the chair back

    def test_every_pose_is_an_animation_clip_and_holds_its_arms(self):
        self.assertTrue(set(POSE_JOINTS) <= set(CLIPS))
        for pose in POSE_JOINTS:
            joints = joints_at({"id": "rafi", "pose": pose}, "calm", 0.7, speaking=0.0)
            self.assertAlmostEqual(joints["elbow_l"], POSE_JOINTS[pose]["elbow_l"], delta=1e-6)
        speaking = joints_at({"id": "rafi", "pose": "think_chin"}, "calm", 0.7, speaking=1.0)
        self.assertAlmostEqual(speaking["elbow_r"], POSE_JOINTS["think_chin"]["elbow_r"], delta=1e-6)  # the held arm does not gesture
        self.assertIn("r", HELD_ARMS["think_chin"])
        self.assertTrue(SEATED <= set(POSE_JOINTS))

    def test_each_drawn_symbol_draws(self):
        ctx = Ctx(seed="m", w=1920, h=1080, mx=40, my=40, horizon=540, feet=950, light=lighting_for("evening"))
        for metaphor in METAPHOR_DRAWERS:
            self.assertGreater(len(draw_metaphor(metaphor, ctx)), 100, metaphor)


class ResolverTests(unittest.TestCase):
    def resolve(self, sc, overrides=None, kinds=None):
        return resolve_scene(STORY, sc, overrides or {}, kinds or {}, VOCAB)

    def test_status_follows_the_thresholds(self):
        self.assertEqual([status_for(c) for c in (0.0, 0.59, 0.6, 0.84, 0.85, 1.0)],
                         ["unresolved", "unresolved", "review", "review", "ok", "ok"])
        self.assertEqual(status_for(0.1, required=False), "review")  # an optional thing is at most yellow

    def test_a_place_with_its_own_picture_is_green(self):
        place = self.resolve(scene(direction("library", sources={"location": "hint"}), time="afternoon"))["location"]
        self.assertEqual((place["id"], place["confidence"], place["status"]), ("library", 1.0, "ok"))
        model = self.resolve(scene(direction("library"), time="afternoon"))["location"]
        self.assertEqual((model["confidence"], model["status"]), (0.92, "ok"))  # the model is trusted a little less than the writer

    def test_street_night_and_street_day_share_a_picture(self):
        self.assertEqual(self.resolve(scene(direction("street_night")))["background"], "city_street")
        self.assertEqual(self.resolve(scene(direction("street_day"), time="morning"))["background"], "city_street")

    def test_a_place_at_the_wrong_time_is_yellow(self):
        place = self.resolve(scene(direction("city_skyline_night"), time="morning"))["location"]
        self.assertEqual(place["status"], "review")
        self.assertIn("not usually shown", place["reason"])

    def test_a_close_place_is_yellow_and_says_what_is_different(self):
        place = self.resolve(scene(direction("village_yard"), time="morning"))["location"]
        self.assertEqual((place["id"], place["status"]), ("village", "review"))
        self.assertIn("not a yard", place["reason"])

    def test_a_place_with_no_picture_is_red_and_is_never_swapped_for_another(self):
        report = self.resolve(scene(direction("kitchen")))
        place = report["location"]
        self.assertEqual((place["id"], place["status"], place["confidence"]), (None, "unresolved", 0.0))
        self.assertEqual(report["background"], "unresolved")  # the placeholder, not a field
        self.assertTrue(place["alternatives"])
        self.assertTrue(all(a["confidence"] < RED for a in place["alternatives"]))

    def test_unknown_is_red_and_carries_the_directors_note(self):
        dirn = direction("unknown")
        dirn["note"] = "needs a bus stop"
        place = self.resolve(scene(dirn))["location"]
        self.assertEqual(place["status"], "unresolved")
        self.assertIn("needs a bus stop", place["reason"])

    def test_a_prop_the_place_already_draws_is_not_drawn_twice(self):
        report = self.resolve(scene(direction("bedroom", ["bed", "laptop"])))
        self.assertEqual(report["draw_props"], ["laptop"])
        self.assertEqual([p["drawn_by"] for p in report["props"]], ["background", "prop"])

    def test_a_sky_prop_is_right_only_when_the_sky_shows_it(self):
        self.assertEqual(self.resolve(scene(direction("rooftop", ["moon"]), time="night"))["props"][0]["status"], "ok")
        wrong = self.resolve(scene(direction("rooftop", ["moon"]), time="morning"))["props"][0]
        self.assertEqual(wrong["status"], "unresolved")
        self.assertFalse(wrong["draw"])

    def test_no_more_than_five_props_are_drawn_and_the_rest_are_reported(self):
        names = ["laptop", "book", "pen", "phone", "notebook", "certificate", "backpack"]
        report = self.resolve(scene(direction("field", names)))
        self.assertEqual(len(report["draw_props"]), MAX_PROPS)
        left_out = [p for p in report["props"] if not p["draw"]]
        self.assertEqual(len(left_out), 2)
        self.assertTrue(all(p["status"] == "review" and "too many" in p["reason"] for p in left_out))

    def test_a_prop_the_editor_does_not_know_is_red(self):
        item = self.resolve(scene(direction("field", ["unknown"])))["props"][0]
        self.assertEqual((item["id"], item["status"]), (None, "unresolved"))

    def test_poses(self):
        pose = lambda wanted: self.resolve(scene(direction("field", people=[("rafi", wanted, "calm")])))["characters"]["rafi"]["pose"]
        self.assertEqual(pose("think_chin")["status"], "ok")
        self.assertEqual((pose("walk_side")["id"], pose("walk_side")["status"]), ("walk", "review"))
        self.assertEqual((pose("unknown")["id"], pose("unknown")["status"]), ("stand", "review"))
        self.assertEqual(pose("turn_back")["status"], "unresolved")
        laugh = self.resolve(scene(direction("field", people=[("rafi", "laugh", "unknown")])))["characters"]["rafi"]
        self.assertEqual((laugh["pose"]["id"], laugh["expression"]["id"]), ("stand", "happy"))  # a laugh is a face on a standing body

    def test_a_face_that_is_not_given_follows_the_scene(self):
        face = self.resolve(scene(direction("field", people=[("rafi", "stand", "unknown")])))["characters"]["rafi"]["expression"]
        self.assertEqual((face["id"], face["status"]), ("calm", "ok"))

    def test_a_symbol_without_a_picture_is_yellow_never_red(self):
        missing = self.resolve(scene(direction("field", metaphor="split_road")))["metaphor"]
        self.assertEqual((missing["id"], missing["status"]), (None, "review"))
        drawn = self.resolve(scene(direction("field", metaphor="puppet_strings")))["metaphor"]
        self.assertEqual((drawn["id"], drawn["status"]), ("puppet_strings", "ok"))

    def test_someone_who_writes_gets_a_desk_that_is_reported_as_implied(self):
        report = self.resolve(scene(direction("bedroom", people=[("rafi", "write_type", "calm")])))
        self.assertEqual(report["draw_props"], ["desk"])
        self.assertEqual(report["props"][0]["source"], "implied")
        self.assertEqual(self.resolve(scene(direction("bedroom", ["desk"], [("rafi", "write_type", "calm")])))["draw_props"], ["desk"])

    def test_a_scene_without_director_tags_is_read_by_keywords_and_marked_as_a_guess(self):
        guessed = self.resolve(scene(None, location="by the river"))
        self.assertEqual((guessed["location"]["id"], guessed["location"]["status"], guessed["location"]["source"]), ("river", "review", "legacy"))
        nothing = self.resolve(scene(None, location="zzz"))
        self.assertEqual((nothing["location"]["status"], nothing["background"]), ("unresolved", "field"))  # the old field stays for old storyboards
        self.assertFalse(nothing["v2"])

    def test_your_choice_beats_the_story_and_is_always_green(self):
        report = self.resolve(scene(direction("kitchen")), {"background": "living_room"})
        self.assertEqual((report["location"]["id"], report["location"]["status"], report["location"]["source"]), ("living_room", "ok", "override"))
        self.assertEqual(report["automatic_background"], "unresolved")  # what the story alone gave stays known
        upload = self.resolve(scene(direction("kitchen")), {"background": "custom:abc"}, {"abc": "background"})["location"]
        self.assertEqual((upload["id"], upload["source"]), ("custom", "upload"))
        removed = self.resolve(scene(direction("kitchen")), {"background": "custom:abc"}, {})["location"]
        self.assertEqual(removed["status"], "unresolved")  # the upload is gone, so the story's own answer is back

    def test_the_summary_is_the_worst_item(self):
        people = [("rafi", "stand", "calm")]
        self.assertEqual(self.resolve(scene(direction("library", people=people), time="afternoon"))["summary"]["status"], "ok")
        self.assertEqual(self.resolve(scene(direction("kitchen", people=people)))["summary"]["status"], "unresolved")
        self.assertEqual(self.resolve(scene(direction("village_yard", people=people), time="morning"))["summary"]["status"], "review")
        self.assertEqual(self.resolve(scene(direction("library"), time="afternoon"))["summary"]["status"], "review")  # a pose nobody gave

    def test_a_wall_clock_time_is_read_from_the_text(self):
        self.assertEqual(clock_time("রাত ২টা"), "2:00")
        self.assertEqual(clock_time("at 7:30pm"), "7:30")
        self.assertEqual(clock_time("12am"), "12:00")
        self.assertIsNone(clock_time("no time here"))
        self.assertIsNone(clock_time("25টা"))


class PlacementTests(unittest.TestCase):
    def test_an_unresolved_place_is_drawn_as_the_placeholder(self):
        comp = compose(scene(direction("kitchen")))
        self.assertEqual(comp["background"]["id"], "unresolved")
        self.assertEqual(comp["resolution"]["summary"]["status"], "unresolved")

    def test_the_directors_pose_and_face_reach_the_character(self):
        person = compose(scene(direction("study_room", people=[("rafi", "think_chin", "pensive")])))["characters"][0]
        self.assertEqual((person["pose"], person["expression"]), ("think_chin", "pensive"))

    def test_your_pose_choice_still_wins(self):
        person = compose(scene(direction("study_room", people=[("rafi", "think_chin", "pensive")])), overrides={"characters": {"rafi": {"pose": "stand"}}})["characters"][0]
        self.assertEqual(person["pose"], "stand")

    def test_a_wall_clock_shows_the_time_the_story_says(self):
        comp = compose(scene(direction("rooftop", ["wall_clock"]), narration="রাত ২টা"))
        self.assertEqual([p.get("state") for p in comp["props"] if p["id"] == "wall_clock"], ["2:00"])

    def test_small_things_sit_on_the_desk_in_front_of_the_writer(self):
        comp = compose(scene(direction("bedroom", ["laptop", "notebook"], [("rafi", "write_type", "calm")])))
        by_id = {p["id"]: p for p in comp["props"]}
        desk, top = by_id["desk"], by_id["desk"]["y"] - registry.UNIT_SIZE["desk"][1] * by_id["desk"]["scale"]
        self.assertEqual(desk["layer"], "front")
        self.assertEqual(desk["x"], comp["characters"][0]["x"])
        for small in ("laptop", "notebook"):
            self.assertAlmostEqual(by_id[small]["y"], top + 2, delta=0.2)
            self.assertEqual(by_id[small]["layer"], "front")
        self.assertNotEqual(by_id["laptop"]["x"], by_id["notebook"]["x"])

    def test_small_things_sit_on_the_desk_a_place_draws_into_its_background(self):
        comp = compose(scene(direction("study_room", ["laptop"], [("rafi", "stand", "calm")])))
        laptop = comp["props"][0]
        x_from, x_to, lift = registry.BUILTIN_SURFACE["study_room"]
        self.assertTrue(x_from * 1920 <= laptop["x"] <= x_to * 1920)

    def test_every_new_prop_lands_inside_the_frame_in_both_shapes(self):
        for aspect, (w, h) in (("16:9", (1920, 1080)), ("9:16", (1080, 1920))):
            for prop_id in registry.PROP_LAYOUT:
                comp = compose(scene(direction("field", [prop_id], [("rafi", "stand", "calm")])), aspect)
                placed = next(p for p in comp["props"] if p["id"] == prop_id)
                width = registry.UNIT_SIZE[prop_id][0] * placed["scale"]
                self.assertTrue(0 <= placed["x"] - width / 2 + 1 and placed["x"] + width / 2 <= w + 1, (aspect, prop_id, placed))
                self.assertTrue(0 < placed["y"] <= h, (aspect, prop_id))

    def test_the_old_props_keep_their_slots(self):
        comp = compose(scene(None, location="river bank", present=("rafi",)))
        self.assertEqual(comp["background"]["id"], "river")

    def test_a_symbol_is_drawn_into_its_layer(self):
        sc = scene(direction("street_night", people=[("rafi", "stand", "worried")], metaphor="crowd_silhouettes_speech"))
        comp = compose(sc)
        self.assertEqual(comp["metaphor"], {"id": "crowd_silhouettes_speech"})
        with_symbol = render_frame(comp, plan_motion(sc, None, 1920, 1080))
        comp["metaphor"] = None
        self.assertGreater(len(with_symbol), len(render_frame(comp, plan_motion(sc, None, 1920, 1080))) + 500)

    def test_weather_comes_from_the_directors_tag_for_v2_scenes(self):
        self.assertEqual(compose(scene(direction("field", weather="rain")))["weather"], "rain")
        self.assertEqual(compose(scene(direction("field", weather="clear")))["weather"], "none")
        self.assertEqual(compose(scene(direction("field", weather="rain")), overrides={"weather": "fog"})["weather"], "fog")


# The table of the `my life my rules` story in part 6 of the update plan, written as the director's tags. It is
# the plan's draft read from screenshots, not the story's own text; the real story is checked with
# `python -m tools.eval_story` once its text is in the golden folder.
GOLDEN_TABLE = [
    ("city_skyline_night", "night", ["moon"], [("rafi", "stand", "tired")], None),
    ("bedroom", "night", ["wall_clock"], [("rafi", "stand", "tired")], None),
    ("bedroom_window", "night", ["window_frame", "moon"], [("rafi", "sit_window", "pensive")], None),
    ("street_night", "night", [], [("rafi", "stand", "worried")], "crowd_silhouettes_speech"),
    ("street_night", "night", [], [("rafi", "stand", "sad")], "puppet_strings"),
    ("classroom", "morning", ["chalkboard"], [("rafi", "stand", "tense")], "queue_same_path"),
    ("university_campus", "afternoon", [], [("rafi", "walk_side", "tense")], "queue_same_path"),
    ("office", "afternoon", ["desk", "laptop"], [("rafi", "write_type", "tense")], "queue_same_path"),
    ("stage", "evening", [], [("rafi", "stand", "pensive")], "mask_and_stage"),
    ("bedroom", "night", ["notebook"], [("rafi", "think_chin", "pensive")], "blank_notebook"),
    ("tea_stall", "evening", ["tea_cup", "bench"], [("rafi", "stand", "calm"), ("friend", "talk_gesture", "calm")], None),
    ("tea_stall", "evening", [], [("rafi", "stand", "hopeful"), ("friend", "stand", "worried")], "split_road"),
    ("bedroom", "morning", ["desk", "notebook"], [("rafi", "write_type", "hopeful")], None),
    ("study_room", "afternoon", ["laptop", "book", "wall_clock"], [("rafi", "write_type", "determined")], None),
    ("street_day", "afternoon", [], [("rafi", "stand", "tense")], "crowd_silhouettes_speech"),
    ("park", "morning", [], [("rafi", "walk_side", "calm")], None),
]


class GoldenTableTests(unittest.TestCase):
    def reports(self):
        for place, time, props, people, symbol in GOLDEN_TABLE:
            sc = scene(direction(place, props, people, symbol), time=time, present=[c for c, _, _ in people])
            yield resolve_scene(STORY, sc, {}, {}, VOCAB)

    def test_every_place_and_prop_of_the_golden_table_has_a_picture(self):
        reports = list(self.reports())
        places = [r["location"]["status"] for r in reports]
        props = [p["status"] for r in reports for p in r["props"]]
        self.assertEqual(set(places), {"ok"})  # 100% of the places have their own picture
        self.assertEqual(set(props), {"ok"})  # and 100% of the props
        self.assertFalse([r for r in reports if r["summary"]["red"]])  # nothing is red, so nothing blocks approval

    def test_the_symbols_are_drawn_except_the_ones_we_say_are_not(self):
        symbols = [r["metaphor"] for r in self.reports() if r["metaphor"]]
        missing = {m["wanted"] for m in symbols if m["id"] is None}
        self.assertEqual(missing, {"mask_and_stage", "split_road"})
        self.assertEqual(len([m for m in symbols if m["id"]]), 7)  # drawn, counting each use (9 asked for, 2 have no picture)
        self.assertTrue(all(m["status"] == "review" for m in symbols if m["id"] is None))  # yellow, not red

    def test_the_same_person_looks_the_same_in_every_scene(self):
        looks = []
        for place, time, props, people, symbol in GOLDEN_TABLE:
            comp = compose(scene(direction(place, props, people, symbol), time=time, present=["rafi"]))
            looks.append(json.dumps(comp["characters"][0]["profile"], sort_keys=True))
        self.assertEqual(len(set(looks)), 1)

    def test_every_scene_of_the_table_draws_in_both_shapes(self):
        for aspect in ("16:9", "9:16"):
            for place, time, props, people, symbol in GOLDEN_TABLE:
                sc = scene(direction(place, props, people, symbol), time=time, present=[c for c, _, _ in people])
                comp = compose(sc, aspect)
                ET.fromstring(render_frame(comp, plan_motion(sc, None, comp["canvas"]["width"], comp["canvas"]["height"])))


class SceneGraphTests(unittest.TestCase):
    def test_uid_is_stable_and_order_is_separate(self):
        self.assertEqual(uid_for("scene-002"), "sc_002")
        sc = scene(direction("bedroom_window", ["wall_clock", "moon"], [("rafi", "sit_window", "pensive")], metaphor="blank_notebook"), narration="রাত ২টা")
        graph = build_scene_graph(sc, compose(sc), 7)
        self.assertEqual((graph.uid, graph.order), ("sc_002", 7))

    def test_the_graph_says_what_was_asked_and_what_is_drawn(self):
        sc = scene(direction("bedroom_window", ["wall_clock", "moon"], [("rafi", "sit_window", "pensive")], metaphor="blank_notebook"), narration="রাত ২টা")
        graph = build_scene_graph(sc, compose(sc), 2)
        self.assertEqual((graph.setting.location, graph.setting.location_art, graph.setting.indoor), ("bedroom_window", "bedroom_window", True))
        self.assertEqual(graph.metaphor, "blank_notebook")
        self.assertEqual((graph.characters[0].pose, graph.characters[0].pose_art, graph.characters[0].position), ("sit_window", "sit_window", "center"))
        self.assertEqual({(p.id, p.slot) for p in graph.props}, {("wall_clock", "wall"), ("moon", "sky")})
        self.assertEqual([p.state for p in graph.props if p.id == "wall_clock"], ["2:00"])
        self.assertEqual(graph.status, "ok")
        self.assertEqual(graph.text.narration, "রাত ২টা")  # copied from the storyboard

    def test_problems_become_flags_and_the_status_follows(self):
        sc = scene(direction("kitchen"))
        graph = build_scene_graph(sc, compose(sc), 1)
        self.assertEqual(graph.status, "unresolved")
        self.assertEqual(graph.setting.location_art, None)
        self.assertTrue(any(flag.startswith("location:") for flag in graph.flags))
        json.dumps(graph.model_dump())  # plain data


class CoverageGateTests(unittest.TestCase):
    def board(self, *scenes):
        return {**STORY, "scenes": list(scenes)}

    def test_a_missing_place_blocks_with_a_message_the_user_can_act_on(self):
        problems = visual_problems(self.board(scene(direction("kitchen"))))
        self.assertEqual(len(problems), 1)
        self.assertIn("Scene 1", problems[0])
        self.assertIn("kitchen", problems[0])
        self.assertIn("Visual tab", problems[0])
        self.assertIn("nearest pictures", problems[0])

    def test_unknown_place_and_pose_and_prop_are_each_a_problem(self):
        problems = visual_problems(self.board(scene(direction("unknown", ["unknown"], [("rafi", "turn_back", "calm")]))))
        self.assertEqual(len(problems), 3)

    def test_yellow_does_not_block(self):
        self.assertEqual(visual_problems(self.board(scene(direction("village_yard", people=[("rafi", "walk_side", "calm")]), time="morning"))), [])

    def test_choosing_a_picture_removes_the_problem(self):
        board = self.board(scene(direction("kitchen")))
        self.assertEqual(visual_problems(board, {"scene-002": {"background": "living_room"}}), [])

    def test_a_storyboard_without_director_tags_is_not_judged(self):
        self.assertEqual(visual_problems(self.board(scene(None, location="zzz"))), [])

    def test_scenes_are_numbered_by_their_place_in_the_story(self):
        problems = visual_problems(self.board(scene(direction("library"), time="afternoon", scene_id="scene-001"), scene(direction("kitchen"), scene_id="scene-002")))
        self.assertTrue(problems[0].startswith("Scene 2"))


@unittest.skipIf(TestClient is None, "fastapi, pydantic and httpx are required")
class Phase11ApiTests(unittest.TestCase):
    def setUp(self):
        from api_helpers import analyze
        from fakes import FakeLLM, valid_story_json
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db_path = Path(tmp.name) / "api.sqlite3"
        init_db(self.db_path)
        settings = Settings(database_path=self.db_path, ollama_base_url="http://unused", ollama_model="fake-model",
                            ollama_timeout_seconds=1, ollama_num_ctx=1024, llm_max_retries=1, cors_origins=(),
                            frames_dir=Path(tmp.name) / "frames")
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_llm] = lambda: FakeLLM([valid_story_json()])
        self.client = TestClient(app)
        project = self.client.post("/api/projects", json={"title": "T", "story_text": "A boy crosses a river.", "language": "en"}).json()
        self.assertEqual(analyze(self.client, project["id"])["status"], "succeeded")
        self.project_id = project["id"]

    def tag_scenes(self, location):
        """Give the stored storyboard director tags, the way the story engine v2 does."""
        conn = connect(self.db_path)
        try:
            board = projects_repo.get_project(conn, self.project_id)["storyboard"]
            for item in board["scenes"]:
                item["direction"] = direction(location, people=[(c, "stand", "calm") for c in item["characters_present"]])
            projects_repo.save_storyboard(conn, self.project_id, board)
        finally:
            conn.close()
        return board

    def test_the_visual_state_has_a_coverage_report(self):
        self.tag_scenes("library")
        state = self.client.get(f"/api/projects/{self.project_id}/visual").json()
        self.assertEqual(state["coverage"]["scenes"], len(state["scenes"]))
        self.assertEqual(state["coverage"]["kit"]["locations"]["total"], 34)
        first = state["scenes"][0]["coverage"]
        self.assertTrue(first["v2"])
        self.assertEqual(first["items"][0]["kind"], "location")
        self.assertEqual(first["items"][0]["id"], "library")

    def test_a_scene_without_tags_is_reported_as_a_guess(self):
        state = self.client.get(f"/api/projects/{self.project_id}/visual").json()
        self.assertFalse(state["scenes"][0]["coverage"]["v2"])

    def test_the_scene_graph_endpoint(self):
        board = self.tag_scenes("library")
        body = self.client.get(f"/api/projects/{self.project_id}/scene-graph").json()
        self.assertEqual(len(body["scenes"]), len(board["scenes"]))
        self.assertEqual([s["order"] for s in body["scenes"]], list(range(1, len(board["scenes"]) + 1)))
        self.assertEqual(body["scenes"][0]["setting"]["location_art"], "library")
        self.assertEqual(self.client.get("/api/projects/nope/scene-graph").status_code, 404)

    def test_a_missing_picture_blocks_approval_until_it_is_chosen(self):
        self.tag_scenes("kitchen")
        check = self.client.get(f"/api/projects/{self.project_id}/storyboard-check").json()
        self.assertFalse(check["ok"])
        self.assertTrue(any("kitchen" in p for p in check["problems"]))
        blocked = self.client.post(f"/api/projects/{self.project_id}/approve-storyboard", json={})
        self.assertEqual(blocked.status_code, 409)
        state = self.client.get(f"/api/projects/{self.project_id}/visual").json()
        for item in state["scenes"]:
            put = self.client.put(f"/api/projects/{self.project_id}/visual/scenes/{item['scene_id']}", json={"background": "living_room"})
            self.assertEqual(put.status_code, 200, put.text)
        check = self.client.get(f"/api/projects/{self.project_id}/storyboard-check").json()
        self.assertFalse(any("kitchen" in p for p in check["problems"]))

    def test_approving_anyway_still_works(self):
        self.tag_scenes("kitchen")
        ok = self.client.post(f"/api/projects/{self.project_id}/approve-storyboard", json={"accept_problems": True})
        self.assertEqual(ok.status_code, 200)

    def test_the_vocabulary_says_which_ids_have_art(self):
        body = self.client.get("/api/vocabulary").json()
        levels = {e["id"]: e["art"] for e in body["locations"]}
        self.assertEqual((levels["library"], levels["village_yard"], levels["kitchen"]), ("exact", "close", "none"))
        self.assertEqual({e["art"] for e in body["props"]}, {"exact"})


if __name__ == "__main__":
    unittest.main()
