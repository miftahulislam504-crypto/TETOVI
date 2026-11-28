import unittest

try:
    from pydantic import ValidationError
    from app.schemas.story import CameraMove, Emotion, Language, Story
except ImportError:  # pydantic is not installed in this environment
    Story = None

from fakes import valid_story


@unittest.skipIf(Story is None, "pydantic is not installed")
class StorySchemaTests(unittest.TestCase):
    def test_valid_story_parses(self):
        story = Story.model_validate(valid_story())
        self.assertEqual(story.language, Language.EN)
        self.assertEqual(len(story.scenes), 2)
        self.assertEqual(story.scenes[0].camera, CameraMove.ZOOM_IN)

    def test_enum_values_are_normalized(self):
        data = valid_story()
        data["scenes"][0]["camera"] = "Zoom In"
        data["scenes"][0]["emotion"] = " TENSE "
        data["language"] = "EN"
        story = Story.model_validate(data)
        self.assertEqual(story.scenes[0].camera, CameraMove.ZOOM_IN)
        self.assertEqual(story.scenes[0].emotion, Emotion.TENSE)

    def test_unknown_emotion_rejected(self):
        data = valid_story()
        data["scenes"][0]["emotion"] = "ecstatic"
        with self.assertRaises(ValidationError):
            Story.model_validate(data)

    def test_extra_field_rejected(self):
        with self.assertRaises(ValidationError):
            Story.model_validate(valid_story(unexpected="x"))

    def test_requires_at_least_one_scene(self):
        with self.assertRaises(ValidationError):
            Story.model_validate(valid_story(scenes=[]))

    def test_scene_needs_narration_or_dialogue(self):
        data = valid_story()
        data["scenes"][1]["narration"] = ""
        data["scenes"][1]["dialogue"] = []
        with self.assertRaises(ValidationError):
            Story.model_validate(data)

    def test_duplicate_scene_ids_rejected(self):
        data = valid_story()
        data["scenes"][1]["id"] = "scene-001"
        with self.assertRaises(ValidationError):
            Story.model_validate(data)

    def test_bad_scene_id_format_rejected(self):
        data = valid_story()
        data["scenes"][0]["id"] = "scene_1"
        with self.assertRaises(ValidationError):
            Story.model_validate(data)

    def test_unknown_character_in_scene_rejected(self):
        data = valid_story()
        data["scenes"][0]["characters_present"] = ["ghost"]
        with self.assertRaises(ValidationError):
            Story.model_validate(data)

    def test_unknown_character_in_dialogue_rejected(self):
        data = valid_story()
        data["scenes"][0]["dialogue"][0]["character_id"] = "ghost"
        with self.assertRaises(ValidationError):
            Story.model_validate(data)

    def test_duplicate_character_ids_rejected(self):
        data = valid_story()
        data["characters"][1]["id"] = "rahim"
        with self.assertRaises(ValidationError):
            Story.model_validate(data)

    def test_duration_must_be_positive_and_bounded(self):
        for bad in (0, -1, 500):
            data = valid_story()
            data["scenes"][0]["estimated_duration_seconds"] = bad
            with self.assertRaises(ValidationError):
                Story.model_validate(data)

    def test_bengali_content_accepted(self):
        data = valid_story(title="নদী পার", language="bn")
        data["scenes"][0]["narration"] = "নদী রাতারাতি রাস্তা গিলে ফেলেছিল।"
        story = Story.model_validate(data)
        self.assertEqual(story.language, Language.BN)

    def test_character_without_bible_details_is_still_valid(self):
        data = valid_story()
        for character in data["characters"]:
            for key in ("hair", "clothing", "colors", "distinctive_features"):
                del character[key]
        story = Story.model_validate(data)
        self.assertEqual(story.characters[0].colors, [])
        self.assertEqual(story.characters[0].hair, "")

    def test_json_schema_can_be_generated_for_ollama(self):
        schema = Story.model_json_schema()
        self.assertIn("scenes", schema["properties"])


if __name__ == "__main__":
    unittest.main()
