import unittest

from app.visual_engine.motion import PARALLAX, camera_at, ease, plan_motion

BASE = {"estimated_duration_seconds": 8, "emotion": "calm", "transition": "fade", "camera": "static"}


def plan(camera="static"):
    return plan_motion({**BASE, "camera": camera}, None, 1920, 1080)


class CameraTests(unittest.TestCase):
    def test_zoom_in_grows_and_zoom_out_shrinks(self):
        zoom_in, zoom_out = plan("zoom_in"), plan("zoom_out")
        self.assertLess(camera_at(zoom_in, 0)[0], camera_at(zoom_in, 1)[0])
        self.assertGreater(camera_at(zoom_out, 0)[0], camera_at(zoom_out, 1)[0])
        self.assertEqual(camera_at(zoom_in, 0)[0], 1.0)

    def test_pan_left_moves_the_picture_right(self):
        left, right = plan("pan_left"), plan("pan_right")
        self.assertGreater(camera_at(left, 1)[1], camera_at(left, 0)[1])
        self.assertLess(camera_at(right, 1)[1], camera_at(right, 0)[1])

    def test_tilt_up_moves_the_picture_down(self):
        up, down = plan("tilt_up"), plan("tilt_down")
        self.assertGreater(camera_at(up, 1)[2], camera_at(up, 0)[2])
        self.assertLess(camera_at(down, 1)[2], camera_at(down, 0)[2])

    def test_static_drifts_only_a_little(self):
        motion = plan("static")
        start, end = camera_at(motion, 0), camera_at(motion, 1)
        self.assertEqual((start[1], start[2], end[1], end[2]), (0, 0, 0, 0))
        self.assertLess(end[0] - start[0], 0.03)

    def test_every_camera_move_has_two_keyframes_from_0_to_1(self):
        for move in ("static", "pan_left", "pan_right", "zoom_in", "zoom_out", "tilt_up", "tilt_down"):
            frames = plan(move)["camera"]["keyframes"]
            self.assertEqual([f["t"] for f in frames], [0.0, 1.0], move)

    def test_a_pan_never_shows_beyond_the_drawn_margin(self):
        motion = plan("pan_left")
        biggest = max(abs(camera_at(motion, t / 10)[1]) * PARALLAX["fore"] for t in range(11))
        self.assertLess(biggest, 0.2 * 1920)  # the margin drawn beyond each side

    def test_easing_is_slow_at_the_ends(self):
        self.assertEqual((ease(0), ease(1)), (0, 1))
        self.assertLess(ease(0.1), 0.1)
        self.assertGreater(ease(0.9), 0.9)
        self.assertEqual(ease(-1), 0)

    def test_unknown_camera_falls_back_to_static(self):
        self.assertEqual(plan("spin")["camera"]["keyframes"][0]["x"], 0)


class TransitionTests(unittest.TestCase):
    def test_in_comes_from_the_previous_scene_and_out_from_this_one(self):
        scene = {**BASE, "transition": "dissolve"}
        motion = plan_motion(scene, {**BASE, "transition": "slide"}, 1920, 1080)
        self.assertEqual(motion["transition_in"]["type"], "slide")
        self.assertEqual(motion["transition_out"]["type"], "dissolve")

    def test_first_scene_starts_with_a_cut(self):
        self.assertEqual(plan_motion(BASE, None, 1920, 1080)["transition_in"], {"type": "cut", "seconds": 0.0})

    def test_a_short_scene_gets_a_short_transition(self):
        motion = plan_motion({**BASE, "estimated_duration_seconds": 1, "transition": "dissolve"}, None, 1920, 1080)
        self.assertLessEqual(motion["transition_out"]["seconds"], 0.35)

    def test_idle_depends_on_emotion(self):
        calm = plan_motion({**BASE, "emotion": "calm"}, None, 1920, 1080)["idle"]
        fearful = plan_motion({**BASE, "emotion": "fearful"}, None, 1920, 1080)["idle"]
        self.assertLess(fearful["period_seconds"], calm["period_seconds"])


if __name__ == "__main__":
    unittest.main()
