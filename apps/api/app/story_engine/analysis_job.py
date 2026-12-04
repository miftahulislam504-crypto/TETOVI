"""Analyze a story in the background and report how far it has got.

The request that starts an analysis returns at once with a job id. This worker does the slow part
(the language model) and writes the stage, progress and outcome on the job row; the page reads
them. Every failure ends as a message that says what went wrong and what to do about it.
"""
import logging
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from app.llm.base import (
    LLMAuthError, LLMCancelledError, LLMClient, LLMRateLimitError, LLMResponseError, LLMTimeoutError,
    LLMUnavailableError, bind_hooks, provider_of,
)
from app.render_engine.jobs import RenderJobs, open_connection
from app.repositories import projects as repo
from app.schemas.story import Language
from app.story_engine.analyzer import AnalysisCancelled, StoryAnalysisError, StoryAnalyzer
from app.story_engine.clean import clean_story
from app.story_engine.pipeline import EngineResult, StoryDirector

logger = logging.getLogger(__name__)

JOB_ANALYZE_STORY = "analyze_story"
# The model is the slow part; one analysis at a time keeps a small machine from being swamped.
ANALYSIS_JOBS = RenderJobs(max_workers=1, name="analyze")

# Where each stage sits on the 0..1 bar. The model call takes most of it and is split by attempt.
_READ, _CLEAN, _MODEL_FROM, _MODEL_SPAN, _SAVE = 0.02, 0.05, 0.08, 0.84, 0.95
# The first attempt is the one that almost always succeeds, so it gets most of the model's part of the bar;
# retries share the rest. Splitting it evenly would leave the bar near the start while the only attempt runs.
_FIRST_ATTEMPT_SHARE = 0.7
# How many characters a typical answer has, to move the bar while the model writes. It is a guess:
# the bar only needs to move, and it never passes the end of the attempt.
_TYPICAL_ANSWER_CHARS = 6000


def failure_text(exc: Exception, model: str = "", provider: str = "ollama") -> str:
    """What went wrong and what to do, in one or two sentences."""
    cloud = provider != "ollama"
    if isinstance(exc, LLMAuthError):
        return f"{exc} Fix the key, or set LLM_PROVIDER=ollama to use the local model."
    if isinstance(exc, LLMRateLimitError):
        return (f"{exc} Wait and try again, or set LLM_PROVIDER=ollama to use the local model. "
                "(With LLM_FALLBACK_TO_OLLAMA=1 the local model takes over by itself when Ollama is running.)")
    if isinstance(exc, LLMTimeoutError):
        return (f"{exc} A model that is still loading, or a machine that is too slow for it, "
                "does this. Wait a minute and try again, or choose a smaller model.")
    if isinstance(exc, LLMUnavailableError):
        if cloud:
            return f"{exc} Check the internet connection, or set LLM_PROVIDER=ollama to use the local model."
        return f"{exc} Start Ollama (run `ollama serve`) and open System check to see what else is missing."
    if isinstance(exc, LLMResponseError):
        text = str(exc)
        if not cloud and "not found" in text.lower() and model:
            return f"{text} Install the model with `ollama pull {model}`."
        return f"The language model returned an error: {text}"
    if isinstance(exc, StoryAnalysisError):
        if exc.attempts == 0:
            return f"{exc} Write or paste the story first."
        return (f"The model did not return a valid storyboard after {exc.attempts} attempts. "
                "Try again, or use a larger model.")
    return f"Unexpected error: {exc}. Try again; if it repeats, the API log has the details."


def run_analysis(database_path: Path, job_id: str, project_id: str, llm: LLMClient, max_retries: int,
                 cancel: Optional[threading.Event] = None, *, stream_interval: float = 1.0,
                 engine: str = "legacy", drop_speaker_tags: bool = True) -> None:
    """Run one analysis job to its end. Never raises: the outcome is on the job."""
    cancel = cancel or threading.Event()
    conn = open_connection(database_path)
    try:
        if not repo.claim_job(conn, job_id):
            return  # cancelled while it waited its turn
        _analyze(conn, job_id, project_id, llm, max_retries, cancel, stream_interval, engine, drop_speaker_tags)
    except Exception as exc:  # a bug must not leave the job "running" forever
        logger.exception("analyze-story: unexpected error")
        repo.finish_job(conn, job_id, status="failed", attempts=0, error=failure_text(exc, provider=provider_of(llm)))
    finally:
        conn.close()


def _analyze(conn, job_id, project_id, llm, max_retries, cancel, stream_interval, engine="legacy",
             drop_speaker_tags=True) -> None:
    def stopped() -> bool:
        return cancel.is_set() or repo.job_cancel_requested(conn, job_id)

    def report(stage, progress, message, attempts=None):
        repo.update_job(conn, job_id, stage=stage, progress=progress, message=message, attempts=attempts)

    project = repo.get_project(conn, project_id)
    if project is None:
        repo.finish_job(conn, job_id, status="failed", attempts=0, error="The project was deleted.")
        return
    language = Language(project["language"])

    report("reading", _READ, "Reading the story")
    story_text = clean_story(project["story_text"])
    if not story_text.text.strip():
        repo.finish_job(conn, job_id, status="failed", attempts=0,
                        error="The story has no text once the formatting marks are removed. Write or paste the story first.")
        return
    note = f" Removed: {', '.join(story_text.removed)}." if story_text.removed else ""
    report("cleaning", _CLEAN, f"Story has {len(story_text.paragraphs)} paragraphs.{note}")

    state = {"attempt": 1, "attempts": 1, "last_write": 0.0}

    def attempt_range(attempt: int, attempts: int) -> tuple:
        """Where on the bar this attempt starts, and how much of the bar it covers."""
        if attempts == 1:
            return _MODEL_FROM, _MODEL_SPAN
        first = _MODEL_SPAN * _FIRST_ATTEMPT_SHARE
        if attempt == 1:
            return _MODEL_FROM, first
        each = (_MODEL_SPAN - first) / (attempts - 1)
        return _MODEL_FROM + first + each * (attempt - 2), each

    def on_stage(name: str, attempt: int, attempts: int) -> None:
        state["attempt"], state["attempts"] = attempt, attempts
        start, span = attempt_range(attempt, attempts)
        if name == "asking":
            report("asking_model", start, f"Asking the model (attempt {attempt} of {attempts})", attempt)
        else:
            report("checking", start + span * 0.95, f"Checking the answer (attempt {attempt} of {attempts})", attempt)

    def on_stream(characters: int) -> None:
        now = time.monotonic()
        if now - state["last_write"] < stream_interval:
            return
        state["last_write"] = now
        attempt, attempts = state["attempt"], state["attempts"]
        start, span = attempt_range(attempt, attempts)
        report("asking_model", start + span * min(characters / _TYPICAL_ANSWER_CHARS, 0.9),
               f"The model is writing the storyboard (attempt {attempt} of {attempts}, {characters:,} characters so far)")

    def on_progress(stage: str, fraction: float, message: str) -> None:
        # The story engine v2 reports its own stages (many small calls), so the bar follows them.
        report(stage, _MODEL_FROM + _MODEL_SPAN * min(max(fraction, 0.0), 1.0), message, analyzer.attempts)

    if engine == "v2":
        # Many small calls: there is no one long answer to stream, and the bar moves per call.
        analyzer = StoryDirector(bind_hooks(llm, cancel=cancel), max_retries=max_retries,
                                 drop_speaker_tags=drop_speaker_tags)

        def run():
            return analyzer.analyze(story_text, language, on_progress=on_progress, should_cancel=stopped)
    else:
        analyzer = StoryAnalyzer(bind_hooks(llm, cancel=cancel, on_stream=on_stream), max_retries=max_retries)

        def run():
            return analyzer.analyze(story_text.text, language, on_stage=on_stage, should_cancel=stopped)

    try:
        result = run()
    except (AnalysisCancelled, LLMCancelledError):
        repo.finish_job(conn, job_id, status="cancelled", attempts=analyzer.attempts,
                        message="Stopped. The storyboard was not changed.")
        return
    except (LLMUnavailableError, LLMResponseError) as exc:
        logger.warning("analyze-story: %s", exc)
        repo.finish_job(conn, job_id, status="failed", attempts=analyzer.attempts,
                        error=failure_text(exc, getattr(llm, "model", ""), provider_of(llm)))
        return
    except StoryAnalysisError as exc:
        logger.warning("analyze-story: validation failed: %s", exc.last_error)
        repo.finish_job(conn, job_id, status="failed", attempts=exc.attempts, error=failure_text(exc))
        return

    if stopped():
        repo.finish_job(conn, job_id, status="cancelled", attempts=result.attempts,
                        message="Stopped. The storyboard was not changed.")
        return

    report("saving", _SAVE, "Saving the storyboard")
    current = repo.get_project(conn, project_id)
    if current is None:
        repo.finish_job(conn, job_id, status="failed", attempts=result.attempts, error="The project was deleted.")
        return
    if current["story_text"] != project["story_text"] or current["language"] != project["language"]:
        repo.finish_job(conn, job_id, status="failed", attempts=result.attempts,
                        error="The story was edited while it was being analyzed, so the result no longer fits it. Run it again.")
        return

    story = result.story
    # The title the writer put at the top is theirs; the model's guess is only the fallback.
    if story_text.title and len(story_text.title) <= 120:
        story = story.model_copy(update={"title": story_text.title})
    repo.save_storyboard(conn, project_id, story.model_dump(mode="json"))
    repo.finish_job(conn, job_id, status="succeeded", attempts=result.attempts, warnings=list(result.warnings),
                    message=_done_message(result))


def _done_message(result) -> str:
    problems = len(result.warnings)
    if isinstance(result, EngineResult):
        text = f"The storyboard is ready: {result.scene_count} scenes, about {result.estimated_seconds:.0f} s when read aloud."
        if problems:
            text += f" {problems} problem(s) to fix in the editor."
        return " ".join([text, *result.notes])[:900]
    return "The storyboard is ready." if not problems else f"The storyboard is ready, with {problems} problem(s) to fix in the editor."


def start_analysis(database_path: Path, job_id: str, project_id: str, llm: LLMClient, max_retries: int,
                   submit: Callable = None, *, engine: str = "legacy", drop_speaker_tags: bool = True) -> None:
    """Hand an analysis to the background worker. `submit` is for tests; the default is the real pool."""
    pool_submit = submit or ANALYSIS_JOBS.submit
    pool_submit(job_id, lambda cancel: run_analysis(database_path, job_id, project_id, llm, max_retries, cancel,
                                                    engine=engine, drop_speaker_tags=drop_speaker_tags))
