import unittest

from app.voice_engine.emotion import (
    LIMITS, NEUTRAL, PRESETS, clean_overrides, prosody_for,
)

try:
    from app.schemas.story import Emotion
except ImportError:  # pydantic is not installed in this environment
    Emotion = None


class EmotionTests(unittest.TestCase):
    @unittest.skipIf(Emotion is None, "pydantic is required")
    def test_every_story_emotion_has_a_preset(self):
        self.assertEqual({e.value for e in Emotion}, set(PRESETS))

    def test_neutral_is_the_baseline(self):
        self.assertEqual(prosody_for("neutral"), NEUTRAL)
        self.assertEqual(prosody_for("unknown-emotion"), NEUTRAL)

    def test_sad_is_slower_lower_and_quieter_than_neutral(self):
        sad = prosody_for("sad")
        self.assertLess(sad.speed, 1.0)
        self.assertLess(sad.pitch, 0.0)
        self.assertLess(sad.gain_db, 0.0)
        self.assertGreater(sad.pause_after, NEUTRAL.pause_after)

    def test_angry_is_louder_and_faster(self):
        angry = prosody_for("angry")
        self.assertGreater(angry.speed, 1.0)
        self.assertGreater(angry.gain_db, 0.0)

    def test_intensity_scales_the_distance_from_neutral(self):
        self.assertEqual(prosody_for("sad", {"intensity": 0}), NEUTRAL)
        self.assertEqual(prosody_for("sad", {"intensity": 1}), prosody_for("sad"))
        half, full, double = (prosody_for("sad", {"intensity": x}) for x in (0.5, 1, 2))
        self.assertAlmostEqual(1.0 - half.speed, (1.0 - full.speed) / 2, places=3)
        self.assertAlmostEqual(1.0 - double.speed, (1.0 - full.speed) * 2, places=3)

    def test_results_stay_inside_the_limits(self):
        for emotion in PRESETS:
            for intensity in (0, 1, 2):
                result = prosody_for(emotion, {"intensity": intensity})
                for key, (low, high) in LIMITS.items():
                    self.assertGreaterEqual(getattr(result, key), low, (emotion, key))
                    self.assertLessEqual(getattr(result, key), high, (emotion, key))

    def test_explicit_overrides_replace_the_preset(self):
        result = prosody_for("sad", {"speed": 1.2, "pitch": 1.0, "pause_before": 0.0, "pause_after": 1.0})
        self.assertEqual((result.speed, result.pitch, result.pause_before, result.pause_after), (1.2, 1.0, 0.0, 1.0))
        self.assertEqual(result.gain_db, prosody_for("sad").gain_db)

    def test_clean_overrides_drops_junk_and_clamps(self):
        cleaned = clean_overrides({"speed": 9, "pitch": "-1.5", "pause_after": -2, "volume": 3,
                                   "intensity": True, "pause_before": None, "gain_db": 4})
        self.assertEqual(cleaned, {"speed": 1.5, "pitch": -1.5, "pause_after": 0.0})
        self.assertEqual(clean_overrides(None), {})
        self.assertEqual(clean_overrides({"speed": "fast"}), {})


if __name__ == "__main__":
    unittest.main()
