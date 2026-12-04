"""Story analysis: LLM call, JSON extraction, schema validation, bounded retry."""
from dataclasses import dataclass
from typing import Callable, Optional

from pydantic import ValidationError

from app.llm.base import LLMClient
from app.schemas.story import Language, Story
from app.story_engine.character_builder import bible_problems
from app.story_engine.json_extract import JSONExtractError, extract_json
from app.story_engine.llm_schema import require_all_properties, without_properties
from app.story_engine.prompts import build_messages
from app.story_engine.scene_builder import scene_problems


class StoryAnalysisError(Exception):
    """The model never produced output that passes validation."""

    def __init__(self, message: str, *, attempts: int, last_error: str):
        super().__init__(message)
        self.attempts = attempts
        self.last_error = last_error


class AnalysisCancelled(Exception):
    """The person stopped the analysis."""

    def __init__(self, attempts: int = 0):
        super().__init__("The analysis was stopped.")
        self.attempts = attempts


@dataclass(frozen=True)
class AnalysisResult:
    story: Story
    attempts: int
    # Quality problems still present after the last attempt. The story is schema-valid,
    # so the user can fix them in the storyboard editor.
    warnings: tuple = ()


def summarize_validation_error(exc: ValidationError, limit: int = 8) -> str:
    errors = exc.errors()
    parts = []
    for err in errors[:limit]:
        location = ".".join(str(part) for part in err["loc"]) or "(root)"
        parts.append(f"{location}: {err['msg']}")
    if len(errors) > limit:
        parts.append(f"and {len(errors) - limit} more errors")
    return "; ".join(parts)


class StoryAnalyzer:
    """LLM connection errors are not retried; they propagate to the caller.

    An attempt is retried when the output is not valid JSON, fails the schema, or has
    quality problems (incomplete Character Bible, inconsistent scenes). If attempts run out
    and a schema-valid story exists, it is returned with its remaining problems as warnings.
    """

    def __init__(self, llm: LLMClient, max_retries: int = 2):
        self._llm = llm
        self._max_attempts = max(1, max_retries + 1)
        self.attempts = 0

    def analyze(self, story_text: str, language: Language, *,
                on_stage: Optional[Callable[[str, int, int], None]] = None,
                should_cancel: Optional[Callable[[], bool]] = None) -> AnalysisResult:
        """`on_stage(stage, attempt, attempts)` hears "asking" before each model call and "checking"
        after it. `should_cancel()` is asked between steps; True raises AnalysisCancelled."""
        # `direction` is written by the story engine v2, not asked of a one-call model.
        schema = without_properties(require_all_properties(Story.model_json_schema()), "direction")
        previous: Optional[str] = None
        last_error = ""
        best: Optional[tuple] = None  # latest schema-valid story and its problems
        self.attempts = 0

        def stage(name: str, attempt: int) -> None:
            if should_cancel is not None and should_cancel():
                raise AnalysisCancelled(self.attempts)
            if on_stage is not None:
                on_stage(name, attempt, self._max_attempts)

        for attempt in range(1, self._max_attempts + 1):
            self.attempts = attempt
            messages = build_messages(story_text, language, previous_output=previous,
                                      error=last_error or None)
            stage("asking", attempt)
            raw = self._llm.chat_json(messages, schema)
            stage("checking", attempt)
            try:
                story = Story.model_validate(extract_json(raw))
            except JSONExtractError as exc:
                previous, last_error = raw, str(exc)
                continue
            except ValidationError as exc:
                previous, last_error = raw, summarize_validation_error(exc)
                continue

            # The project's language is the source of truth, not the model's guess.
            story = story.model_copy(update={"language": language})
            problems = bible_problems(story) + scene_problems(story)
            if not problems:
                return AnalysisResult(story=story, attempts=attempt)
            best = (story, problems)
            previous, last_error = raw, "; ".join(problems)

        if best is not None:
            return AnalysisResult(story=best[0], attempts=self._max_attempts, warnings=tuple(best[1]))
        raise StoryAnalysisError(
            f"The model output failed validation after {self._max_attempts} attempts.",
            attempts=self._max_attempts,
            last_error=last_error,
        )
