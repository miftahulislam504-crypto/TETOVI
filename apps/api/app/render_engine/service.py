"""Ties the project, the voice engine, the visual engine and the renderer together.

`overview` answers "can I render, and what will it look like". `create_job` and `run_job`
render. `run_job` is meant for a worker thread with its own database connection.
"""
import json
import shutil
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

from app.render_engine.asset_manifest import check_folder, sha256_of
from app.render_engine.errors import RenderCancelled, RenderError
from app.render_engine.fonts import FontInfo, find_font
from app.render_engine.github_api import GitHubConfig
from app.render_engine.package import UPLOAD_SUFFIX, write_package
from app.render_engine.pipeline import check_ffmpeg, render_package
from app.render_engine.quality import DEFAULT_QUALITY, QUALITIES, output_size
from app.repositories import projects as projects_repo
from app.repositories import renders as repo
from app.story_engine.vocab import load_vocabulary
from app.timeline_engine.ambience import AMBIENCE_LABELS
from app.timeline_engine.effects import library_from_tracks
from app.timeline_engine.settings import DEFAULT_SETTINGS, SettingsError, clean_settings
from app.timeline_engine.timeline import TimelineError, build_timeline, timeline_hash
from app.visual_engine.polish import plan_polish
from app.visual_engine.service import VisualService
from app.voice_engine.lipsync import LipSyncError, lipsync_for_scene
from app.voice_engine.service import VoiceService

KEEP_RENDERS = 5  # finished renders kept per project; older ones are deleted from disk
EXPORT_FILES = {  # name: (kind, media type)
    "video.mp4": ("video", "video/mp4"), "narration.wav": ("narration", "audio/wav"),
    "captions.srt": ("captions", "application/x-subrip"), "storyboard.jpg": ("storyboard", "image/jpeg"),
    "project.json": ("project", "application/json"), "render.log": ("log", "text/plain"),
}


class RenderServiceError(Exception):
    """Base class for render errors the API reports to the user."""


class RenderNotReadyError(RenderServiceError):
    """Something must be done before a render (HTTP 409)."""


class RenderBusyError(RenderServiceError):
    """A render of this project is already queued or running (HTTP 409)."""


class RenderJobNotFoundError(RenderServiceError):
    """HTTP 404."""


class RenderSettingsError(RenderServiceError):
    """HTTP 422."""


@dataclass(frozen=True)
class RenderConfig:
    render_dir: Path
    exports_dir: Path
    music_dir: Path
    fonts_dir: Path
    ffmpeg: str = "ffmpeg"
    workers: int = 0
    github: GitHubConfig = GitHubConfig()
    sfx_dir: Optional[Path] = None  # Phase 12.7: approved CC0 sound-effect files; None means there are none


EXECUTORS = ("local", "github")


@dataclass
class Prepared:
    settings: dict
    timeline: dict
    scenes: Dict[str, dict]
    uploads: Dict[str, tuple]
    voice_files: Dict[str, Path]
    music_files: Dict[str, Path]
    font: Optional[FontInfo]
    render_hash: str
    warnings: List[str] = field(default_factory=list)
    sfx_files: Dict[str, Path] = field(default_factory=dict)  # file name to path, the effects the timeline uses


class JobReporter:
    """Progress, log lines and cancellation for one job. Safe to call from several threads."""

    def __init__(self, conn, job_id: str, cancel_event: Optional[threading.Event] = None):
        self.conn, self.job_id = conn, job_id
        self.cancel_event = cancel_event or threading.Event()
        self._lock = threading.Lock()
        self._last_write = 0.0
        self._last_check = 0.0

    def progress(self, stage: str, fraction: float) -> None:
        now = time.monotonic()
        with self._lock:
            if fraction < 1.0 and now - self._last_write < 0.5:
                return
            self._last_write = now
            repo.update_progress(self.conn, self.job_id, stage, fraction)

    def log(self, line: str) -> None:
        with self._lock:
            repo.append_log(self.conn, self.job_id, line)

    def cancelled(self) -> bool:
        if self.cancel_event.is_set():
            return True
        now = time.monotonic()
        with self._lock:
            if now - self._last_check < 1.0:
                return False
            self._last_check = now
            if repo.cancel_requested(self.conn, self.job_id):
                self.cancel_event.set()
        return self.cancel_event.is_set()


_FFMPEG_CACHE: Dict[str, tuple] = {}
FFMPEG_CHECK_SECONDS = 60.0


def _ffmpeg_problem(ffmpeg: str) -> Optional[str]:
    """What is wrong with this FFmpeg, or None. Remembered for a minute: the check starts two processes."""
    cached = _FFMPEG_CACHE.get(ffmpeg)
    if cached and time.monotonic() - cached[0] < FFMPEG_CHECK_SECONDS:
        return cached[1]
    try:
        check_ffmpeg(ffmpeg)
        problem = None
    except RenderError as exc:
        problem = str(exc)
    _FFMPEG_CACHE[ffmpeg] = (time.monotonic(), problem)
    return problem


class RenderService:
    def __init__(self, conn, voice: VoiceService, visual: VisualService, config: RenderConfig):
        self.conn, self.voice, self.visual, self.config = conn, voice, visual, config

    # ---- settings ----------------------------------------------------------------------

    def music_files(self) -> List[str]:
        """Tracks that may be used: each has a CC0 / public-domain record in manifest.json and was approved
        (Phase 12.6). The others are listed by `music_blocked` with the reason."""
        usable, _ = check_folder(self.config.music_dir)
        return [track.file for track in usable]

    def music_blocked(self) -> Dict[str, str]:
        _, blocked = check_folder(self.config.music_dir)
        return blocked

    def sfx_library(self) -> "tuple[Dict[str, str], Dict[str, str]]":
        """({sfx id: approved file name}, {file name: why it cannot be used}) for assets/sfx (Phase 12.7)."""
        if self.config.sfx_dir is None:
            return {}, {}
        usable, blocked = check_folder(self.config.sfx_dir)
        return library_from_tracks(usable), blocked

    def settings(self, project_id: str) -> dict:
        try:
            return clean_settings(repo.get_settings(self.conn, project_id))
        except SettingsError:
            return dict(DEFAULT_SETTINGS)  # a stored value that is no longer valid falls back to the defaults

    def save_settings(self, project_id: str, raw: dict) -> dict:
        try:
            settings = clean_settings({**self.settings(project_id), **raw})
        except SettingsError as exc:
            raise RenderSettingsError(str(exc)) from exc
        if settings["music"] == "file" and settings["music_file"] not in self.music_files():
            raise RenderSettingsError(f"The music file '{settings['music_file']}' is not in {self.config.music_dir.name}.")
        repo.save_settings(self.conn, project_id, settings)
        return settings

    # ---- readiness and the timeline ----------------------------------------------------

    def _ffmpeg_message(self) -> Optional[str]:
        return _ffmpeg_problem(self.config.ffmpeg)

    def readiness(self, project: dict, executor: str = "local") -> List[dict]:
        """What is still missing before a render. FFmpeg here is only needed when this machine does the rendering."""
        storyboard = project.get("storyboard")
        checks = [{"key": "storyboard", "ok": storyboard is not None,
                   "message": "Storyboard created." if storyboard else "Generate a storyboard first."}]
        approved = project.get("status") == "approved"
        checks.append({"key": "approved", "ok": approved,
                       "message": "Storyboard approved." if approved else "Approve the storyboard."})
        voice_ready = False
        if storyboard is not None:
            voice_ready = bool(self.voice.state(project)["ready"])
        checks.append({"key": "voice", "ok": voice_ready,
                       "message": "Voice-over ready for every scene." if voice_ready else "Generate voice for every scene."})
        if executor == "local":
            problem = self._ffmpeg_message()
            checks.append({"key": "ffmpeg", "ok": problem is None, "message": problem or "FFmpeg is ready."})
        return checks

    def prepare(self, project: dict) -> Prepared:
        """The timeline and every input of a render. Raises TimelineError if something is missing."""
        storyboard = project.get("storyboard")
        if storyboard is None:
            raise TimelineError("Generate a storyboard first.")
        voice_state = self.voice.state(project)
        settings = self.settings(project["id"])
        music_files = {}
        music_name = None
        if settings["music"] == "file":
            if settings["music_file"] in self.music_files():
                music_name = settings["music_file"]
                music_files[music_name] = self.config.music_dir / music_name
            else:
                reason = self.music_blocked().get(settings["music_file"])
                raise TimelineError(f"The music file '{settings['music_file']}' cannot be used: "
                                    f"{reason or 'it was not found in ' + self.config.music_dir.name}.")
        scenes: Dict[str, dict] = {}
        versions: Dict[str, str] = {}
        warnings: List[str] = []
        flagged = [seg["id"] for voiced in voice_state["scenes"] for seg in voiced["segments"]
                   if (seg.get("qa") or {}).get("status") == "fail"]
        if flagged:
            shown = ", ".join(flagged[:6]) + (" ..." if len(flagged) > 6 else "")
            warnings.append(f"{len(flagged)} line(s) failed the audio check ({shown}); they are used as they are. "
                            "Listen to them in Voice and make them again if they sound wrong.")
        for scene in storyboard["scenes"]:
            built = self.visual.composition(project, scene["id"])
            scenes[scene["id"]] = {"composition": built["composition"], "motion": built["motion"]}
            versions[scene["id"]] = built["version"]
            warnings += [f"{scene['id']}: {w}" for w in built["composition"].get("warnings", [])]
        effects = None
        if settings.get("sound_effects"):
            library, _ = self.sfx_library()
            effects = {"scene_sfx": {s["id"]: list((s.get("direction") or {}).get("sfx", []))
                                     for s in storyboard["scenes"]},
                       "library": library, "known": load_vocabulary().ids("sfx")}
        timeline = build_timeline(project, voice_state, scenes, settings, music_name, effects)
        sfx_files: Dict[str, Path] = {}
        for clip in timeline["tracks"].get("effects", []):
            sfx_files[clip["file"]] = self.config.sfx_dir / clip["file"]
        for gap in timeline.get("effects_missing", []):
            warnings.append(f"{gap['scene_id']}: the sound effect '{gap['sfx']}' was not added ({gap['reason']}).")
        by_id = {s["id"]: s for s in timeline["scenes"]}
        for scene_id, data in scenes.items():  # the motion plan runs for exactly as long as the scene is on screen
            ts = by_id[scene_id]
            data["motion"] = {**data["motion"], "duration_seconds": round(ts["visual_end"] - ts["visual_start"], 3),
                              "transition_in": ts["transition_in"], "transition_out": ts["transition_out"]}

        if settings.get("polish"):
            # Phase 13: who walks in and out, the symbol bubbles of the questions and exclamations, the opening punch-in.
            # Everything comes from the storyboard and the voice track; nothing is made up.
            order = [s["id"] for s in storyboard["scenes"]]
            drawn = {sid: [c["id"] for c in data["composition"]["characters"]] for sid, data in scenes.items()}
            voice_lines = timeline["tracks"]["voice"]
            for position, scene in enumerate(storyboard["scenes"]):
                sid = scene["id"]
                on_screen = drawn[sid]
                lead = next((c for c in scene.get("characters_present", []) if c in on_screen), on_screen[0] if on_screen else None)
                scenes[sid]["polish"] = plan_polish(
                    on_screen, drawn[order[position - 1]] if position > 0 else None,
                    drawn[order[position + 1]] if position + 1 < len(order) else None, first=position == 0,
                    lines=[v for v in voice_lines if v["scene_id"] == sid], on_screen=on_screen, main_character=lead)

        if settings["character_motion"] == "full":
            # Movement, blinking and a mouth that follows each line of dialogue (Phase 7).
            voice_track = timeline["tracks"]["voice"]
            for scene_id, data in scenes.items():
                lines = [v for v in voice_track if v["scene_id"] == scene_id]
                try:
                    lipsync = lipsync_for_scene(lines, lambda segment_id: self._segment_wav(project, segment_id))
                except LipSyncError as exc:
                    raise TimelineError(f"The voice of {scene_id} cannot be used for lip-sync: {exc}") from exc
                on_screen = {c["id"] for c in data["composition"]["characters"]}
                # A speaker who is not in the picture (a voice from off screen) has no mouth to move.
                data["rig"] = {"enabled": True, "lipsync": [e for e in lipsync if e["speaker_id"] in on_screen]}

        voice_files, audio_versions = {}, {}
        for scene in timeline["scenes"]:
            if scene["audio"]:
                path = self.voice.ensure_scene_audio(project, scene["id"])
                if path is None:
                    raise TimelineError(f"The narration of {scene['id']} is missing on disk. Generate voice again.")
                voice_files[scene["id"]] = path
        for voiced in voice_state["scenes"]:
            audio_versions[voiced["scene_id"]] = [seg["audio_version"] for seg in voiced["segments"]]

        uploads = {}
        for data in scenes.values():
            composition = data["composition"]
            for asset_id in filter(None, {composition["background"].get("asset_id")} | {c.get("asset_id") for c in composition["characters"]}):
                if asset_id not in uploads:
                    path, mime = self.visual.asset_file(project["id"], asset_id)
                    if mime not in UPLOAD_SUFFIX:
                        raise TimelineError(f"The image '{asset_id}' has an unsupported type.")
                    uploads[asset_id] = (mime, path)

        font = None
        captions_text = "".join(c["text"] for c in timeline["tracks"]["subtitles"])
        cards_text = "".join(c["text"] for c in timeline["tracks"].get("cards", []))
        burned = settings["subtitles"] in ("burned", "both") and bool(captions_text)
        if burned or cards_text:
            font = find_font((captions_text if burned else "") + cards_text, [self.config.fonts_dir])
            if font is None and burned and cards_text:  # the subtitles matter more than the cards
                font = find_font(captions_text, [self.config.fonts_dir])
                if font is not None:
                    warnings.append("The font that draws the subtitles cannot draw the title or closing card, "
                                    "so the card is left out of the video.")
                    timeline["tracks"].pop("cards", None)
            elif font is None and cards_text:
                warnings.append("No installed font can draw the title or closing card, so it is left out of the video. "
                                "Put a font that supports the language in assets/fonts.")
                timeline["tracks"].pop("cards", None)
            if font is None and burned:
                warnings.append("No installed font can draw these subtitles, so they are a separate track in the video "
                                "instead of being drawn into the picture. Put a font that supports the language in assets/fonts.")
                settings = {**settings, "subtitles": "soft"}
                timeline["settings"]["subtitles"] = "soft"
        extra = {"visual": versions, "audio": audio_versions,
                 "rig": {sid: data.get("rig") for sid, data in scenes.items()},
                 "polish": {sid: data.get("polish") for sid, data in scenes.items() if data.get("polish")},
                 "font": font.family if font else None, "uploads": sorted(uploads)}
        if sfx_files:  # a replaced file with the same name must show up as a change; no effects, no trace
            extra["sfx"] = {name: sha256_of(path) for name, path in sorted(sfx_files.items())}
        render_hash = timeline_hash(timeline, extra)
        return Prepared(settings, timeline, scenes, uploads, voice_files, music_files, font, render_hash, warnings,
                        sfx_files)

    def _segment_wav(self, project: dict, segment_id: str) -> Optional[Path]:
        path = self.voice.segment_path(project["id"], segment_id)
        return path if path.is_file() else None

    def overview(self, project: dict) -> dict:
        checks = self.readiness(project)
        ready = all(c["ok"] for c in checks)
        timeline, warnings, render_hash = None, [], None
        if all(c["ok"] for c in checks if c["key"] != "ffmpeg") and project.get("storyboard"):
            try:
                prepared = self.prepare(project)
                timeline, warnings, render_hash = prepared.timeline, prepared.warnings, prepared.render_hash
            except TimelineError as exc:
                ready = False
                checks.append({"key": "timeline", "ok": False, "message": str(exc)})
        latest = repo.latest_success(self.conn, project["id"])
        active = repo.active_job(self.conn, project["id"])
        aspect = project["aspect_ratio"]
        gh = self.config.github
        # Rendering on GitHub needs everything except local FFmpeg, plus the GitHub settings.
        others_ok = all(c["ok"] for c in checks if c["key"] != "ffmpeg") and timeline is not None
        github = {"configured": gh.configured, "repo": gh.repo or None, "workflow": gh.workflow, "ref": gh.ref,
                  "missing": gh.missing(), "callbacks": gh.callbacks_enabled, "ready": others_ok and gh.configured}
        return {
            "ready": ready and timeline is not None, "checks": checks, "warnings": warnings, "github": github,
            "settings": self.settings(project["id"]), "music_files": self.music_files(),
            "music_blocked": self.music_blocked(), "ambience_labels": AMBIENCE_LABELS,
            "sfx_available": sorted(self.sfx_library()[0]), "sfx_blocked": self.sfx_library()[1],
            "qualities": [{"id": q.id, "label": q.label, "fps": q.fps,
                           "width": output_size(aspect, q)[0], "height": output_size(aspect, q)[1]} for q in QUALITIES.values()],
            "default_quality": DEFAULT_QUALITY,
            "timeline": timeline, "render_hash": render_hash,
            "active_job": self.job_out(active) if active else None,
            "latest_render": self.job_out(latest) if latest else None,
            "latest_is_current": bool(latest and render_hash and latest["render_hash"] == render_hash),
            "jobs": [self.job_out(j) for j in repo.list_jobs(self.conn, project["id"], 10)],
        }

    def is_current(self, project: dict, job: dict) -> bool:
        """Would rendering now give the same video as this finished job?"""
        try:
            if not all(c["ok"] for c in self.readiness(project) if c["key"] != "ffmpeg"):
                return False
            return self.prepare(project).render_hash == job["render_hash"]
        except (TimelineError, RenderServiceError):
            return False

    # ---- jobs --------------------------------------------------------------------------

    def create_job(self, project: dict, quality: str, executor: str = "local") -> dict:
        if quality not in QUALITIES:
            raise RenderSettingsError(f"quality must be one of: {', '.join(QUALITIES)}.")
        if executor not in EXECUTORS:
            raise RenderSettingsError(f"executor must be one of: {', '.join(EXECUTORS)}.")
        if executor == "github" and not self.config.github.configured:
            raise RenderNotReadyError("Rendering on GitHub is not set up. Set " + ", ".join(self.config.github.missing())
                                      + " (see docs/github-actions.md).")
        problems = [c["message"] for c in self.readiness(project, executor) if not c["ok"]]
        if problems:
            raise RenderNotReadyError(" ".join(problems))
        if repo.active_job(self.conn, project["id"]):
            raise RenderBusyError("A render of this project is already queued or running.")
        try:
            prepared = self.prepare(project)
        except TimelineError as exc:
            raise RenderNotReadyError(str(exc)) from exc
        return repo.create_job(self.conn, project["id"], quality, prepared.render_hash, prepared.settings, executor)

    def get_job(self, job_id: str) -> dict:
        job = repo.get_job(self.conn, job_id)
        if job is None:
            raise RenderJobNotFoundError(f"Render {job_id} does not exist.")
        return job

    def cancel(self, job_id: str) -> dict:
        job = self.get_job(job_id)
        repo.request_cancel(self.conn, job_id)
        # Only a job that is still queued is cancelled here; one that has started stops itself
        # at its next check, and it is not reported cancelled until its files are cleaned up.
        repo.cancel_queued(self.conn, job_id, "Stopped before it started.")
        return self.get_job(job_id)

    def job_out(self, job: dict) -> dict:
        files = []
        if job["status"] == "succeeded" and job.get("output_dir") and Path(job["output_dir"]).is_dir():
            for name, (kind, media) in EXPORT_FILES.items():
                path = Path(job["output_dir"]) / name
                if path.is_file():
                    files.append({"name": name, "kind": kind, "bytes": path.stat().st_size, "media_type": media})
        return {
            "id": job["id"], "project_id": job["project_id"], "status": job["status"], "stage": job["stage"],
            "progress": job["progress"], "quality": job["quality"], "error": job["error"],
            "created_at": job["created_at"], "started_at": job["started_at"], "finished_at": job["finished_at"],
            "executor": job["executor"], "cancel_requested": job["cancel_requested"],
            "render_hash": job["render_hash"], "files": files,
            "video": (job["result"] or {}).get("video"),
            "loudness": (job["result"] or {}).get("loudness"),
            "qa": (job["result"] or {}).get("qa"),
            "github_run_url": ((job["result"] or {}).get("github") or {}).get("run_url"),
        }

    def export_path(self, job_id: str, name: str) -> Path:
        job = self.get_job(job_id)
        if name not in EXPORT_FILES or job["status"] != "succeeded" or not job.get("output_dir"):
            raise RenderJobNotFoundError("That file does not exist.")
        path = Path(job["output_dir"]) / name
        if not path.is_file():
            raise RenderJobNotFoundError("That file no longer exists on disk.")
        return path

    def log_text(self, job_id: str) -> str:
        return self.get_job(job_id)["log"]

    # ---- running a job -----------------------------------------------------------------

    def run_job(self, job_id: str, cancel_event: Optional[threading.Event] = None) -> dict:
        """Render a queued job from start to finish. Never raises; the outcome is on the job."""
        job = self.get_job(job_id)
        if job["status"] != "queued":
            return job
        reporter = JobReporter(self.conn, job_id, cancel_event)
        if not repo.mark_running(self.conn, job_id):
            return self.get_job(job_id)  # stopped between the check above and now
        project = projects_repo.get_project(self.conn, job["project_id"])
        package_dir = self.config.render_dir / job["project_id"] / job_id / "package"
        out_dir = self.config.exports_dir / job["project_id"] / job_id
        try:
            if project is None:
                raise RenderError("The project no longer exists.")
            prepared = self.prepare(project)
            reporter.log("Building the render package")
            self.build_package(project, prepared, package_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            repo.set_output_dir(self.conn, job_id, str(out_dir))
            result = render_package(package_dir, out_dir, quality_id=job["quality"], ffmpeg=self.config.ffmpeg,
                                    workers=self.config.workers or None, progress=reporter.progress,
                                    log=reporter.log, should_cancel=reporter.cancelled)
            reporter.log("Writing the project file")
            self._write_project_export(project, prepared, result, out_dir)
            facts = {"video": {"width": result.width, "height": result.height, "fps": result.fps,
                               "duration_seconds": result.duration_seconds, "subtitles": result.subtitles,
                               "bytes": result.video.stat().st_size},
                     "warnings": prepared.warnings + result.warnings, "render_hash": prepared.render_hash,
                     "loudness": result.loudness, "qa": result.qa}
            reporter.log("Finished.")
            (out_dir / "render.log").write_text(repo.get_job(self.conn, job_id)["log"], encoding="utf-8")
            repo.finish(self.conn, job_id, "succeeded", result=facts)
            self._prune(project["id"])
        except RenderCancelled:
            reporter.log("Stopped.")
            # Clean up first: "cancelled" is what a batch or the UI waits for, and nothing may still be writing then.
            shutil.rmtree(out_dir, ignore_errors=True)
            shutil.rmtree(package_dir.parent, ignore_errors=True)
            repo.finish(self.conn, job_id, "cancelled", error="The render was stopped.")
            self._prune(job["project_id"])
        except (RenderError, TimelineError) as exc:
            reporter.log(f"Failed: {exc}")
            repo.finish(self.conn, job_id, "failed", error=str(exc))
            self._prune(job["project_id"])
        except Exception as exc:  # a bug: keep the details in the log, tell the user plainly
            reporter.log("Unexpected error:\n" + traceback.format_exc(limit=6))
            repo.finish(self.conn, job_id, "failed", error=f"Unexpected error: {exc}")
            self._prune(job["project_id"])
        return self.get_job(job_id)

    def build_package(self, project: dict, prepared: Prepared, package_dir: Path) -> Path:
        """Write the render package for a prepared project. Used for local and for GitHub renders."""
        return write_package(package_dir, project=project, timeline=prepared.timeline, scenes=prepared.scenes,
                             voice_files=prepared.voice_files, uploads=prepared.uploads,
                             font_path=prepared.font.path if prepared.font else None,
                             music_files=prepared.music_files, settings=prepared.settings,
                             sfx_files=prepared.sfx_files)

    def export_data(self, project: dict, prepared: Prepared, render: Optional[dict]) -> dict:
        """The content of an export's project.json. `render` is None until the video exists."""
        return {"title": project["title"], "language": project["language"], "aspect_ratio": project["aspect_ratio"],
                "story_text": project["story_text"], "storyboard": project["storyboard"],
                "timeline": prepared.timeline, "settings": prepared.settings, "render": render}

    def _write_project_export(self, project: dict, prepared: Prepared, result, out_dir: Path) -> None:
        data = self.export_data(project, prepared, {"width": result.width, "height": result.height, "fps": result.fps,
                                                    "duration_seconds": result.duration_seconds})
        (out_dir / "project.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def prune_old_renders(self, project_id: str) -> None:
        self._prune(project_id)

    def _prune(self, project_id: str) -> None:
        """Keep the newest few renders on disk. Packages are only needed while a render runs."""
        jobs = repo.list_jobs(self.conn, project_id, 200)
        kept = 0
        for job in jobs:
            package_root = self.config.render_dir / project_id / job["id"]
            if job["status"] in ("queued", "running"):
                continue
            shutil.rmtree(package_root, ignore_errors=True)
            if job["status"] == "succeeded" and job.get("output_dir"):
                kept += 1
                if kept > KEEP_RENDERS:
                    shutil.rmtree(job["output_dir"], ignore_errors=True)
                    repo.set_output_dir(self.conn, job["id"], None)


def remove_project_renders(render_dir: Path, exports_dir: Path, project_id: str) -> None:
    for root in (render_dir, exports_dir):
        shutil.rmtree(Path(root) / project_id, ignore_errors=True)
