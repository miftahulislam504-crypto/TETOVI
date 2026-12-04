"""Phase 9.5: the gate reads one list of validators, so later phases can add theirs."""
import unittest
from unittest import mock

from app.schemas.story import Story
from app.story_engine import gate
from fakes import valid_story


class GateTests(unittest.TestCase):
    def test_a_valid_story_has_no_problems(self):
        self.assertEqual(gate.storyboard_problems(Story.model_validate(valid_story())), [])

    def test_the_existing_bible_and_scene_checks_are_in_the_gate(self):
        data = valid_story()
        data["characters"][0]["hair"] = ""
        data["scenes"][1]["dialogue"] = [{"character_id": "rahim", "text": "Hold on.", "emotion": "calm"}]
        data["scenes"][1]["characters_present"] = ["nila"]
        problems = gate.storyboard_problems(Story.model_validate(data))
        self.assertTrue(any("rahim" in p and "hair" in p for p in problems), problems)
        self.assertTrue(any("scene-002" in p and "characters_present" in p for p in problems), problems)

    def test_a_validator_added_to_the_list_is_used(self):
        story = Story.model_validate(valid_story())
        with mock.patch.object(gate, "VALIDATORS", gate.VALIDATORS + [lambda s: ["a sentence is repeated"]]):
            self.assertEqual(gate.storyboard_problems(story), ["a sentence is repeated"])

    def test_problems_come_in_validator_order(self):
        story = Story.model_validate(valid_story())
        with mock.patch.object(gate, "VALIDATORS", [lambda s: ["first"], lambda s: ["second", "third"]]):
            self.assertEqual(gate.storyboard_problems(story), ["first", "second", "third"])


if __name__ == "__main__":
    unittest.main()
