"""Phase 8: the emotion director and how the plan uses it."""
import unittest

from fakes import valid_story
from app.tts.base import Direction
from app.voice_engine.emotion import LIMITS, PRESETS, prosody_for
from app.voice_engine.emotion_model import (
    BASIC, CLOSING_PAUSE, CONTEXTUAL, EMOTION_CHANGE_BEAT, SCENE_CHANGE_BEAT, EmotionModelError, Line,
    clean_model, direct, text_cues,
)
from app.voice_engine.planner import build_plan, compute_audio_hash


def line(text="Hello there.", emotion="neutral", scene="scene-001", overrides=None, native=False):
    return Line(scene_id=scene, text=text, emotion=emotion, overrides=overrides or {}, native=native)


class CueTests(unittest.TestCase):
    def test_plain_text_has_no_cue(self):
        self.assertEqual((text_cues("Hello there.").intensity, text_cues("Hello there.").pause_after), (0.0, 0.0))

    def test_each_exclamation_adds_a_little_up_to_two(self):
        self.assertEqual(text_cues("Stop!").intensity, 0.15)
        self.assertEqual(text_cues("Stop! Now!").intensity, 0.3)
        self.assertEqual(text_cues("Stop!!!!!").intensity, 0.3)

    def test_trailing_off_is_softer_and_slower(self):
        cues = text_cues("I do not know...")
        self.assertEqual((cues.intensity, cues.pause_after), (-0.15, 0.25))
        self.assertEqual(text_cues("I do not know\u2026").pause_after, 0.25)

    def test_a_question_is_not_a_cue(self):
        self.assertEqual(text_cues("Can we cross?").intensity, 0.0)

    def test_bengali_punctuation(self):
        self.assertEqual(text_cues("থামো!").intensity, 0.15)
        self.assertEqual(text_cues("রহিম দাঁড়িয়ে ছিল।").intensity, 0.0)


class ModelNameTests(unittest.TestCase):
    def test_names(self):
        self.assertEqual(clean_model(None), BASIC)
        self.assertEqual(clean_model("contextual"), CONTEXTUAL)

    def test_unknown_name_is_refused(self):
        with self.assertRaises(EmotionModelError):
            clean_model("telepathic")


class BasicModelTests(unittest.TestCase):
    def test_every_line_gets_exactly_its_preset(self):
        lines = [line(emotion=e, scene=f"scene-{i:03d}") for i, e in enumerate(PRESETS)]
        for emotion, delivery in zip(PRESETS, direct(lines, BASIC)):
            self.assertEqual(delivery.prosody, prosody_for(emotion), emotion)
            self.assertIsNone(delivery.direction)

    def test_punctuation_and_neighbours_change_nothing(self):
        plain = direct([line("Stop!!", "angry"), line("Well...", "sad")], BASIC)
        self.assertEqual(plain[0].prosody, prosody_for("angry"))
        self.assertEqual(plain[1].prosody, prosody_for("sad"))

    def test_overrides_are_applied_as_before(self):
        chosen = {"intensity": 0.5, "pause_before": 1.0}
        self.assertEqual(direct([line(emotion="sad", overrides=chosen)], BASIC)[0].prosody, prosody_for("sad", chosen))


class ContextualModelTests(unittest.TestCase):
    def test_an_exclamation_makes_the_line_stronger(self):
        calm = direct([line("Stop.", "angry")], CONTEXTUAL)[0].prosody
        shout = direct([line("Stop!", "angry")], CONTEXTUAL)[0].prosody
        self.assertGreater(shout.speed, calm.speed)
        self.assertGreater(shout.gain_db, calm.gain_db)

    def test_a_line_without_cues_matches_the_basic_preset_apart_from_the_closing_pause(self):
        out = direct([line("One.", "sad"), line("Two.", "sad")], CONTEXTUAL)
        self.assertEqual(out[0].prosody, prosody_for("sad"))

    def test_trailing_off_is_gentler_and_longer(self):
        basic = prosody_for("sad")
        out = direct([line("Well...", "sad"), line("Next.", "sad")], CONTEXTUAL)[0].prosody
        self.assertLess(abs(out.speed - 1.0), abs(basic.speed - 1.0))
        softer = prosody_for("sad", {"intensity": 0.85})  # the lowered intensity also scales the preset's own pause
        self.assertAlmostEqual(out.pause_after, softer.pause_after + 0.25, places=3)

    def test_a_change_of_emotion_gets_a_beat_before_it(self):
        out = direct([line("One.", "sad"), line("Two.", "happy")], CONTEXTUAL)
        self.assertAlmostEqual(out[1].prosody.pause_before, prosody_for("happy").pause_before + EMOTION_CHANGE_BEAT, places=3)

    def test_the_beat_is_longer_across_a_cut(self):
        out = direct([line("One.", "sad", "scene-001"), line("Two.", "happy", "scene-002")], CONTEXTUAL)
        self.assertAlmostEqual(out[1].prosody.pause_before, prosody_for("happy").pause_before + SCENE_CHANGE_BEAT, places=3)

    def test_the_same_emotion_gets_no_beat(self):
        out = direct([line("One.", "sad"), line("Two.", "sad")], CONTEXTUAL)
        self.assertEqual(out[1].prosody.pause_before, prosody_for("sad").pause_before)

    def test_the_first_line_never_gets_a_beat(self):
        self.assertEqual(direct([line("One.", "sad")], CONTEXTUAL)[0].prosody.pause_before, prosody_for("sad").pause_before)

    def test_only_the_last_line_of_the_story_gets_the_closing_pause(self):
        out = direct([line("One.", "calm"), line("Two.", "calm"), line("Three.", "calm")], CONTEXTUAL)
        base = prosody_for("calm").pause_after
        self.assertEqual([round(d.prosody.pause_after, 3) for d in out], [base, base, round(base + CLOSING_PAUSE, 3)])

    def test_what_the_user_set_by_hand_wins(self):
        out = direct([line("Stop!", "angry", overrides={"intensity": 1.0, "pause_before": 0.0, "pause_after": 0.1}),
                      line("Go!", "sad", overrides={"intensity": 1.0, "pause_before": 0.0, "pause_after": 0.1})], CONTEXTUAL)
        self.assertEqual(out[0].prosody, prosody_for("angry", {"intensity": 1.0, "pause_before": 0.0, "pause_after": 0.1}))
        self.assertEqual(out[1].prosody.pause_before, 0.0)
        self.assertEqual(out[1].prosody.pause_after, 0.1)

    def test_pauses_stay_inside_their_limits(self):
        out = direct([line("A.", "sad", overrides={"pause_after": 2.9}), line("B...", "happy", overrides={}),
                      line("C.", "sad", overrides={"pause_after": 3.0})], CONTEXTUAL)
        for delivery in out:
            for key in ("pause_before", "pause_after"):
                low, high = LIMITS[key]
                self.assertTrue(low <= getattr(delivery.prosody, key) <= high)

    def test_neutral_lines_are_not_coloured_by_exclamations(self):
        out = direct([line("Stop!", "neutral"), line("Next.", "neutral")], CONTEXTUAL)[0].prosody
        self.assertEqual((out.speed, out.pitch, out.gain_db), (1.0, 0.0, 0.0))


class NativeVoiceTests(unittest.TestCase):
    def test_a_native_voice_is_told_the_emotion_and_is_not_bent(self):
        delivery = direct([line("Stop.", "angry", native=True)], BASIC)[0]
        self.assertEqual(delivery.direction, Direction("angry", 1.0))
        self.assertEqual((delivery.prosody.speed, delivery.prosody.pitch, delivery.prosody.gain_db), (1.0, 0.0, 0.0))

    def test_pauses_still_come_from_the_emotion(self):
        delivery = direct([line("Stop.", "sad", native=True)], BASIC)[0]
        self.assertEqual(delivery.prosody.pause_after, prosody_for("sad").pause_after)

    def test_the_contextual_intensity_reaches_the_voice(self):
        delivery = direct([line("Stop!", "angry", native=True), line("Next.", "angry")], CONTEXTUAL)[0]
        self.assertEqual(delivery.direction.intensity, 1.15)

    def test_hand_set_speed_and_pitch_still_apply(self):
        delivery = direct([line("Stop.", "angry", overrides={"speed": 1.2, "pitch": 1.0}, native=True)], BASIC)[0]
        self.assertEqual((delivery.prosody.speed, delivery.prosody.pitch), (1.2, 1.0))

    def test_intensity_set_by_hand_reaches_the_voice(self):
        delivery = direct([line("Stop.", "angry", overrides={"intensity": 0.2}, native=True)], CONTEXTUAL)[0]
        self.assertEqual(delivery.direction.intensity, 0.2)

    def test_a_voice_that_is_not_native_gets_no_direction(self):
        self.assertIsNone(direct([line("Stop.", "angry")], CONTEXTUAL)[0].direction)


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.story = valid_story()

    def test_basic_plan_has_the_hashes_it_always_had(self):
        plan = build_plan(self.story, "placeholder-en")
        for item in plan:
            self.assertEqual(item.audio_hash, compute_audio_hash(item.text, item.voice_id, prosody_for(item.emotion)))
            self.assertIsNone(item.direction)

    def test_a_default_call_is_the_basic_model(self):
        self.assertEqual(build_plan(self.story, "placeholder-en"),
                         build_plan(self.story, "placeholder-en", emotion_model="basic"))

    def test_switching_model_does_not_redo_audio_when_only_pauses_change(self):
        basic = build_plan(self.story, "placeholder-en")
        contextual = build_plan(self.story, "placeholder-en", emotion_model="contextual")
        self.assertEqual([p.audio_hash for p in basic], [p.audio_hash for p in contextual])
        self.assertNotEqual([p.prosody.pause_after for p in basic], [p.prosody.pause_after for p in contextual])

    def test_an_exclamation_changes_the_audio_of_that_line_only(self):
        self.story["scenes"][0]["dialogue"][0]["text"] = "Can we still cross!"
        basic = build_plan(self.story, "placeholder-en")
        contextual = build_plan(self.story, "placeholder-en", emotion_model="contextual")
        changed = [b.id for b, c in zip(basic, contextual) if b.audio_hash != c.audio_hash]
        self.assertEqual(changed, ["scene-001-s02"])

    def test_native_voice_lines_carry_a_direction_and_their_own_hash(self):
        plain = build_plan(self.story, "placeholder-en", character_voices={"nila": "el"})
        native = build_plan(self.story, "placeholder-en", character_voices={"nila": "el"}, native_voices=frozenset({"el"}))
        self.assertIsNone(plain[1].direction)
        self.assertEqual(native[1].direction, Direction("fearful", 1.0))
        self.assertNotEqual(plain[1].audio_hash, native[1].audio_hash)
        self.assertEqual(plain[0].audio_hash, native[0].audio_hash)  # the narrator is untouched

    def test_a_native_hash_follows_the_emotion_and_intensity(self):
        def hash_for(emotion, overrides=None):
            self.story["scenes"][0]["dialogue"][0]["emotion"] = emotion
            return build_plan(self.story, "el", {"scene-001-s02": overrides or {}}, native_voices=frozenset({"el"}))[1].audio_hash
        self.assertNotEqual(hash_for("fearful"), hash_for("angry"))
        self.assertNotEqual(hash_for("angry"), hash_for("angry", {"intensity": 1.5}))
        self.assertEqual(hash_for("angry"), hash_for("angry"))


if __name__ == "__main__":
    unittest.main()
