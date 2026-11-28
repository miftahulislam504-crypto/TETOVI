import unittest

from fakes import valid_story
from app.voice_engine.planner import build_plan, segment_id


class PlannerTests(unittest.TestCase):
    def test_narration_comes_first_then_dialogue(self):
        plan = build_plan(valid_story(), "v1")
        self.assertEqual([p.id for p in plan], ["scene-001-s01", "scene-001-s02", "scene-002-s01"])
        first, second, third = plan
        self.assertEqual((first.kind, first.speaker_id), ("narration", "narrator"))
        self.assertEqual((second.kind, second.speaker_id), ("dialogue", "nila"))
        self.assertEqual((third.scene_id, third.position), ("scene-002", 1))

    def test_emotion_comes_from_scene_for_narration_and_from_the_line_for_dialogue(self):
        first, second, third = build_plan(valid_story(), "v1")
        self.assertEqual((first.emotion, second.emotion, third.emotion), ("tense", "fearful", "determined"))

    def test_text_is_normalized_for_speech(self):
        story = valid_story()
        story["scenes"][0]["narration"] = "The river  had swallowed the road"
        self.assertEqual(build_plan(story, "v1")[0].text, "The river had swallowed the road.")

    def test_segments_with_nothing_to_say_are_skipped_and_ids_stay_dense(self):
        story = valid_story()
        story["scenes"][0]["dialogue"] = [
            {"character_id": "nila", "text": "...", "emotion": "sad"},
            {"character_id": "rahim", "text": "Hold on.", "emotion": "calm"},
        ]
        plan = [p for p in build_plan(story, "v1") if p.scene_id == "scene-001"]
        self.assertEqual([p.id for p in plan], ["scene-001-s01", "scene-001-s02"])
        self.assertEqual(plan[1].speaker_id, "rahim")

    def test_hash_follows_sound_changes_but_not_pause_changes(self):
        base = build_plan(valid_story(), "v1")[0]
        self.assertNotEqual(base.audio_hash, build_plan(valid_story(), "v2")[0].audio_hash)
        slower = build_plan(valid_story(), "v1", {base.id: {"speed": 0.8}})[0]
        self.assertNotEqual(base.audio_hash, slower.audio_hash)
        longer_pause = build_plan(valid_story(), "v1", {base.id: {"pause_after": 2.0}})[0]
        self.assertEqual(base.audio_hash, longer_pause.audio_hash)
        self.assertEqual(longer_pause.prosody.pause_after, 2.0)
        story = valid_story()
        story["scenes"][0]["narration"] = "A different sentence."
        self.assertNotEqual(base.audio_hash, build_plan(story, "v1")[0].audio_hash)

    def test_same_input_gives_the_same_hash(self):
        self.assertEqual(build_plan(valid_story(), "v1")[0].audio_hash, build_plan(valid_story(), "v1")[0].audio_hash)

    def test_overrides_are_cleaned(self):
        plan = build_plan(valid_story(), "v1", {"scene-001-s01": {"speed": 5, "bogus": 1}})
        self.assertEqual(plan[0].overrides, {"speed": 1.5})

    def test_segment_id_format(self):
        self.assertEqual(segment_id("scene-012", 3), "scene-012-s03")


if __name__ == "__main__":
    unittest.main()


class CastPlanTests(unittest.TestCase):
    """Phase 7: a character can have a voice of their own."""

    def test_dialogue_uses_the_characters_voice_and_narration_the_project_voice(self):
        plan = build_plan(valid_story(), "narrator-voice", character_voices={"nila": "nila-voice"})
        self.assertEqual([p.voice_id for p in plan], ["narrator-voice", "nila-voice", "narrator-voice"])

    def test_a_character_without_a_voice_uses_the_project_voice(self):
        plan = build_plan(valid_story(), "narrator-voice", character_voices={"rahim": "rahim-voice"})
        self.assertEqual([p.voice_id for p in plan], ["narrator-voice"] * 3)

    def test_the_cast_never_changes_narration(self):
        story = valid_story()
        story["scenes"][0]["narration"] = "Nila said it."
        plan = build_plan(story, "v1", character_voices={"narrator": "other"})
        self.assertEqual(plan[0].voice_id, "v1")

    def test_a_new_voice_changes_only_that_characters_hash(self):
        before = build_plan(valid_story(), "v1")
        after = build_plan(valid_story(), "v1", character_voices={"nila": "v2"})
        self.assertEqual([p.audio_hash == q.audio_hash for p, q in zip(before, after)], [True, False, True])

    def test_an_empty_voice_id_means_the_project_voice(self):
        plan = build_plan(valid_story(), "v1", character_voices={"nila": ""})
        self.assertEqual(plan[1].voice_id, "v1")
