"""Phase 13, the rest: characters that walk in and out (13.1), mood over a scene (13.2), symbol bubbles and cards (13.3),
new transitions with a whoosh (13.4), the opening punch-in and the slower ending (13.5)."""
import copy
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from render_fixtures import Env, compositions_for, fake_voice_state, project_dict, three_scene_story
from app.render_engine.captions import build_cards_ass
from app.render_engine.frames import XFADE, scene_svg, xfade_argument
from app.render_engine.package import validate_package
from app.schemas.story import LLM_TRANSITIONS, Transition
from app.story_engine.prompts import system_prompt
from app.schemas.story import Language
from app.story_engine.vocab import load_vocabulary
from app.timeline_engine.effects import place_effects
from app.timeline_engine.settings import SettingsError, clean_settings
from app.timeline_engine.timeline import (
    END_CARD_HOLD_SECONDS, END_HOLD_SECONDS, FADE_IN_SECONDS, FADE_OUT_SECONDS, POLISH_END_HOLD_SECONDS,
    POLISH_FADE_IN_SECONDS, POLISH_FADE_OUT_SECONDS, build_timeline,
)
from app.visual_engine import polish as P
from app.visual_engine.motion import TRANSITION_SECONDS
from app.visual_engine.raster import FrameRasterizer
from app.visual_engine.rig import poses_for
from app.visual_engine.svg import render_frame

BENGALI_FONT = Path(__file__).resolve().parents[3] / "assets" / "fonts" / "HindSiliguri-Regular.ttf"
HAS_FFMPEG = subprocess.run(["ffmpeg", "-version"], capture_output=True).returncode == 0
READY = HAS_FFMPEG and FrameRasterizer().available()
KNOWN = load_vocabulary().ids("sfx")


def person(cid="nila", x=960.0, pose="stand"):
    return {"id": cid, "x": x, "pose": pose}


class StagingPlanTests(unittest.TestCase):
    def test_a_character_who_is_new_arrives_and_one_who_is_not_in_the_next_scene_leaves(self):
        plan = P.plan_staging(["a", "b"], ["a"], ["b"])
        self.assertEqual(plan, {"enter": ["b"], "exit": ["a"]})

    def test_the_first_scene_has_no_arrivals_and_the_last_no_departures(self):
        self.assertEqual(P.plan_staging(["a", "b"], None, ["a"])["enter"], [])
        self.assertEqual(P.plan_staging(["a", "b"], ["a"], None)["exit"], [])

    def test_only_the_first_scene_has_the_hook(self):
        first = P.plan_polish(["a"], None, ["a"], first=True, lines=[], on_screen=["a"], main_character="a")
        later = P.plan_polish(["a"], ["a"], None, first=False, lines=[], on_screen=["a"], main_character="a")
        self.assertTrue(first["hook"])
        self.assertFalse(later["hook"])


class BubblePlanTests(unittest.TestCase):
    def line(self, text, kind="dialogue", speaker="nila", start=2.0, end=4.0):
        return {"kind": kind, "speaker_id": speaker, "text": text, "start": start, "end": end}

    def test_a_question_in_dialogue_is_a_speech_bubble_over_the_speaker_as_the_line_begins(self):
        [b] = P.bubbles_from_lines([self.line("Where are you going?")], ["nila", "rafi"], main_character="rafi")
        self.assertEqual((b["type"], b["icon"], b["character_id"], b["start"]), ("speech", "question", "nila", 2.0))

    def test_an_exclamation_gets_an_exclamation_bubble(self):
        [b] = P.bubbles_from_lines([self.line("Stop!")], ["nila"], main_character="nila")
        self.assertEqual(b["icon"], "exclaim")

    def test_a_question_in_the_narration_is_a_thought_bubble_over_the_main_character_near_its_end(self):
        [b] = P.bubbles_from_lines([self.line("What does she want?", kind="narration", speaker="narrator", start=1.0, end=6.0)],
                                   ["nila"], main_character="nila")
        self.assertEqual((b["type"], b["character_id"]), ("thought", "nila"))
        self.assertGreater(b["start"], 1.0)           # not at the start of a long line: with the last words
        self.assertLessEqual(b["start"], 6.0 - 1.0)

    def test_a_plain_sentence_and_an_absent_speaker_get_nothing(self):
        self.assertEqual(P.bubbles_from_lines([self.line("It was night.")], ["nila"], main_character="nila"), [])
        self.assertEqual(P.bubbles_from_lines([self.line("Why?", speaker="ghost")], ["nila"], main_character="nila"), [])
        self.assertEqual(P.bubbles_from_lines([self.line("Why?", kind="narration", speaker="narrator")], [], main_character=None), [])

    def test_the_bengali_question_mark_counts_too(self):
        [b] = P.bubbles_from_lines([self.line("তুমি কোথায় যাচ্ছ?")], ["nila"], main_character="nila")
        self.assertEqual(b["icon"], "question")

    def test_a_bubble_pops_then_holds_then_shrinks_and_is_nothing_outside_its_time(self):
        self.assertEqual(P.bubble_pop(2.0, 4.0, 1.9), 0.0)
        self.assertEqual(P.bubble_pop(2.0, 4.0, 4.0), 0.0)
        self.assertEqual(P.bubble_pop(2.0, 4.0, 3.0), 1.0)
        self.assertGreater(max(P.bubble_pop(2.0, 4.0, 2.0 + k / 100) for k in range(1, 28)), 1.0)  # a little overshoot
        self.assertLess(P.bubble_pop(2.0, 4.0, 3.95), 1.0)
        self.assertEqual(P.bubble_svg({"type": "speech", "icon": "question"}, 0, 0, 0.0), "")


class MovementTests(unittest.TestCase):
    PLAN = {"enter": ["nila"], "exit": ["rafi"]}

    def test_without_a_plan_nobody_moves(self):
        self.assertEqual(P.stage_state(person(), None, 0.0, 5.0, 1920), {"dx": 0.0, "dy": 0.0, "walking": False})

    def test_an_arriving_character_walks_in_from_the_nearest_edge_and_stops_at_their_place(self):
        left = [P.stage_state(person(x=300), self.PLAN, t, 6.0, 1920) for t in (0.0, 0.45, P.ARRIVAL_SECONDS, 3.0)]
        self.assertLess(left[0]["dx"], 0)                      # starts to the left of the place
        self.assertLess(abs(left[1]["dx"]), abs(left[0]["dx"]))  # and comes closer
        self.assertEqual((left[2]["dx"], left[2]["walking"]), (0.0, False))
        self.assertEqual(left[3]["dx"], 0.0)
        right = P.stage_state(person(x=1600), self.PLAN, 0.0, 6.0, 1920)
        self.assertGreater(right["dx"], 0)
        self.assertTrue(left[0]["walking"])

    def test_a_character_who_leaves_walks_out_during_the_last_moments(self):
        leaving = person("rafi", x=1500)
        self.assertEqual(P.stage_state(leaving, self.PLAN, 3.0, 6.0, 1920)["dx"], 0.0)
        end = P.stage_state(leaving, self.PLAN, 6.0, 6.0, 1920)
        self.assertGreater(end["dx"], 0)
        self.assertTrue(end["walking"])
        self.assertAlmostEqual(end["dx"], P.TRAVEL_SHARE * 1920, places=3)

    def test_someone_who_sits_does_not_slide_in_they_settle_down_a_little(self):
        sitter = person(pose="sit_chair")
        dips = [P.stage_state(sitter, self.PLAN, t / 20, 6.0, 1920) for t in range(0, 12)]
        self.assertTrue(all(d["dx"] == 0.0 and not d["walking"] for d in dips))
        self.assertGreater(max(d["dy"] for d in dips), 3.0)
        self.assertEqual(P.stage_state(sitter, self.PLAN, 1.0, 6.0, 1920)["dy"], 0.0)

    def test_a_glance_is_small_brief_and_different_for_each_character(self):
        values = [P.glance(0.3, t / 10) for t in range(0, 300)]
        self.assertLessEqual(max(abs(v) for v in values), 7.0 + 1e-9)
        self.assertGreater(sum(1 for v in values if v == 0.0), 150)   # most of the time the head is still
        self.assertGreater(max(abs(v) for v in values), 3.0)          # but it does turn
        self.assertNotEqual([P.glance(0.1, t / 10) for t in range(100)], [P.glance(0.7, t / 10) for t in range(100)])

    def test_the_walking_clip_is_used_while_arriving_and_a_quiet_character_glances(self):
        comp = compositions_for(three_scene_story())["scene-001"]["composition"]
        who = comp["characters"][0]["id"]
        plan = {"enter": [who], "exit": [], "hook": False, "bubbles": []}
        walking = poses_for(comp, "calm", [], video_time=0.2, scene_time=0.2, polish=plan, scene_seconds=6.0)[who]
        standing = poses_for(comp, "calm", [], video_time=0.2, scene_time=0.2)[who]
        self.assertNotEqual(walking, standing)
        self.assertGreater(max(walking["leg_l"], walking["leg_r"]), 3.0)
        # with no plan the pose is what it was in Phase 12, at any time
        for t in (0.0, 1.3, 4.7):
            self.assertEqual(poses_for(comp, "calm", [], video_time=t, scene_time=t),
                             poses_for(comp, "calm", [], video_time=t, scene_time=t, polish=None))


class MoodAndCameraTests(unittest.TestCase):
    def test_sadness_drains_colour_as_the_scene_goes_on(self):
        a, b = P.mood_layers("sad", 0.0, 0, 100, 100), P.mood_layers("sad", 1.0, 0, 100, 100)
        self.assertEqual(a["wash"][1], 0.0)
        self.assertGreater(b["wash"][1], 0.1)

    def test_hope_brightens(self):
        self.assertEqual(P.mood_layers("hopeful", 0.0, 0, 10, 10)["glow"], 0.0)
        self.assertGreater(P.mood_layers("hopeful", 1.0, 0, 10, 10)["glow"], 0.2)

    def test_tension_pulses_and_a_neutral_scene_changes_nothing(self):
        pulses = {P.mood_layers("tense", 0.5, t / 10, 10, 10)["vignette"] for t in range(0, 20)}
        self.assertGreater(max(pulses) - min(pulses), 0.03)
        for emotion in ("neutral", "calm", "happy", "angry", "determined", "surprised"):
            self.assertEqual(P.mood_layers(emotion, 1.0, 0.3, 10, 10), {"wash": None, "glow": 0.0, "vignette": 0.0}, emotion)
        self.assertEqual(P.mood_svg("neutral", 0.5, 0.0, 100, 100, 0.18), ("", 0.18))

    def test_only_fear_shakes_the_camera_and_only_a_little(self):
        self.assertEqual(P.shake("calm", 1.234), (0.0, 0.0))
        moves = [P.shake("fearful", t / 50) for t in range(100)]
        self.assertGreater(max(abs(x) for x, _ in moves), 1.0)
        self.assertLess(max(max(abs(x), abs(y)) for x, y in moves), 6.0)

    def test_the_first_picture_starts_closer_and_settles_in_about_a_second(self):
        plan = {"hook": True}
        self.assertAlmostEqual(P.hook_scale(plan, 0.0), 1.0 + P.HOOK_EXTRA_SCALE)
        self.assertEqual(P.hook_scale(plan, P.HOOK_SECONDS), 1.0)
        self.assertGreater(P.hook_scale(plan, 0.3), P.hook_scale(plan, 0.8))
        self.assertEqual(P.hook_scale({"hook": False}, 0.0), 1.0)
        self.assertEqual(P.hook_scale(None, 0.0), 1.0)


class DrawingTests(unittest.TestCase):
    def frame(self, polish=None, t=0.0, emotion=None, seconds=6.0, **extra):
        data = compositions_for(three_scene_story())["scene-001"]
        comp = copy.deepcopy(data["composition"])
        if emotion:
            comp["emotion"] = emotion
        return comp, render_frame(comp, data["motion"], progress=t / seconds, idle_seconds=t, polish=polish, video_time=t,
                                  scene_seconds=seconds, **extra)

    def test_without_a_polish_plan_the_frame_is_the_one_phase_12_drew(self):
        _, plain = self.frame()
        _, with_none = self.frame(polish=None)
        self.assertEqual(plain, with_none)
        self.assertNotIn("data-bubble", plain)

    def test_every_polished_frame_is_valid_xml(self):
        comp, _ = self.frame()
        who = comp["characters"][0]["id"]
        plan = {"enter": [who], "exit": [], "hook": True,
                "bubbles": [{"type": "speech", "icon": "question", "character_id": who, "start": 0.0, "end": 3.0},
                            {"type": "thought", "icon": "exclaim", "character_id": who, "start": 3.0, "end": 5.0}]}
        for emotion in ("sad", "hopeful", "fearful", "tense"):
            for t in (0.0, 0.5, 2.0, 4.0):
                _, svg = self.frame(plan, t, emotion)
                ET.fromstring(svg)

    def test_an_arriving_character_is_drawn_away_from_their_place_and_then_at_it(self):
        comp, _ = self.frame()
        who = comp["characters"][0]["id"]
        plan = {"enter": [who], "exit": [], "hook": False, "bubbles": []}
        _, early = self.frame(plan, 0.0, "neutral")   # a neutral scene: the mood layers add nothing
        _, late = self.frame(plan, 3.0, "neutral")
        _, plain = self.frame(None, 3.0, "neutral")
        self.assertNotEqual(early, late)
        self.assertEqual(late, plain)   # once arrived, exactly as an unpolished frame

    def test_the_opening_picture_is_drawn_closer_and_settles_by_the_end_of_the_hook(self):
        hook = {"enter": [], "exit": [], "hook": True, "bubbles": []}
        plain = {"enter": [], "exit": [], "hook": False, "bubbles": []}
        self.assertNotEqual(self.frame(hook, 0.0, "neutral")[1], self.frame(plain, 0.0, "neutral")[1])
        self.assertEqual(self.frame(hook, P.HOOK_SECONDS + 0.5, "neutral")[1], self.frame(plain, P.HOOK_SECONDS + 0.5, "neutral")[1])

    def test_a_bubble_shows_only_while_it_is_due(self):
        comp, _ = self.frame()
        who = comp["characters"][0]["id"]
        plan = {"enter": [], "exit": [], "hook": False,
                "bubbles": [{"type": "speech", "icon": "question", "character_id": who, "start": 1.0, "end": 3.0}]}
        self.assertNotIn("data-bubble", self.frame(plan, 0.5)[1])
        self.assertIn('data-bubble="speech"', self.frame(plan, 2.0)[1])
        self.assertNotIn("data-bubble", self.frame(plan, 3.5)[1])

    def test_a_sad_scene_looks_different_at_its_end_than_at_its_start_with_polish_only(self):
        plan = {"enter": [], "exit": [], "hook": False, "bubbles": []}
        start, end = self.frame(plan, 0.0, "sad")[1], self.frame(plan, 5.9, "sad")[1]
        self.assertNotEqual(start.count("#7f8794"), end.count("#7f8794"))
        plain_start, plain_end = self.frame(None, 0.0, "sad")[1], self.frame(None, 5.9, "sad")[1]
        self.assertNotIn("#7f8794", plain_start + plain_end)

    @unittest.skipUnless(READY, "needs FFmpeg with librsvg")
    def test_a_polished_frame_draws_with_the_real_rasterizer(self):
        comp, _ = self.frame()
        who = comp["characters"][0]["id"]
        plan = {"enter": [who], "exit": [], "hook": True,
                "bubbles": [{"type": "thought", "icon": "question", "character_id": who, "start": 0.0, "end": 3.0}]}
        _, svg = self.frame(plan, 0.6, "hopeful")
        png = FrameRasterizer().svg_to_png(svg)
        self.assertEqual(png[:4], b"\x89PNG")


class TimelineTests(unittest.TestCase):
    def build(self, **changes):
        story = three_scene_story()
        settings = clean_settings(changes)
        return build_timeline(project_dict(story), fake_voice_state(story, [6.0, 5.0, 4.0]), compositions_for(story), settings)

    def test_polish_opens_quickly_and_ends_slowly(self):
        on, off = self.build(), self.build(polish=False)
        self.assertEqual((on["fade_in_seconds"], on["fade_out_seconds"]), (POLISH_FADE_IN_SECONDS, POLISH_FADE_OUT_SECONDS))
        self.assertEqual((off["fade_in_seconds"], off["fade_out_seconds"]), (FADE_IN_SECONDS, FADE_OUT_SECONDS))
        self.assertLess(POLISH_FADE_IN_SECONDS, FADE_IN_SECONDS)
        self.assertGreater(POLISH_FADE_OUT_SECONDS, FADE_OUT_SECONDS)
        self.assertEqual(on["duration_seconds"], 15.0 + POLISH_END_HOLD_SECONDS)
        self.assertEqual(off["duration_seconds"], 15.0 + END_HOLD_SECONDS)

    def test_a_timeline_without_polish_has_no_trace_of_it(self):
        off = self.build(polish=False, title_card=True, end_card_text="Thank you")
        self.assertNotIn("polish", off["settings"])
        self.assertNotIn("cards", off["tracks"])

    def test_no_cards_unless_asked_for(self):
        self.assertNotIn("cards", self.build()["tracks"])

    def test_the_title_card_shows_at_the_start_and_the_end_card_after_the_last_word(self):
        tl = self.build(title_card=True, end_card_text="  Be kind \n to yourself  ")
        title, end = tl["tracks"]["cards"]
        self.assertEqual((title["kind"], title["text"]), ("title", "River"))
        self.assertLess(title["start"], 0.5)
        self.assertLessEqual(title["end"], 3.0)
        self.assertEqual((end["kind"], end["text"]), ("end", "Be kind to yourself"))   # white space tidied, words untouched
        self.assertGreaterEqual(end["start"], tl["narration_seconds"])
        self.assertLessEqual(end["end"], tl["duration_seconds"])
        self.assertEqual(tl["duration_seconds"], 15.0 + END_CARD_HOLD_SECONDS)  # long enough to read

    def test_the_end_card_text_is_checked(self):
        self.assertEqual(clean_settings({"end_card_text": "  a   b "})["end_card_text"], "a b")
        with self.assertRaisesRegex(SettingsError, "160"):
            clean_settings({"end_card_text": "x" * 161})
        with self.assertRaisesRegex(SettingsError, "end_card_text"):
            clean_settings({"end_card_text": 5})
        for key in ("polish", "title_card"):
            with self.assertRaisesRegex(SettingsError, key):
                clean_settings({key: "yes"})


class TransitionTests(unittest.TestCase):
    def test_the_person_can_choose_whip_zoom_and_flash_but_the_model_does_not(self):
        for name in ("whip", "zoom", "flash"):
            self.assertIn(name, TRANSITION_SECONDS)
            self.assertIn(name, XFADE)
            self.assertIn(Transition(name), Transition)
            self.assertNotIn(Transition(name), LLM_TRANSITIONS)
        allowed = system_prompt(Language.EN).split("Allowed values:")[1].split("- transition:")[1].split("\n")[0].strip()
        self.assertEqual(allowed, "cut, fade, dissolve, slide")   # the prompt (and so the language model's cache) is as it was

    def test_a_whip_is_the_quickest_transition(self):
        self.assertEqual(min((v for k, v in TRANSITION_SECONDS.items() if k != "cut")), TRANSITION_SECONDS["whip"])

    @unittest.skipUnless(HAS_FFMPEG, "needs FFmpeg")
    def test_this_ffmpeg_has_every_xfade_effect_we_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            for kind in sorted(set(XFADE.values())):
                out = Path(tmp) / f"{kind}.mp4"
                result = subprocess.run(
                    ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=64x64:d=1:r=10", "-f", "lavfi", "-i",
                     "color=c=blue:s=64x64:d=1:r=10", "-filter_complex",
                     f"[0:v][1:v]xfade={xfade_argument(kind)}:duration=0.5:offset=0.5",
                     "-pix_fmt", "yuv420p", str(out)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, f"{kind}: {result.stderr[-200:]}")

    @unittest.skipUnless(HAS_FFMPEG, "needs FFmpeg")
    def test_no_transition_passes_through_a_flat_frame_in_the_middle(self):
        """The frame check of the finished video flagged FFmpeg's own `zoomin` for exactly this; every transition we
        offer has to keep a picture (and its contrast) all the way through."""
        from PIL import Image, ImageStat
        with tempfile.TemporaryDirectory() as tmp:
            for kind in sorted(set(XFADE.values()) - {"fadeblack", "fadewhite"}):   # these two go through a colour on purpose
                out = Path(tmp) / f"{kind}.png"
                result = subprocess.run(
                    ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:d=1:r=10", "-f", "lavfi", "-i",
                     "testsrc2=s=320x180:d=1:r=10,hue=h=120", "-filter_complex",
                     f"[0:v][1:v]xfade={xfade_argument(kind)}:duration=0.6:offset=0.2,select='eq(n,5)'", "-frames:v", "1", str(out)],
                    capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, f"{kind}: {result.stderr[-200:]}")
                spread = max(ImageStat.Stat(Image.open(out).convert("RGB")).stddev)
                self.assertGreater(spread, 25.0, f"{kind} is flat in the middle ({spread:.1f})")

    def test_the_zoom_expression_pushes_in_on_both_pictures(self):
        from app.render_engine.frames import zoom_through_expr
        expr = zoom_through_expr()
        self.assertIn("a0(", expr)
        self.assertIn("b0(", expr)
        self.assertIn("(1+0.6*(1-P))", expr)   # the leaving picture grows as the transition runs
        self.assertIn("(1+0.6*P)", expr)       # the arriving one settles


class WhooshTests(unittest.TestCase):
    SCENES = [{"id": "scene-001", "start": 0.0, "end": 4.0, "visual_start": 0.0, "transition_in": {"type": "cut", "seconds": 0.0}},
              {"id": "scene-002", "start": 4.0, "end": 8.0, "visual_start": 3.9, "transition_in": {"type": "whip", "seconds": 0.3}},
              {"id": "scene-003", "start": 8.0, "end": 12.0, "visual_start": 7.8, "transition_in": {"type": "fade", "seconds": 0.6}},
              {"id": "scene-004", "start": 12.0, "end": 16.0, "visual_start": 11.8, "transition_in": {"type": "zoom", "seconds": 0.5}}]

    def test_a_whip_or_zoom_gets_a_whoosh_on_the_cut_only_when_asked_to(self):
        lib = {"whoosh": "whoosh.wav"}
        clips, missing = place_effects(self.SCENES, {}, lib, KNOWN, auto_whoosh=True)
        self.assertEqual([(c["sfx"], c["start"]) for c in clips], [("whoosh", 3.9), ("whoosh", 11.8)])
        self.assertEqual(missing, [])
        self.assertEqual(place_effects(self.SCENES, {}, lib, KNOWN)[0], [])   # as before without the flag

    def test_a_scene_that_already_asks_for_a_whoosh_does_not_get_two(self):
        clips, _ = place_effects(self.SCENES, {"scene-002": ["whoosh"]}, {"whoosh": "w.wav"}, KNOWN, auto_whoosh=True)
        self.assertEqual(len([c for c in clips if c["scene_ids"] == ["scene-002"]]), 1)

    def test_a_missing_file_is_reported_not_skipped_quietly(self):
        clips, missing = place_effects(self.SCENES, {}, {}, KNOWN, auto_whoosh=True)
        self.assertEqual(clips, [])
        self.assertEqual([(m["scene_id"], m["sfx"]) for m in missing], [("scene-002", "whoosh"), ("scene-004", "whoosh")])


class CardTests(unittest.TestCase):
    def test_cards_keep_the_persons_words_and_fade(self):
        text = build_cards_ass([{"kind": "title", "text": "মাই লাইফ, মাই রুলস", "start": 0.25, "end": 2.85},
                                {"kind": "end", "text": "Line one\nline {two}", "start": 14.0, "end": 16.5}], 1080, 1920, "Hind Siliguri")
        self.assertIn("মাই লাইফ, মাই রুলস", text)
        self.assertIn("0:00:00.25,0:00:02.85", text)
        self.assertIn("\\fad(350,350)", text)
        self.assertIn("Line one\\Nline (two)", text)       # a brace would start a tag in ASS
        self.assertIn("PlayResX: 1080", text)
        self.assertIn("Hind Siliguri", text)

    def test_a_tall_picture_gets_a_larger_card_than_a_caption(self):
        from app.render_engine.captions import caption_layout, card_layout
        self.assertGreater(card_layout(1080, 1920)[0], caption_layout(1080, 1920)[0])


class PackageTests(unittest.TestCase):
    def test_a_bad_bubble_is_caught(self):
        from app.render_engine.package import _polish_problems
        scene = {"visual_start": 0.0, "visual_end": 6.0}
        ok = {"enter": [], "exit": [], "bubbles": [{"type": "speech", "icon": "question", "character_id": "a", "start": 1, "end": 2}]}
        self.assertEqual(_polish_problems("s1", ok, scene=scene), [])
        self.assertEqual(_polish_problems("s1", None, scene=scene), [])
        for bad in ({"type": "shout", "icon": "question", "character_id": "a", "start": 1, "end": 2},
                    {"type": "speech", "icon": "star", "character_id": "a", "start": 1, "end": 2},
                    {"type": "speech", "icon": "question", "character_id": "a", "start": 2, "end": 1},
                    {"type": "speech", "icon": "question", "character_id": "a", "start": 1, "end": 9},
                    {"type": "speech", "icon": "question"}):
            self.assertTrue(_polish_problems("s1", {"bubbles": [bad]}, scene=scene), bad)
        self.assertTrue(_polish_problems("s1", {"enter": "a"}, scene=scene))
        self.assertTrue(_polish_problems("s1", [], scene=scene))


@unittest.skipUnless(READY, "needs FFmpeg with librsvg")
class FullRenderTests(unittest.TestCase):
    def env(self, with_font=True):
        story = three_scene_story()
        story["scenes"][0]["transition"] = "whip"
        env = Env(self, story=story)
        if with_font:
            env.config.fonts_dir.mkdir(parents=True, exist_ok=True)
            (env.config.fonts_dir / BENGALI_FONT.name).write_bytes(BENGALI_FONT.read_bytes())
        return env

    def test_the_package_has_the_polish_plan_and_is_valid(self):
        env = self.env()
        prepared = env.service.prepare(env.project)
        first, second = prepared.scenes["scene-001"]["polish"], prepared.scenes["scene-002"]["polish"]
        self.assertTrue(first["hook"])
        self.assertFalse(second["hook"])
        self.assertEqual(first["enter"], [])
        root = env.service.build_package(env.project, prepared, env.root / "pkg")
        self.assertEqual(validate_package(root), [])

    def test_polish_changes_the_render_hash_and_turning_it_off_leaves_no_plan(self):
        env = self.env()
        on = env.service.overview(env.project)["render_hash"]
        env.service.save_settings(env.project_id, {"polish": False})
        off = env.service.overview(env.project)["render_hash"]
        self.assertNotEqual(on, off)
        prepared = env.service.prepare(env.project)
        self.assertTrue(all("polish" not in data for data in prepared.scenes.values()))

    def test_a_full_render_with_cards_succeeds_and_the_cards_are_in_the_picture(self):
        env = self.env()
        env.service.save_settings(env.project_id, {"title_card": True, "end_card_text": "Be kind", "subtitles": "off"})
        done = env.service.run_job(env.service.create_job(env.project, "preview")["id"])
        self.assertEqual(done["status"], "succeeded", done["log"])
        self.assertFalse(any("card" in w for w in done["result"]["warnings"]), done["result"]["warnings"])
        qa = {c["key"]: c["status"] for c in done["result"]["qa"]["checks"]}
        self.assertEqual(qa["format"], "pass")
        self.assertEqual(qa["duration"], "pass")

    def test_without_a_font_the_cards_are_left_out_and_the_person_is_told(self):
        env = self.env(with_font=False)
        env.service.save_settings(env.project_id, {"end_card_text": "\U0003fffe"})   # a noncharacter: no font draws it
        done = env.service.run_job(env.service.create_job(env.project, "preview")["id"])
        self.assertEqual(done["status"], "succeeded", done["log"])
        self.assertTrue(any("title or closing card" in w for w in done["result"]["warnings"]), done["result"]["warnings"])
        self.assertNotIn("cards", env.service.prepare(env.project).timeline["tracks"])   # dropped, not left to fail the render

    def test_a_whip_transition_renders(self):
        env = self.env()
        done = env.service.run_job(env.service.create_job(env.project, "preview")["id"])
        self.assertEqual(done["status"], "succeeded", done["log"])


if __name__ == "__main__":
    unittest.main()
