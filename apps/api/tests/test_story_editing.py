import unittest

try:
    from pydantic import ValidationError
    from app.schemas.story import Character, Scene, Story
    from app.story_engine.editing import (
        ItemNotFoundError, StoryEditError, replace_character, replace_scene,
    )
except ImportError:  # pydantic is not installed in this environment
    Story = None

from fakes import valid_story


@unittest.skipIf(Story is None, "pydantic is not installed")
class StoryEditingTests(unittest.TestCase):
    def setUp(self):
        self.story = Story.model_validate(valid_story())

    def scene(self, index=0, **changes):
        data = self.story.scenes[index].model_dump(mode="json")
        data.update(changes)
        return Scene.model_validate(data)

    def test_replace_scene_changes_only_that_scene(self):
        edited = replace_scene(self.story, "scene-002", self.scene(1, title="Crossing", mood="calm"))
        self.assertEqual(edited.scenes[1].title, "Crossing")
        self.assertEqual(edited.scenes[0], self.story.scenes[0])
        self.assertEqual(edited.characters, self.story.characters)

    def test_original_story_is_not_mutated(self):
        replace_scene(self.story, "scene-001", self.scene(0, title="Changed"))
        self.assertEqual(self.story.scenes[0].title, "The flooded bank")

    def test_scene_id_must_match_url(self):
        with self.assertRaises(StoryEditError):
            replace_scene(self.story, "scene-002", self.scene(0))

    def test_unknown_scene(self):
        with self.assertRaises(ItemNotFoundError):
            replace_scene(self.story, "scene-009", self.scene(0, id="scene-009"))

    def test_scene_cannot_reference_unknown_character(self):
        with self.assertRaises(ValidationError):
            replace_scene(self.story, "scene-001", self.scene(0, characters_present=["ghost"]))

    def test_replace_character(self):
        data = self.story.characters[0].model_dump(mode="json")
        data.update(clothing="green shirt", colors=["green"])
        edited = replace_character(self.story, "rahim", Character.model_validate(data))
        self.assertEqual(edited.characters[0].clothing, "green shirt")
        self.assertEqual(edited.characters[1], self.story.characters[1])

    def test_character_id_cannot_change(self):
        data = self.story.characters[0].model_dump(mode="json")
        data["id"] = "other"
        with self.assertRaises(StoryEditError):
            replace_character(self.story, "rahim", Character.model_validate(data))

    def test_unknown_character(self):
        data = self.story.characters[0].model_dump(mode="json")
        data["id"] = "ghost"
        with self.assertRaises(ItemNotFoundError):
            replace_character(self.story, "ghost", Character.model_validate(data))


if __name__ == "__main__":
    unittest.main()
