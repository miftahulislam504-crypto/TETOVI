"""Phase 7 rig: joint animation, speech levels, mouth lookup and the figure drawn in a rig pose."""
import copy
import subprocess
import sys
import unittest

from fakes import VALID_STORY
from app.visual_engine import rig
from app.visual_engine.characters import _FACES, draw_figure, profile_from_bible
from app.visual_engine.palette import lighting_for, tone

LIGHT = lighting_for("morning")
C = lambda color, strength=1.0: tone(color, LIGHT, strength)
PERSON = {"id": "nila", "pose": "stand"}


def lipsync_entry(speaker="nila", start=2.0, end=4.0, frames="xsmwwmsx" * 6):
    return {"segment_id": "s1", "speaker_id": speaker, "start": start, "end": end, "fps": 25, "frames": frames}


class JointTests(unittest.TestCase):
    def test_every_joint_stays_inside_its_limits(self):
        for emotion in rig.POSTURE:
            for pose in rig.CLIPS:
                for step in range(0, 120):
                    joints = rig.joints_at({"id": "a", "pose": pose}, emotion, step / 10, speaking=1.0, mouth="wide")
                    for name, value in joints.items():
                        if name in rig.JOINT_LIMITS:
                            low, high = rig.JOINT_LIMITS[name]
                            self.assertTrue(low <= value <= high, (emotion, pose, name, value))

    def test_the_same_time_gives_the_same_pose(self):
        self.assertEqual(rig.joints_at(PERSON, "happy", 3.3, speaking=0.5), rig.joints_at(PERSON, "happy", 3.3, speaking=0.5))

    def test_the_pose_does_not_depend_on_this_process(self):
        code = ("import sys; sys.path.insert(0, '.'); from app.visual_engine.rig import joints_at; "
                "print(joints_at({'id': 'nila', 'pose': 'walk'}, 'calm', 1.7, speaking=0.4))")
        runs = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                               env={"PYTHONHASHSEED": str(seed), "PATH": ""}, cwd=".").stdout for seed in (1, 2)}
        self.assertEqual(len(runs), 1)
        self.assertIn("arm_l", runs.pop())

    def test_two_characters_do_not_move_in_step(self):
        a = rig.joints_at({"id": "a", "pose": "stand"}, "neutral", 1.0)
        b = rig.joints_at({"id": "b", "pose": "stand"}, "neutral", 1.0)
        self.assertNotEqual((a["arm_l"], a["head"]), (b["arm_l"], b["head"]))

    def test_walking_moves_the_legs_and_lifts_the_body(self):
        legs, lifts = set(), set()
        for step in range(40):
            joints = rig.joints_at({"id": "a", "pose": "walk"}, "neutral", step / 20)
            legs.add((joints["leg_l"], joints["leg_r"]))
            lifts.add(joints["lift"])
        self.assertGreater(len(legs), 10)
        self.assertGreater(max(lifts), 1.0)
        self.assertEqual(rig.joints_at(PERSON, "neutral", 1.0)["leg_l"], 0.0)

    def test_the_raised_arm_waves(self):
        angles = {rig.joints_at({"id": "a", "pose": "raised"}, "neutral", step / 10)["arm_r"] for step in range(20)}
        self.assertGreater(min(angles), 130)
        self.assertGreater(max(angles) - min(angles), 5)

    def test_talking_moves_the_hand_and_nods_the_head(self):
        quiet = rig.joints_at(PERSON, "neutral", 1.0, speaking=0.0)
        talking = rig.joints_at(PERSON, "neutral", 1.0, speaking=1.0)
        self.assertGreater(talking["elbow_r"], quiet["elbow_r"] + 20)
        heads = {rig.joints_at(PERSON, "neutral", step / 10, speaking=1.0)["head"] for step in range(20)}
        self.assertGreater(max(heads) - min(heads), 2.0)

    def test_an_energetic_emotion_gestures_more_than_a_sad_one(self):
        def reach(emotion):
            return max(rig.joints_at(PERSON, emotion, step / 10, speaking=1.0)["elbow_r"] for step in range(30))
        self.assertGreater(reach("angry"), reach("sad"))

    def test_the_mouth_is_only_set_while_a_voice_speaks(self):
        self.assertNotIn("mouth", rig.joints_at(PERSON, "neutral", 1.0))
        self.assertEqual(rig.joints_at(PERSON, "neutral", 1.0, mouth="wide")["mouth"], "wide")
        self.assertNotIn("mouth", rig.joints_at(PERSON, "neutral", 1.0, mouth="bogus"))

    def test_clean_joints_clamps_and_drops_unknown_keys(self):
        clean = rig.clean_joints({"arm_l": 999, "head": -99, "blink": 3, "elbow_r": -5, "wings": 4, "mouth": "wide"})
        self.assertEqual(clean, {"arm_l": 175.0, "head": -20.0, "blink": 1.0, "elbow_r": 0.0, "mouth": "wide"})

    def test_an_unknown_emotion_uses_the_neutral_posture(self):
        self.assertEqual(rig.joints_at(PERSON, "bogus", 1.0), rig.joints_at(PERSON, "neutral", 1.0))


class BlinkTests(unittest.TestCase):
    def test_a_character_blinks_every_few_seconds_and_only_briefly(self):
        values = [rig.blink_at(step / 100, "nila") for step in range(2000)]
        shut = sum(1 for v in values if v > 0.5)
        self.assertGreater(shut, 0)
        self.assertLess(shut / len(values), 0.1)
        self.assertGreater(max(values), 0.95)
        opens = [i for i in range(1, len(values)) if values[i - 1] == 0 and values[i] > 0]
        self.assertTrue(3 <= len(opens) <= 8)

    def test_characters_blink_at_different_times(self):
        a = [rig.blink_at(step / 50, "a") for step in range(300)]
        b = [rig.blink_at(step / 50, "b") for step in range(300)]
        self.assertNotEqual(a, b)


class SpeechTests(unittest.TestCase):
    def test_the_level_builds_up_holds_and_settles(self):
        spans = [(2.0, 4.0)]
        self.assertEqual(rig.speech_level(1.0, spans), 0.0)
        self.assertTrue(0 < rig.speech_level(1.9, spans) < 1)
        self.assertEqual(rig.speech_level(3.0, spans), 1.0)
        self.assertTrue(0 < rig.speech_level(4.2, spans) < 1)
        self.assertEqual(rig.speech_level(5.0, spans), 0.0)

    def test_two_close_lines_do_not_drop_to_zero_between_them(self):
        spans = [(1.0, 2.0), (2.2, 3.0)]
        self.assertGreater(rig.speech_level(2.1, spans), 0.5)

    def test_the_level_has_no_jumps(self):
        spans = [(2.0, 4.0)]
        levels = [rig.speech_level(step / 100, spans) for step in range(700)]
        self.assertLess(max(abs(a - b) for a, b in zip(levels, levels[1:])), 0.1)

    def test_mouth_lookup_follows_the_letters(self):
        entry = lipsync_entry(frames="xsmw")
        self.assertEqual([rig.mouth_at([entry], 2.0 + i / 25 + 0.001) for i in range(4)], ["rest", "small", "mid", "wide"])

    def test_no_mouth_outside_a_segment(self):
        entry = lipsync_entry()
        self.assertIsNone(rig.mouth_at([entry], 1.99))
        self.assertIsNone(rig.mouth_at([entry], 4.0))
        self.assertIsNone(rig.mouth_at([], 3.0))

    def test_a_segment_longer_than_its_letters_rests(self):
        self.assertEqual(rig.mouth_at([lipsync_entry(frames="w")], 3.0), "rest")


class PosesTests(unittest.TestCase):
    composition = {"characters": [{"id": "rahim", "pose": "stand"}, {"id": "nila", "pose": "stand"}]}

    def test_only_the_speaker_talks(self):
        poses = rig.poses_for(self.composition, "neutral", [lipsync_entry()], video_time=3.0, scene_time=1.0)
        self.assertNotIn("mouth", poses["rahim"])
        self.assertIn("mouth", poses["nila"])
        self.assertGreater(poses["nila"]["elbow_r"], poses["rahim"]["elbow_r"] + 15)

    def test_a_scene_without_lipsync_still_moves(self):
        poses = rig.poses_for(self.composition, "calm", [], video_time=3.0, scene_time=1.0)
        self.assertEqual(set(poses), {"rahim", "nila"})
        self.assertNotIn("mouth", poses["nila"])

    def test_negative_scene_time_is_treated_as_the_start(self):
        a = rig.poses_for(self.composition, "calm", [], video_time=0.0, scene_time=-0.3)
        b = rig.poses_for(self.composition, "calm", [], video_time=0.0, scene_time=0.0)
        self.assertEqual(a, b)


class FigureTests(unittest.TestCase):
    def setUp(self):
        self.profile = profile_from_bible(copy.deepcopy(VALID_STORY["characters"][1]))

    def draw(self, joints=None, expression="neutral", pose="stand"):
        return draw_figure(self.profile, expression, pose, "front", C, joints)

    def test_no_rig_and_an_empty_rig_draw_the_same_figure(self):
        for expression in _FACES:
            self.assertEqual(self.draw(None, expression), self.draw({}, expression))

    def test_a_rig_pose_changes_the_picture(self):
        base = self.draw()
        for joints in ({"arm_r": 90}, {"elbow_l": 70}, {"leg_l": 15}, {"head": 10}, {"lift": 8}, {"blink": 1.0}, {"mouth": "wide"}):
            self.assertNotEqual(self.draw(joints), base, joints)

    def test_a_rest_mouth_keeps_the_expressions_mouth(self):
        self.assertEqual(self.draw({"mouth": "rest"}, "happy"), self.draw(None, "happy"))

    def test_each_mouth_shape_is_different(self):
        shapes = {self.draw({"mouth": m}) for m in ("rest", "small", "mid", "wide")}
        self.assertEqual(len(shapes), 4)

    def test_the_shadow_stays_on_the_ground_when_the_body_lifts(self):
        figure = self.draw({"lift": 10})
        self.assertTrue(figure.startswith('<ellipse cx="0" cy="0"'))
        self.assertIn('translate(0 -10)', figure)

    def test_a_closed_eye_loses_its_highlight(self):
        self.assertLess(self.draw({"blink": 1.0}).count('fill="#ffffff"'), self.draw({"blink": 0.0}).count('fill="#ffffff"'))

    def test_a_straight_arm_is_drawn_without_an_elbow_group(self):
        self.assertEqual(self.draw({"arm_l": 5, "arm_r": 5}).count("rotate("), self.draw().count("rotate("))
        self.assertGreater(self.draw({"elbow_l": 40}).count("rotate("), self.draw().count("rotate("))

    def test_rig_angles_use_the_same_directions_as_the_fixed_poses(self):
        # Each fixed pose, written as joints, must be drawn exactly as that pose.
        self.assertEqual(self.draw({"arm_l": 5, "arm_r": 5, "leg_l": 0, "leg_r": 0}), self.draw(None, pose="stand"))
        self.assertEqual(self.draw({"arm_l": 22, "arm_r": 4, "leg_l": 10, "leg_r": 2}, pose="walk"),
                         self.draw(None, pose="walk"))
        self.assertEqual(self.draw({"arm_l": 5, "arm_r": 152, "leg_l": 0, "leg_r": 0}), self.draw(None, pose="raised"))


if __name__ == "__main__":
    unittest.main()
