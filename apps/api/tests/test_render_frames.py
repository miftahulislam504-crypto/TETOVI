import re
import unittest

from render_fixtures import compositions_for, three_scene_story
from app.render_engine.errors import PackageError
from app.render_engine.frames import XFADE, plan_frames, scene_svg
from app.render_engine.quality import QUALITIES, get_quality, output_size
from app.visual_engine.svg import render_frame


def timeline(scenes, total):
    return {"duration_seconds": total, "scenes": scenes}


def scene(sid, narration_end, kind="cut", seconds=0.0):
    return {"id": sid, "narration_end": narration_end, "transition_out": {"type": kind, "seconds": seconds}}


class QualityTests(unittest.TestCase):
    def test_sizes_are_even_and_scale_with_the_preset(self):
        self.assertEqual(output_size("16:9", QUALITIES["final"]), (1920, 1080))
        self.assertEqual(output_size("16:9", QUALITIES["standard"]), (1280, 720))
        self.assertEqual(output_size("16:9", QUALITIES["preview"]), (640, 360))
        self.assertEqual(output_size("9:16", QUALITIES["preview"]), (360, 640))
        self.assertEqual(output_size("1:1", QUALITIES["standard"]), (720, 720))

    def test_unknown_preset(self):
        with self.assertRaises(ValueError):
            get_quality("ultra")


class PlanTests(unittest.TestCase):
    PLAN = timeline([scene("a", 10.0, "fade", 0.6), scene("b", 20.0), scene("c", 29.0, "slide", 0.7), scene("d", 30.0)], 30.0)

    def test_every_frame_of_the_video_is_drawn_exactly_once(self):
        plan = plan_frames(self.PLAN, 30)
        shown = sum(p.frames for p in plan.pieces if p.role == "body") + sum(b.frames for b in plan.boundaries)
        self.assertEqual(plan.total_frames, 900)
        self.assertEqual(shown, 900)

    def test_a_transition_is_centred_on_the_cut(self):
        plan = plan_frames(self.PLAN, 30)
        tail, head = plan.piece("s000-tail"), plan.piece("s001-head")
        self.assertEqual((tail.first, tail.last), (head.first, head.last))
        self.assertEqual((tail.first + tail.last) / 2, 300.0)  # the cut at 10 s, 30 fps
        self.assertEqual(tail.frames, 18)

    def test_the_sequence_alternates_bodies_and_blends_and_skips_cuts(self):
        plan = plan_frames(self.PLAN, 30)
        self.assertEqual(plan.sequence, ["s000-body", "x000", "s001-body", "s002-body", "x002", "s003-body"])
        self.assertEqual([b.kind for b in plan.boundaries], [XFADE["fade"], "cut", XFADE["slide"]])

    def test_a_single_scene_is_one_body(self):
        plan = plan_frames(timeline([scene("a", 5.0)], 6.0), 24)
        self.assertEqual([p.role for p in plan.pieces], ["body"])
        self.assertEqual(plan.pieces[0].frames, 144)

    def test_rounding_never_drifts_at_other_frame_rates(self):
        for fps in (12, 24, 25, 30):
            with self.subTest(fps=fps):
                plan = plan_frames(self.PLAN, fps)
                shown = sum(p.frames for p in plan.pieces if p.role == "body") + sum(b.frames for b in plan.boundaries)
                self.assertEqual(shown, plan.total_frames)
                self.assertTrue(all(p.frames > 0 for p in plan.pieces))

    def test_a_scene_too_short_for_its_transitions_is_an_error(self):
        short = timeline([scene("a", 1.0, "slide", 0.7), scene("b", 1.2, "slide", 0.7), scene("c", 5.0)], 5.0)
        with self.assertRaises(PackageError):
            plan_frames(short, 30)


class SceneSvgTests(unittest.TestCase):
    def setUp(self):
        story = three_scene_story()
        self.data = compositions_for(story)["scene-001"]
        self.ts = {"visual_start": 0.0, "visual_end": 10.0}

    def test_progress_comes_from_the_scenes_own_window(self):
        for frame, progress in ((0, 0.0), (150, 0.5), (300, 1.0), (400, 1.0)):
            with self.subTest(frame=frame):
                svg = scene_svg(self.data, {}, self.ts, frame, 30, (1920, 1080))
                reference = render_frame(self.data["composition"], self.data["motion"], {}, progress=progress,
                                         idle_seconds=frame / 30, pixel_size=(1920, 1080))
                self.assertEqual(svg, reference)

    def test_pixel_size_changes_only_the_size_attributes(self):
        big = render_frame(self.data["composition"], self.data["motion"], {}, progress=0.3)
        small = render_frame(self.data["composition"], self.data["motion"], {}, progress=0.3, pixel_size=(640, 360))
        self.assertIn('width="640" height="360" viewBox="0 0 1920 1080"', small)
        self.assertEqual(big.replace('width="1920" height="1080"', 'width="640" height="360"', 1), small)

    def test_default_output_is_unchanged_by_the_new_options(self):
        a = render_frame(self.data["composition"], self.data["motion"], {}, progress=0.3)
        b = render_frame(self.data["composition"], self.data["motion"], {}, progress=0.3, idle_seconds=None, pixel_size=None)
        self.assertEqual(a, b)

    def test_characters_breathe_between_frames_and_stay_still_at_the_same_moment(self):
        def lifts(seconds):
            svg = render_frame(self.data["composition"], self.data["motion"], {}, progress=0.0, idle_seconds=seconds)
            return re.findall(r'<g transform="translate\(0 (-?[\d.]+)\)">', svg)
        self.assertTrue(lifts(0.0))
        self.assertEqual(lifts(1.0), lifts(1.0))
        self.assertNotEqual(lifts(0.0), lifts(self.data["motion"]["idle"]["period_seconds"] / 2))
        for value in lifts(self.data["motion"]["idle"]["period_seconds"] / 2):
            self.assertLessEqual(float(value), 0.0)  # always a lift, never a sink


if __name__ == "__main__":
    unittest.main()
