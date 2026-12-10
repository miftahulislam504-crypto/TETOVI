"""Voice generation for one project: plan, synthesize, store, mix and report state.

Framework-free: the router maps the exceptions below to HTTP status codes.
"""
import shutil
from dataclasses import asdict
from pathlib import Path
from typing import Dict, List, Optional

from app.repositories import audio as audio_repo
from app.repositories import cast as cast_repo
from app.repositories import voice_ratings as ratings_repo
from app.voice_engine.cast_suggest import suggest_cast
from app.voice_engine.voice_test import apply_ratings
from app.repositories import voice_settings as settings_repo
from app.tts.base import TTSEngine, TTSSynthesisError, TTSUnavailableError
from app.tts.registry import VoiceRegistry
from app.voice_engine.audio import (
    AudioProcessingError, AudioProcessor, FFmpegNotFoundError, write_atomic,
)
from app.voice_engine.emotion import clean_overrides
from app.voice_engine.emotion_model import EmotionModelError, clean_model
from app.voice_engine.mixer import MixItem, mix_scene
from app.voice_engine.planner import SegmentPlan, build_plan
from app.voice_engine.pronunciation import PronunciationError, PronunciationStore
from app.voice_engine import qa as audio_qa
from app.voice_engine.speech import ENGLISH_POLICIES, SpeechPrep
from app.voice_engine.subtitles import TimedChunk, build_cues, format_srt
from app.voice_engine.synth import EmptyTextError, synthesize_segment
from app.voice_engine.text import chunk_text, normalize_text


class VoiceError(Exception):
    """Base class for problems the caller can fix."""


class VoiceNotReadyError(VoiceError):
    """The project is not in a state where this can be done (HTTP 409)."""


class VoiceSelectionError(VoiceError):
    """The selected voice cannot be used for this project (HTTP 422)."""


class SegmentNotFoundError(VoiceError):
    """No such segment or scene in the current storyboard (HTTP 404)."""


def remove_project_audio(audio_dir: Path, project_id: str) -> None:
    shutil.rmtree(Path(audio_dir) / project_id, ignore_errors=True)


class VoiceService:
    def __init__(self, conn, registry: VoiceRegistry, processor: AudioProcessor, audio_dir: Path,
                 pronunciation: Optional[PronunciationStore] = None):
        self.conn = conn
        self.registry = registry
        self.processor = processor
        self.audio_dir = Path(audio_dir)
        self.pronunciation = pronunciation  # Phase 12.1; without it numbers and English words are still prepared

    # ---- speech preparation (Phase 12.1) -------------------------------------------------

    def _speech(self, project: dict) -> SpeechPrep:
        """How the written text becomes the spoken text for this project."""
        compiled = self.pronunciation.compiled() if self.pronunciation is not None else None
        return SpeechPrep(project.get("language", "bn"),
                          settings_repo.get_english_words(self.conn, project["id"]), compiled)

    def set_english_words(self, project: dict, policy: str) -> None:
        """Choose how English words in Bengali text are spoken. Lines whose spoken form changes become stale."""
        if policy not in ENGLISH_POLICIES:
            raise VoiceSelectionError(f"english_words must be one of: {', '.join(ENGLISH_POLICIES)}.")
        settings_repo.save_english_words(self.conn, project["id"], policy)

    def pronunciation_entries(self) -> dict:
        return self.pronunciation.entries() if self.pronunciation is not None else {}

    def save_pronunciation(self, entries: dict) -> dict:
        if self.pronunciation is None:
            raise VoiceSelectionError("No pronunciation file is configured.")
        try:
            return self.pronunciation.save(entries)
        except PronunciationError as exc:
            raise VoiceSelectionError(str(exc)) from exc

    # ---- paths -------------------------------------------------------------------------

    def _project_dir(self, project_id: str) -> Path:
        return self.audio_dir / project_id

    def segment_path(self, project_id: str, segment_id: str) -> Path:
        return self._project_dir(project_id) / "segments" / f"{segment_id}.wav"

    def scene_path(self, project_id: str, scene_id: str) -> Path:
        return self._project_dir(project_id) / "scenes" / f"{scene_id}.wav"

    # ---- planning and state ------------------------------------------------------------

    def _plan(self, project: dict, rows: Dict[str, dict]) -> List[SegmentPlan]:
        storyboard = project["storyboard"]
        if storyboard is None:
            raise VoiceNotReadyError("Generate a storyboard before generating voice.")
        voice_id = project.get("voice_id") or ""
        cast = cast_repo.get_cast(self.conn, project["id"])
        native = frozenset(v for v in {voice_id, *cast.values()} if v and self.registry.is_native(v))
        return build_plan(storyboard, voice_id, {sid: row["overrides"] for sid, row in rows.items()}, cast,
                          emotion_model=settings_repo.get_emotion_model(self.conn, project["id"]),
                          native_voices=native, speech=self._speech(project))

    def _segment_status(self, project_id: str, plan: SegmentPlan, row: Optional[dict]) -> str:
        if row is None:
            return "pending"
        if row["status"] == "failed":
            return "failed"
        has_audio = bool(row["audio_path"]) and self.segment_path(project_id, plan.id).is_file()
        if not has_audio:
            return "pending"
        return "ready" if row["audio_hash"] == plan.audio_hash else "stale"

    @staticmethod
    def _scene_status(statuses: List[str]) -> str:
        if all(s == "ready" for s in statuses):
            return "ready"
        if "failed" in statuses:
            return "failed"
        if all(s == "pending" for s in statuses):
            return "pending"
        return "stale" if "stale" in statuses else "partial"

    def state(self, project: dict) -> dict:
        """Every segment of the current storyboard with its audio status, grouped by scene."""
        project_id = project["id"]
        rows = audio_repo.get_rows(self.conn, project_id)
        plan = self._plan(project, rows)
        by_scene: Dict[str, List[SegmentPlan]] = {}
        for item in plan:
            by_scene.setdefault(item.scene_id, []).append(item)

        # A scene whose segments are all current but that has no timing yet (for example
        # after an interrupted run) is mixed now, so the state never reports it half done.
        healed = False
        for scene_id, items in by_scene.items():
            current = all(self._segment_status(project_id, p, rows.get(p.id)) == "ready" for p in items)
            if current and any(rows[p.id]["start_seconds"] is None for p in items):
                healed = self._mix_if_ready(project, scene_id) or healed
        if healed:
            rows = audio_repo.get_rows(self.conn, project_id)

        scenes, total, all_ready = [], 0.0, True
        for scene in project["storyboard"]["scenes"]:
            items = by_scene.get(scene["id"], [])
            if not items:
                continue
            statuses = [self._segment_status(project_id, p, rows.get(p.id)) for p in items]
            status = self._scene_status(statuses)
            segments, duration = [], None
            for item, seg_status in zip(items, statuses):
                row = rows.get(item.id) or {}
                timed = status == "ready" and row.get("start_seconds") is not None
                segments.append({
                    "id": item.id, "scene_id": item.scene_id, "position": item.position,
                    "kind": item.kind, "speaker_id": item.speaker_id, "text": item.text,
                    "emotion": item.emotion, "voice_id": item.voice_id, "status": seg_status,
                    "error": row.get("error") if seg_status == "failed" else None,
                    "duration_seconds": row.get("duration_seconds") if seg_status in ("ready", "stale") else None,
                    "start_seconds": row["start_seconds"] if timed else None,
                    "end_seconds": row["end_seconds"] if timed else None,
                    "audio_version": row.get("audio_hash") if seg_status in ("ready", "stale") else None,
                    "prosody": asdict(item.prosody), "overrides": item.overrides,
                    "chunks": row.get("chunks", []) if seg_status in ("ready", "stale") else [],
                    "spoken": item.spoken if item.spoken and item.spoken != item.text else None,
                    "qa": row.get("qa") if seg_status == "ready" else None,
                })
            if status == "ready" and segments[-1]["end_seconds"] is not None:
                duration = round(segments[-1]["end_seconds"] + items[-1].prosody.pause_after, 3)
            if duration is None:
                all_ready = False
            else:
                total += duration
            scenes.append({"scene_id": scene["id"], "title": scene["title"], "status": status,
                           "duration_seconds": duration, "segments": segments})
        return {
            "voice_id": project.get("voice_id"), "ready": all_ready and bool(scenes),
            "total_duration_seconds": round(total, 3) if all_ready and scenes else None,
            "scenes": scenes, "cast": self._cast_out(project, plan),
            "emotion_model": settings_repo.get_emotion_model(self.conn, project_id),
            "english_words": settings_repo.get_english_words(self.conn, project_id),
            "qa_summary": audio_qa.summarize([seg["qa"] for scene in scenes for seg in scene["segments"]
                                              if seg["status"] == "ready"]),
        }

    def _cast_out(self, project: dict, plan: List[SegmentPlan]) -> List[dict]:
        """Every character of the story with the voice chosen for it, and the one that really speaks."""
        lines: Dict[str, int] = {}
        for item in plan:
            if item.kind == "dialogue":
                lines[item.speaker_id] = lines.get(item.speaker_id, 0) + 1
        cast = cast_repo.get_cast(self.conn, project["id"])
        project_voice = project.get("voice_id") or None
        return [{
            "character_id": c["id"], "name": c["name"], "lines": lines.get(c["id"], 0),
            "voice_id": cast.get(c["id"]), "effective_voice_id": cast.get(c["id"]) or project_voice,
            "gender": c.get("gender", "unknown"), "age_group": c.get("age_group", "unknown"),
        } for c in project["storyboard"]["characters"]]

    def suggest_cast(self, project: dict) -> List[dict]:
        """A proposed voice for every character, from the gender and age kept in the story (Phase 12.3)."""
        storyboard = project["storyboard"]
        if storyboard is None:
            raise VoiceNotReadyError("Generate a storyboard before choosing voices.")
        lines: Dict[str, int] = {}
        for scene in storyboard["scenes"]:
            for line in scene.get("dialogue", []):
                lines[line["character_id"]] = lines.get(line["character_id"], 0) + 1
        voices = apply_ratings(self.registry.describe(), ratings_repo.get_all(self.conn), self.registry)
        return suggest_cast(storyboard["characters"], voices, language=project["language"],
                            narrator_voice_id=project.get("voice_id") or None, lines=lines)

    # ---- validation --------------------------------------------------------------------

    def _engine_for(self, project: dict) -> TTSEngine:
        voice_id = project.get("voice_id")
        if not voice_id:
            raise VoiceNotReadyError("Select a voice before generating voice.")
        spec = self.registry.get(voice_id)
        if spec is None:
            raise VoiceSelectionError(f"The selected voice '{voice_id}' is not available. Choose another voice.")
        if spec.language != project["language"]:
            raise VoiceSelectionError(
                f"The voice '{spec.label}' speaks '{spec.language}', but this project is '{project['language']}'."
            )
        return self.registry.engine(voice_id)

    def _engines_for(self, project: dict, items: List[SegmentPlan]) -> Dict[str, TTSEngine]:
        """One engine per voice that `items` need. The project's own voice is checked first,
        so a project without a usable voice fails exactly as before."""
        engines = {project["voice_id"]: self._engine_for(project)}
        names = {c["id"]: c["name"] for c in project["storyboard"]["characters"]}
        for item in items:
            if item.voice_id in engines:
                continue
            who = names.get(item.speaker_id, item.speaker_id)
            spec = self.registry.get(item.voice_id)
            if spec is None:
                raise VoiceSelectionError(
                    f"The voice '{item.voice_id}' chosen for {who} is not available. Choose another voice for {who}.")
            if spec.language != project["language"]:
                raise VoiceSelectionError(
                    f"The voice '{spec.label}' chosen for {who} speaks '{spec.language}', "
                    f"but this project is '{project['language']}'.")
            engines[item.voice_id] = self.registry.engine(item.voice_id)
        return engines

    @staticmethod
    def _require_approved(project: dict) -> None:
        if project["storyboard"] is None:
            raise VoiceNotReadyError("Generate a storyboard before generating voice.")
        if project["status"] != "approved":
            raise VoiceNotReadyError("Approve the storyboard before generating voice.")

    # ---- generation --------------------------------------------------------------------

    def generate(self, project: dict, *, scene_id: Optional[str] = None, force: bool = False) -> dict:
        """Synthesize the segments that are pending, failed or stale (all of them with `force`).

        Returns {"attempted": n, "generated": n, "failures": [{"segment_id", "error"}]}.
        A voice that cannot run at all (engine or ffmpeg missing) raises instead.
        """
        self._require_approved(project)
        self._engine_for(project)
        if not self.processor.available():
            raise FFmpegNotFoundError("ffmpeg was not found. Install FFmpeg or set FFMPEG_PATH.")
        project_id = project["id"]
        rows = audio_repo.get_rows(self.conn, project_id)
        plan = self._plan(project, rows)
        self._prune(project_id, rows, plan)

        scope = [p for p in plan if scene_id is None or p.scene_id == scene_id]
        if scene_id is not None and not scope:
            raise SegmentNotFoundError(f"Scene '{scene_id}' has nothing to speak.")
        todo = [p for p in scope if force or self._segment_status(project_id, p, rows.get(p.id)) != "ready"]
        engines = self._engines_for(project, todo)

        failures, generated = [], 0
        learned = self._learned_rates(rows, plan)
        for item in todo:
            if self._synthesize_one(engines[item.voice_id], project, item, failures, learned):
                generated += 1
        for touched in sorted({p.scene_id for p in scope}):
            self._mix_if_ready(project, touched)
        return {"attempted": len(todo), "generated": generated, "failures": failures}

    def regenerate_segment(self, project: dict, segment_id: str) -> dict:
        self._require_approved(project)
        self._engine_for(project)
        if not self.processor.available():
            raise FFmpegNotFoundError("ffmpeg was not found. Install FFmpeg or set FFMPEG_PATH.")
        item = self._find(project, segment_id)
        engines = self._engines_for(project, [item])
        failures: List[dict] = []
        rows = audio_repo.get_rows(self.conn, project["id"])
        learned = self._learned_rates({k: v for k, v in rows.items() if k != item.id}, self._plan(project, rows))
        generated = 1 if self._synthesize_one(engines[item.voice_id], project, item, failures, learned) else 0
        self._mix_if_ready(project, item.scene_id)
        return {"attempted": 1, "generated": generated, "failures": failures}

    @staticmethod
    def _learned_rates(rows: Dict[str, dict], plan: List[SegmentPlan]) -> Dict[str, List[float]]:
        """Pace (letters per second at normal speed) of the lines each voice has already spoken here that
        passed the check: the yardstick for the next line of that voice, once there are enough of them."""
        voice_of = {p.id: p.voice_id for p in plan}
        learned: Dict[str, List[float]] = {}
        for sid, row in rows.items():
            qa = row.get("qa") or {}
            rate = (qa.get("metrics") or {}).get("normalized_rate")
            if rate and qa.get("status") in (audio_qa.OK, audio_qa.WARN) and sid in voice_of:
                learned.setdefault(voice_of[sid], []).append(float(rate))
        return learned

    def _check(self, project: dict, item: SegmentPlan, result, learned: Dict[str, List[float]]):
        spec = self.registry.get(item.voice_id)
        return audio_qa.check_line(
            result.wav, spoken_text=result.spoken, speech_seconds=result.speech_seconds,
            gap_seconds=result.gap_seconds, speed=item.prosody.speed, language=project["language"],
            voice_rate=getattr(spec, "chars_per_second", None), learned=learned.get(item.voice_id, []),
            unknown_english=result.unknown_english, digits_left=result.digits_left)

    def _synthesize_one(self, engine: TTSEngine, project: dict, item: SegmentPlan, failures: list,
                        learned: Optional[Dict[str, List[float]]] = None) -> bool:
        project_id = project["id"]
        learned = learned if learned is not None else {}
        speech = self._speech(project)
        # A line that fails the audio check is made once more, because a model can simply have a bad run.
        # A voice that costs credits is not: the second try would be paid for.
        metered = getattr(engine, "estimate_credits", None) is not None
        attempts = 0
        while True:
            attempts += 1
            try:
                result = synthesize_segment(engine, self.processor, item.text, project["language"], item.prosody,
                                            item.direction, speech)
            except (TTSUnavailableError, FFmpegNotFoundError):
                raise
            except (TTSSynthesisError, AudioProcessingError, EmptyTextError) as exc:
                audio_repo.save_failure(self.conn, project_id, item.id, item.scene_id, item.position, str(exc))
                failures.append({"segment_id": item.id, "error": str(exc)})
                return False
            checked = self._check(project, item, result, learned)
            if checked.status == audio_qa.FAIL and attempts == 1 and not metered:
                continue
            break
        qa = {**checked.to_dict(), "attempts": attempts}
        write_atomic(self.segment_path(project_id, item.id), result.wav)
        audio_repo.save_audio(
            self.conn, project_id, item.id, item.scene_id, item.position,
            audio_hash=item.audio_hash, audio_path=f"segments/{item.id}.wav",
            duration_seconds=round(result.duration, 3),
            chunks=[{"text": c.text, "start": c.start, "end": c.end} for c in result.chunks], qa=qa,
        )
        rate = (qa["metrics"] or {}).get("normalized_rate")
        if rate and qa["status"] in (audio_qa.OK, audio_qa.WARN):
            learned.setdefault(item.voice_id, []).append(float(rate))
        return True

    def _prune(self, project_id: str, rows: Dict[str, dict], plan: List[SegmentPlan]) -> None:
        """Forget segments (and files) that the storyboard no longer has."""
        wanted = {p.id for p in plan}
        orphans = [sid for sid in rows if sid not in wanted]
        for sid in orphans:
            self.segment_path(project_id, sid).unlink(missing_ok=True)
        audio_repo.delete_rows(self.conn, project_id, orphans)
        scene_ids = {p.scene_id for p in plan}
        scenes_dir = self._project_dir(project_id) / "scenes"
        if scenes_dir.is_dir():
            for path in scenes_dir.glob("*.wav"):
                if path.stem not in scene_ids:
                    path.unlink(missing_ok=True)

    def _find(self, project: dict, segment_id: str) -> SegmentPlan:
        rows = audio_repo.get_rows(self.conn, project["id"])
        for item in self._plan(project, rows):
            if item.id == segment_id:
                return item
        raise SegmentNotFoundError(f"Segment '{segment_id}' does not exist in this storyboard.")

    # ---- scene mix ---------------------------------------------------------------------

    def _mix_if_ready(self, project: dict, scene_id: str) -> bool:
        """Build the scene track when every segment of the scene has current audio."""
        project_id = project["id"]
        rows = audio_repo.get_rows(self.conn, project_id)
        items = [p for p in self._plan(project, rows) if p.scene_id == scene_id]
        if not items or any(self._segment_status(project_id, p, rows.get(p.id)) != "ready" for p in items):
            return False
        mix_items = [
            MixItem(wav=self.segment_path(project_id, p.id).read_bytes(),
                    pause_before=p.prosody.pause_before, pause_after=p.prosody.pause_after)
            for p in items
        ]
        mixed = mix_scene(mix_items)
        write_atomic(self.scene_path(project_id, scene_id), mixed.wav)
        audio_repo.save_spans(self.conn, project_id, {p.id: span for p, span in zip(items, mixed.spans)})
        return True

    def set_cast(self, project: dict, assignments: Dict[str, Optional[str]]) -> None:
        """Choose the voice of each character; this replaces the whole cast.

        A missing or empty voice means 'use the project's voice'. A character whose voice
        changes gets stale audio, found by the audio hash, and is generated again.
        """
        storyboard = project["storyboard"]
        if storyboard is None:
            raise VoiceNotReadyError("Generate a storyboard before choosing voices.")
        names = {c["id"]: c["name"] for c in storyboard["characters"]}
        chosen: Dict[str, str] = {}
        for character_id, voice_id in assignments.items():
            if character_id not in names:
                raise VoiceSelectionError(f"'{character_id}' is not a character of this story.")
            if not voice_id:
                continue
            spec = self.registry.get(voice_id)
            if spec is None:
                raise VoiceSelectionError(f"The voice '{voice_id}' is not available. Choose another voice for {names[character_id]}.")
            if spec.language != project["language"]:
                raise VoiceSelectionError(
                    f"The voice '{spec.label}' speaks '{spec.language}', but this project is '{project['language']}'.")
            chosen[character_id] = voice_id
        cast_repo.replace_cast(self.conn, project["id"], chosen)

    def set_emotion_model(self, project: dict, model: str) -> None:
        """Choose how emotion is performed. Lines whose sound changes become stale and are made again."""
        try:
            model = clean_model(model)
        except EmotionModelError as exc:
            raise VoiceSelectionError(str(exc)) from exc
        settings_repo.save_emotion_model(self.conn, project["id"], model)
        # The model can change pauses without changing any sound, so scenes whose audio is still
        # current are mixed again now (the same as for a pause set by hand).
        if project.get("storyboard") is not None:
            for scene in project["storyboard"]["scenes"]:
                self._mix_if_ready(project, scene["id"])

    def credit_estimate(self, project: dict) -> dict:
        """What generating the pending lines would cost on a metered voice, at most.

        Lines already spoken (and lines whose audio is cached) cost nothing, so this is an upper bound.
        """
        rows = audio_repo.get_rows(self.conn, project["id"])
        plan = self._plan(project, rows)
        by_voice: Dict[str, float] = {}
        pending = 0
        for item in plan:
            if self._segment_status(project["id"], item, rows.get(item.id)) == "ready":
                continue
            if self.registry.get(item.voice_id) is None:
                continue
            engine = self.registry.engine(item.voice_id)
            estimate = getattr(engine, "estimate_credits", None)
            if estimate is None:
                continue
            text = normalize_text(item.text, project["language"])
            speech = self._speech(project)
            cost = sum(estimate(speech.apply(chunk), item.direction) for chunk in chunk_text(text, engine.max_chars))
            by_voice[item.voice_id] = round(by_voice.get(item.voice_id, 0.0) + cost, 2)
            pending += 1
        total = round(sum(by_voice.values()), 2)
        info = self.registry.credits()
        remaining = info["remaining"]
        return {**info, "pending_segments": pending, "pending_credits": total, "by_voice": by_voice,
                "enough": remaining is None or total <= remaining}

    def set_overrides(self, project: dict, segment_id: str, overrides: Optional[dict]) -> None:
        """Replace a segment's prosody overrides. A pause-only change rebuilds the scene track
        at once; any change to the sound itself leaves the segment stale until regenerated."""
        item = self._find(project, segment_id)
        audio_repo.set_overrides(self.conn, project["id"], item.id, item.scene_id, item.position,
                                 clean_overrides(overrides))
        self._mix_if_ready(project, item.scene_id)

    def ensure_scene_audio(self, project: dict, scene_id: str) -> Optional[Path]:
        """Path of the scene track, rebuilt from ready segments if the file is missing."""
        path = self.scene_path(project["id"], scene_id)
        if not path.is_file():
            self._mix_if_ready(project, scene_id)
        return path if path.is_file() else None

    def segment_audio(self, project: dict, segment_id: str) -> Optional[Path]:
        item = self._find(project, segment_id)
        row = audio_repo.get_row(self.conn, project["id"], item.id)
        if row is None or not row["audio_path"]:
            return None
        path = self.segment_path(project["id"], item.id)
        return path if path.is_file() else None

    # ---- subtitles ---------------------------------------------------------------------

    def build_srt(self, project: dict) -> str:
        """Captions for the whole narration. Scenes are placed one after another, so a later
        phase that adds transitions or gaps must shift these times."""
        state = self.state(project)
        if not state["ready"]:
            raise VoiceNotReadyError("Generate voice for every scene before exporting subtitles.")
        chunks, offset = [], 0.0
        for scene in state["scenes"]:
            for segment in scene["segments"]:
                base = offset + segment["start_seconds"]
                chunks.extend(
                    TimedChunk(text=c["text"], start=base + c["start"], end=base + c["end"])
                    for c in segment["chunks"]
                )
            offset += scene["duration_seconds"]
        return format_srt(build_cues(chunks))
