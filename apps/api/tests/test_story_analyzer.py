import json
import unittest

try:
    from app.llm.base import LLMUnavailableError
    from app.schemas.story import Language
    from app.story_engine.analyzer import StoryAnalysisError, StoryAnalyzer
except ImportError:  # pydantic is not installed in this environment
    StoryAnalyzer = None

from fakes import FakeLLM, valid_story, valid_story_json


@unittest.skipIf(StoryAnalyzer is None, "pydantic is not installed")
class StoryAnalyzerTests(unittest.TestCase):
    def test_valid_output_on_first_attempt(self):
        llm = FakeLLM([valid_story_json()])
        result = StoryAnalyzer(llm).analyze("A story.", Language.EN)
        self.assertEqual(result.attempts, 1)
        self.assertEqual(result.story.scenes[0].id, "scene-001")
        self.assertIn("scenes", llm.calls[0]["json_schema"]["properties"])

    def test_fenced_output_is_accepted(self):
        llm = FakeLLM(["```json\n" + valid_story_json() + "\n```"])
        self.assertEqual(StoryAnalyzer(llm).analyze("A story.", Language.EN).attempts, 1)

    def test_retries_with_error_feedback_then_succeeds(self):
        llm = FakeLLM(["not json at all", valid_story_json()])
        result = StoryAnalyzer(llm, max_retries=2).analyze("A story.", Language.EN)
        self.assertEqual(result.attempts, 2)
        retry_messages = llm.calls[1]["messages"]
        self.assertEqual(retry_messages[-2]["role"], "assistant")
        self.assertIn("rejected", retry_messages[-1]["content"])

    def test_schema_violation_is_reported_back_to_the_model(self):
        broken = valid_story()
        broken["scenes"][0]["emotion"] = "ecstatic"
        llm = FakeLLM([json.dumps(broken), valid_story_json()])
        StoryAnalyzer(llm).analyze("A story.", Language.EN)
        self.assertIn("scenes.0.emotion", llm.calls[1]["messages"][-1]["content"])

    def test_gives_up_after_max_attempts(self):
        llm = FakeLLM(["bad", "bad", "bad"])
        analyzer = StoryAnalyzer(llm, max_retries=2)
        with self.assertRaises(StoryAnalysisError) as ctx:
            analyzer.analyze("A story.", Language.EN)
        self.assertEqual(ctx.exception.attempts, 3)
        self.assertEqual(len(llm.calls), 3)

    def test_connection_errors_are_not_retried(self):
        llm = FakeLLM([LLMUnavailableError("down"), valid_story_json()])
        analyzer = StoryAnalyzer(llm, max_retries=2)
        with self.assertRaises(LLMUnavailableError):
            analyzer.analyze("A story.", Language.EN)
        self.assertEqual(len(llm.calls), 1)
        self.assertEqual(analyzer.attempts, 1)

    def test_project_language_overrides_model_language(self):
        llm = FakeLLM([valid_story_json(language="en")])
        result = StoryAnalyzer(llm).analyze("রহিম নদীর পাড়ে।", Language.BN)
        self.assertEqual(result.story.language, Language.BN)

    def test_prompt_names_the_story_language(self):
        llm = FakeLLM([valid_story_json()])
        StoryAnalyzer(llm).analyze("রহিম নদীর পাড়ে।", Language.BN)
        system = llm.calls[0]["messages"][0]["content"]
        self.assertIn("Bengali", system)
        self.assertIn("রহিম নদীর পাড়ে।", llm.calls[0]["messages"][1]["content"])


    def test_incomplete_bible_triggers_retry_with_feedback(self):
        incomplete = valid_story()
        incomplete["characters"][0]["hair"] = ""
        incomplete["characters"][0]["colors"] = []
        llm = FakeLLM([json.dumps(incomplete), valid_story_json()])
        result = StoryAnalyzer(llm).analyze("A story.", Language.EN)
        self.assertEqual(result.attempts, 2)
        self.assertEqual(result.warnings, ())
        self.assertIn("hair, colors", llm.calls[1]["messages"][-1]["content"])

    def test_unfixed_quality_problems_become_warnings(self):
        incomplete = valid_story()
        incomplete["characters"][1]["clothing"] = ""
        llm = FakeLLM([json.dumps(incomplete), json.dumps(incomplete)])
        result = StoryAnalyzer(llm, max_retries=1).analyze("A story.", Language.EN)
        self.assertEqual(len(result.warnings), 1)
        self.assertIn("nila", result.warnings[0])
        self.assertEqual(result.story.scenes[0].id, "scene-001")

    def test_earlier_valid_story_is_kept_when_a_later_attempt_breaks(self):
        incomplete = valid_story()
        incomplete["characters"][1]["clothing"] = ""
        llm = FakeLLM([json.dumps(incomplete), "not json"])
        result = StoryAnalyzer(llm, max_retries=1).analyze("A story.", Language.EN)
        self.assertEqual(len(result.warnings), 1)

    def test_speaker_missing_from_characters_present_is_a_problem(self):
        broken = valid_story()
        broken["scenes"][0]["characters_present"] = ["rahim"]  # nila speaks but is absent
        llm = FakeLLM([json.dumps(broken), valid_story_json()])
        result = StoryAnalyzer(llm).analyze("A story.", Language.EN)
        self.assertEqual(result.attempts, 2)
        self.assertIn("characters_present", llm.calls[1]["messages"][-1]["content"])

    def test_schema_sent_to_the_model_requires_every_field(self):
        llm = FakeLLM([valid_story_json()])
        StoryAnalyzer(llm).analyze("A story.", Language.EN)
        schema = llm.calls[0]["json_schema"]
        self.assertIn("camera", schema["$defs"]["Scene"]["required"])
        self.assertIn("hair", schema["$defs"]["Character"]["required"])


if __name__ == "__main__":
    unittest.main()
