"""Story engine v2 (update plan v2, Phase 10): the program builds the structure, the model only tags.

    clean -> beats (segmenter) -> scenes (planner) -> Story Card (1 call) -> speakers (code)
          -> Scene Director (a few scenes per call) -> storyboard (assemble) -> checks (validators)

The writer's narration and dialogue are copied from beats; the model never writes them. Each model call is
small and checked; only a call that fails is asked again, with the reason. After the last try the part gets
safe tags and a flag, and the result says so in `warnings`.
"""
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence

from pydantic import ValidationError

from app.llm.base import (
    LLMAuthError, LLMCancelledError, LLMClient, LLMInvalidOutputError, LLMRateLimitError, LLMResponseError,
    accept_last, with_limits,
)
from app.schemas.story import Language
from app.story_engine.analyzer import AnalysisCancelled, AnalysisResult, StoryAnalysisError, summarize_validation_error
from app.story_engine.assemble import build_story, inherit
from app.story_engine.clean import CleanStory
from app.story_engine.director import (
    INFO, REVIEW, Fixed, SceneTags, apply_fixed, chunk_plans, director_messages, director_schema, parse_director,
    resolve_hints, safe_tags, scene_uid, summarize,
)
from app.story_engine.gate import storyboard_problems
from app.story_engine.planner import ScenePlan, StoryTooLongError, plan_scenes, scene_floor, total_seconds
from app.story_engine.segmenter import Segmented, segment
from app.story_engine.speakers import Named, Resolution, resolve_speakers
from app.story_engine.story_card import (
    StoryCard, card_messages, card_schema, fallback_card, parse_card,
)
from app.story_engine.vocab import Vocabulary, load_vocabulary

CARD_MAX_TOKENS = 1800
DIRECTOR_MAX_TOKENS = 1600

# (stage, fraction 0..1 of the whole analysis, message)
ProgressCallback = Callable[[str, float, str], None]


@dataclass(frozen=True)
class EngineResult(AnalysisResult):
    """An AnalysisResult that also says what the engine learned about the story."""
    mode: str = "prose"                 # "script" or "prose"
    estimated_seconds: float = 0.0      # how long the story is when read aloud at a natural pace
    scene_count: int = 0
    min_scenes: int = 0                 # the fewest scenes the approve gate accepts
    notes: tuple = ()                   # things worth telling the person (not problems)


def _is_hard(exc: Exception) -> bool:
    """An error that asking again will not fix: the person must act (key, limit)."""
    return isinstance(exc, (LLMAuthError, LLMRateLimitError))


def _is_bad_answer(exc: Exception) -> bool:
    """The model answered but not usably (it could not make valid JSON). Another try, with the reason, may fix it."""
    return isinstance(exc, LLMInvalidOutputError)


class StoryDirector:
    def __init__(self, llm: LLMClient, *, max_retries: int = 2, vocab: Optional[Vocabulary] = None,
                 drop_speaker_tags: bool = True, chars_per_second: Optional[float] = None):
        self._llm = llm
        self._attempts = max(1, max_retries + 1)
        self._vocab = vocab or load_vocabulary()
        self._drop_tags = drop_speaker_tags
        self._rate = chars_per_second
        self._calls = 0

    @property
    def attempts(self) -> int:
        """How many model calls have been made so far."""
        return self._calls

    # --- helpers -----------------------------------------------------------------------------------------

    def _check_cancel(self, should_cancel: Optional[Callable[[], bool]]) -> None:
        if should_cancel is not None and should_cancel():
            raise AnalysisCancelled(self._calls)

    def _ask(self, llm: LLMClient, messages: list, schema: dict) -> str:
        self._calls += 1
        try:
            return llm.chat_json(messages, schema)
        except LLMCancelledError:
            raise AnalysisCancelled(self._calls)

    # --- the analysis ------------------------------------------------------------------------------------

    def analyze(self, story: CleanStory, language: Language, *, on_progress: Optional[ProgressCallback] = None,
                should_cancel: Optional[Callable[[], bool]] = None) -> EngineResult:
        say = on_progress or (lambda stage, fraction, message: None)
        self._calls = 0
        notes: List[str] = []
        warnings: List[str] = []

        say("segmenting", 0.02, "Cutting the story into lines and finding who speaks")
        segmented = segment(story, language.value, drop_speaker_tags=self._drop_tags)
        if not segmented.beats:
            raise StoryAnalysisError("The story has no text to turn into scenes.", attempts=0,
                                     last_error="no sentences were found")
        try:
            plans = plan_scenes(segmented.beats, language.value, chars_per_second=self._rate)
        except StoryTooLongError as exc:
            raise StoryAnalysisError(str(exc), attempts=0, last_error="story too long")
        seconds = total_seconds(segmented.beats, language.value, self._rate)
        floor = scene_floor(seconds, len(segmented.beats))
        if segmented.mode == "script":
            notes.append(f"Script mode: {len(segmented.speakers)} speaker(s) found ({', '.join(segmented.speakers)}).")
        if segmented.dropped:
            notes.append(f"{len(segmented.dropped)} speaker phrase(s) such as \"{segmented.dropped[0].text}\" are not read "
                         "aloud, because each line is spoken by its own voice.")
        warnings.extend(segmented.hint_problems())

        card, card_warnings = self._story_card(story, language, segmented, should_cancel, say)
        warnings.extend(card_warnings)
        named = [Named(c.id, c.name_bn, c.name_en) for c in card.characters]
        resolutions = resolve_speakers(segmented, named)

        tags, director_warnings = self._direct(card, plans, segmented, resolutions, language, named, should_cancel, say)
        warnings.extend(director_warnings)
        inherit(tags)

        speaker_ids: Dict[str, Optional[str]] = {}
        by_turn: Dict[str, List[str]] = {}
        for plan, tag in zip(plans, tags):
            for beat in plan.beats:
                if not beat.is_speech:
                    continue
                found = resolutions.get(beat.uid, Resolution(None, "none"))
                who = found.character_id or tag.speakers.get(beat.uid)
                speaker_ids[beat.uid] = who
                if found.source == "alternation" and found.character_id:
                    by_turn.setdefault(tag.uid, [f"{INFO}speaker_by_turn"])
        say("checking", 0.92, "Putting the storyboard together and checking it")
        try:
            result_story = build_story(clean=story, language=language, card=card, plans=plans, tags=tags,
                                       speaker_ids=speaker_ids, vocab=self._vocab, sticky_flags=by_turn)
        except ValidationError as exc:
            raise StoryAnalysisError("The storyboard did not pass the schema.", attempts=self._calls,
                                     last_error=summarize_validation_error(exc))
        problems = storyboard_problems(result_story, story.text)
        warnings.extend(problems)
        for note in getattr(self._llm, "notes", []) or []:
            notes.append(note)
        say("checking", 1.0, "Done")
        return EngineResult(story=result_story, attempts=self._calls, warnings=tuple(dict.fromkeys(warnings)),
                            mode=segmented.mode, estimated_seconds=seconds, scene_count=len(result_story.scenes),
                            min_scenes=floor, notes=tuple(notes))

    # --- stage 1 -------------------------------------------------------------------------------------------

    def _story_card(self, story: CleanStory, language: Language, segmented: Segmented,
                    should_cancel, say: ProgressCallback):
        llm = with_limits(self._llm, max_tokens=CARD_MAX_TOKENS)
        schema = card_schema(self._vocab)
        candidates: List[str] = []
        for beat in segmented.beats:
            if beat.is_speech and beat.speaker_tokens and beat.speaker_tokens[0] not in candidates:
                candidates.append(beat.speaker_tokens[0])
        required = segmented.speakers if segmented.mode == "script" else ()
        previous: Optional[str] = None
        error: Optional[str] = None
        service_error: Optional[Exception] = None   # the last try failed because the service did, not the answer
        for attempt in range(1, self._attempts + 1):
            self._check_cancel(should_cancel)
            say("story_card", 0.05 + 0.02 * attempt, "Asking who is in the story"
                + (f" (try {attempt})" if attempt > 1 else ""))
            messages = card_messages(story.text, language, self._vocab, speakers=required, candidates=candidates[:10],
                                     previous=previous, error=error)
            try:
                raw = self._ask(llm, messages, schema)
            except LLMResponseError as exc:
                if _is_hard(exc):
                    raise
                previous, error = None, str(exc)
                service_error = None if _is_bad_answer(exc) else exc
                continue
            service_error = None
            card, problems = parse_card(raw, story.text, self._vocab, required_names=required)
            if card is not None:
                accept_last(llm)
                return card, []
            previous, error = raw, "; ".join(problems[:6])
        if service_error is not None:
            raise service_error  # the service is failing: say so, do not build a storyboard from nothing
        fallback = fallback_card(segmented, story.title)
        return fallback, [f"The model could not list the characters properly ({error}). They were taken from the "
                          "names found in the text; open the Characters tab and describe each one."]

    # --- stage 2 -------------------------------------------------------------------------------------------

    def _direct(self, card: StoryCard, plans: Sequence[ScenePlan], segmented: Segmented,
                resolutions: Dict[str, Resolution], language: Language, named: Sequence[Named],
                should_cancel, say: ProgressCallback):
        llm = with_limits(self._llm, max_tokens=DIRECTOR_MAX_TOKENS)
        character_ids = [c.id for c in card.characters]
        fixed_by_scene: Dict[str, Fixed] = {}
        sticky_location: Optional[str] = None
        sticky_time: Optional[str] = None
        for plan in plans:
            fixed = resolve_hints(plan.hints, self._vocab, named)
            if fixed.location:
                sticky_location = fixed.location
            elif sticky_location:
                fixed.location = sticky_location
            if fixed.time_of_day:
                sticky_time = fixed.time_of_day
            elif sticky_time:
                fixed.time_of_day = sticky_time
            fixed_by_scene[scene_uid(plan.index)] = fixed

        speaker_of = {uid: r.character_id for uid, r in resolutions.items()}
        all_tags: List[SceneTags] = []
        warnings: List[str] = []
        previous_tags: Optional[SceneTags] = None
        chunks = chunk_plans(plans)
        for number, chunk in enumerate(chunks, 1):
            first, last = chunk[0].index, chunk[-1].index
            say("scenes", 0.15 + 0.75 * (number - 1) / len(chunks),
                f"Tagging scenes {first}-{last} of {len(plans)}" if first != last else f"Tagging scene {first} of {len(plans)}")
            dialogue_uids = [b.uid for p in chunk for b in p.beats if b.is_speech]
            unresolved = [u for u in dialogue_uids if speaker_of.get(u) is None]
            scene_uids = [scene_uid(p.index) for p in chunk]
            schema = director_schema(self._vocab, character_ids, scene_uids, dialogue_uids, unresolved)
            summary = summarize(previous_tags) if previous_tags else None
            previous_raw: Optional[str] = None
            error: Optional[str] = None
            chunk_tags: List[SceneTags] = []
            service_error: Optional[Exception] = None
            for attempt in range(1, self._attempts + 1):
                self._check_cancel(should_cancel)
                messages = director_messages(card, chunk, self._vocab, previous_summary=summary, speaker_of=speaker_of,
                                             fixed=fixed_by_scene, language=language, previous=previous_raw, error=error)
                try:
                    raw = self._ask(llm, messages, schema)
                except LLMResponseError as exc:
                    if _is_hard(exc):
                        raise
                    previous_raw, error = None, str(exc)
                    service_error = None if _is_bad_answer(exc) else exc
                    continue
                service_error = None
                chunk_tags, problems = parse_director(raw, chunk, self._vocab, character_ids, dialogue_uids, unresolved)
                if chunk_tags:
                    accept_last(llm)
                    break
                previous_raw, error = raw, "; ".join(problems[:6])
            if not chunk_tags and service_error is not None:
                raise service_error
            if not chunk_tags:
                warnings.append(f"The model could not tag scene(s) {first}-{last} properly ({error}); they got safe tags "
                                "and need review.")
                chunk_tags = []
                for plan in chunk:
                    speakers_here = [speaker_of.get(b.uid) for b in plan.beats if b.is_speech]
                    chunk_tags.append(safe_tags(plan, previous_tags, [s for s in speakers_here if s]))
                    previous_tags = chunk_tags[-1]
            for plan, tags in zip(chunk, chunk_tags):
                apply_fixed(tags, fixed_by_scene[tags.uid])
                previous_tags = tags
            all_tags.extend(chunk_tags)
        return all_tags, warnings
