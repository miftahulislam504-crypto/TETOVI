import unittest

try:
    from app.schemas.story import Story
    from app.story_engine.character_builder import bible_problems
    from app.story_engine.prompts import EXAMPLE_STORY, system_prompt
    from app.schemas.story import Language
    from app.story_engine.scene_builder import scene_problems
except ImportError:  # pydantic is not installed in this environment
    Story = None

from fakes import valid_story


@unittest.skipIf(Story is None, "pydantic is not installed")
class CharacterBibleTests(unittest.TestCase):
    def test_complete_bible_has_no_problems(self):
        self.assertEqual(bible_problems(Story.model_validate(valid_story())), [])

    def test_lists_every_missing_detail(self):
        data = valid_story()
        data["characters"][0].update(hair="", clothing=" ", colors=[], distinctive_features="")
        problems = bible_problems(Story.model_validate(data))
        self.assertEqual(len(problems), 1)
        self.assertIn("rahim", problems[0])
        for name in ("hair", "clothing", "distinctive_features", "colors"):
            self.assertIn(name, problems[0])

    def test_none_is_a_valid_distinctive_feature(self):
        data = valid_story()
        data["characters"][0]["distinctive_features"] = "none"
        self.assertEqual(bible_problems(Story.model_validate(data)), [])


@unittest.skipIf(Story is None, "pydantic is not installed")
class SceneConsistencyTests(unittest.TestCase):
    def test_consistent_scenes_have_no_problems(self):
        self.assertEqual(scene_problems(Story.model_validate(valid_story())), [])

    def test_non_sequential_ids_are_reported(self):
        data = valid_story()
        data["scenes"][1]["id"] = "scene-004"
        problems = scene_problems(Story.model_validate(data))
        self.assertTrue(any("scene-001" in p for p in problems))

    def test_speaker_must_be_present(self):
        data = valid_story()
        data["scenes"][0]["characters_present"] = ["rahim"]
        problems = scene_problems(Story.model_validate(data))
        self.assertEqual(len(problems), 1)
        self.assertIn("nila", problems[0])


@unittest.skipIf(Story is None, "pydantic is not installed")
class PromptTests(unittest.TestCase):
    def test_example_in_the_prompt_is_a_valid_story(self):
        Story.model_validate(EXAMPLE_STORY)
        self.assertEqual(bible_problems(Story.model_validate(EXAMPLE_STORY)), [])
        self.assertEqual(scene_problems(Story.model_validate(EXAMPLE_STORY)), [])

    def test_prompt_contains_bible_and_scene_rules_and_example(self):
        prompt = system_prompt(Language.EN)
        self.assertIn("Character Bible", prompt)
        self.assertIn("characters_present", prompt)
        self.assertIn('"title": "The Lantern"', prompt)


if __name__ == "__main__":
    unittest.main()
