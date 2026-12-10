"""The scorecard tool (plan 15): it must agree with the gate and fail when a target is missed."""
import json
import pathlib
import tempfile
import unittest

from fastapi.testclient import TestClient

from app.main import create_app
from tools.eval_story import MockDirector, evaluate, main
from app.story_engine.clean import clean_story
from app.story_engine.segmenter import segment
from app.story_engine.story_card import fallback_card

GOLDEN = pathlib.Path(__file__).parent / "fixtures" / "golden"


def mock_for(path):
    seg = segment(clean_story(path.read_text(encoding="utf-8")))
    return MockDirector([c.name_bn for c in fallback_card(seg).characters])


class Scorecard(unittest.TestCase):
    def test_both_fixtures_meet_every_measured_target_without_a_model(self):
        for name in ("g1_dialogue_script.bn.txt", "g4_folk_prose.bn.txt"):
            path = GOLDEN / name
            expect = None
            sibling = path.with_suffix("").with_suffix(".expect.json")
            if sibling.exists():
                expect = json.loads(sibling.read_text(encoding="utf-8"))
            report = evaluate(path, mock_for(path), expect)
            self.assertTrue(report.passed, [s.line() for s in report.scores if s.ok is False])
            self.assertEqual(report.problems, [])

    def test_a_wrong_expectation_fails_the_scorecard(self):
        path = GOLDEN / "g1_dialogue_script.bn.txt"
        report = evaluate(path, mock_for(path), {"dialogue_speakers": ["স্যার"] * 11})
        self.assertFalse(report.passed)

    def test_the_exit_code_says_pass_or_fail(self):
        path = str(GOLDEN / "g1_dialogue_script.bn.txt")
        self.assertEqual(main([path]), 0)
        with tempfile.TemporaryDirectory() as tmp:
            bad = pathlib.Path(tmp) / "e.json"
            bad.write_text(json.dumps({"dialogue_speakers": ["x"] * 11}), encoding="utf-8")
            self.assertEqual(main([path, "--expect", str(bad)]), 1)


class VocabularyRoute(unittest.TestCase):
    def test_the_editor_can_list_the_allowed_places(self):
        body = TestClient(create_app()).get("/api/vocabulary").json()
        self.assertIn({"id": "library", "label": "library", "art": "exact"}, body["locations"])  # Phase 11 added `art`
        self.assertIn({"id": "kitchen", "label": "kitchen", "art": "none"}, body["locations"])
        self.assertGreater(len(body["poses"]), 10)


if __name__ == "__main__":
    unittest.main()
