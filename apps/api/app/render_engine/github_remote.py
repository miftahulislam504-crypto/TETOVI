"""Render a job on GitHub Actions instead of on this machine.

    build the package -> zip it -> upload it as a release asset -> start the workflow
      -> watch the run -> download the artifact -> put the files where local renders put them
      -> delete the release (and the artifact) from GitHub

This machine may be behind a router, so GitHub is never asked to call it: the run is watched by
asking GitHub every few seconds. The optional callback (`apply_callback`) only makes the progress
bar finer; success or failure is always decided from GitHub's own answer.

`run_remote_job` and `resume_remote_job` are meant for a worker thread with its own database
connection, like `RenderService.run_job`. They never raise; the outcome is on the job.
"""
import json
import shutil
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional

from app.render_engine.archive import ArchiveError, safe_extract, zip_folder
from app.render_engine.errors import PackageError, RenderCancelled, RenderError
from app.render_engine.github_api import GitHubClient, GitHubConfig, GitHubError
from app.render_engine.package import validate_package
from app.render_engine.service import JobReporter
from app.repositories import projects as projects_repo
from app.repositories import renders as repo
from app.timeline_engine.timeline import TimelineError

# The steps of .github/workflows/render-video.yml, in order: (step name, stage, progress at its start, at its end).
# A test checks that these names are the workflow's. The progress bar of a GitHub render is made of:
#   0 - 0.15 here (package, upload, start)   0.15 - 0.30 GitHub setting up   0.30 - 0.90 rendering
#   0.90 - 0.92 GitHub uploading the result  0.92 - 1.0 here (download, put in place)
STEPS = (
    ("Check out the code", "github-setup", 0.15, 0.18),
    ("Set up Python", "github-setup", 0.18, 0.21),
    ("Install FFmpeg", "github-setup", 0.21, 0.30),
    ("Render the video", "github-render", 0.30, 0.90),
    ("Upload the result", "github-upload", 0.90, 0.92),
)
RENDER_STEP = "Render the video"
RENDER_START, RENDER_END = 0.30, 0.90
QUEUED_PROGRESS = 0.15
RENDER_STAGES = ("check", "frames", "transitions", "audio", "encode", "finish")
# Stages in which a callback may still move the bar; after them a late message only adds a log line.
CALLBACK_STAGES = ("github-queued", "github-setup", "github-render", "github-fetch") + RENDER_STAGES

POLL_SLICE_SECONDS = 1.0       # how often cancel is looked at while waiting
FIND_RUN_ATTEMPTS = 12
FIND_RUN_WAIT_SECONDS = 5.0
POLL_FAILURES_ALLOWED = 5      # consecutive failed checks of the run before giving up
CANCEL_GRACE_SECONDS = 90.0
ARTIFACT_LIMIT_BYTES = 2 * 1024 ** 3
RESULT_FILES = ("video.mp4", "narration.wav", "captions.srt", "storyboard.jpg", "render.log")
REQUIRED_FILES = ("video.mp4", "narration.wav", "captions.srt")


def release_tag(job_id: str) -> str:
    return f"stvas-render-{job_id}"


def artifact_name(job_id: str) -> str:
    return f"render-{job_id}"


class RemoteReporter(JobReporter):
    """Progress that never moves backwards, because callbacks and polling both write it."""

    def progress(self, stage: str, fraction: float) -> None:
        with self._lock:
            repo.raise_progress(self.conn, self.job_id, stage, fraction)


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def step_state(steps: List[dict]) -> Optional[tuple]:
    """(stage, progress, key) for the latest known step that has started, or None before any has."""
    known = {name: (stage, start, end) for name, stage, start, end in STEPS}
    latest = None
    for step in steps:
        info = known.get(step.get("name"))
        status = step.get("status")
        if info is None or status not in ("in_progress", "completed"):
            continue
        stage, start, end = info
        latest = (stage, start if status == "in_progress" else end, (step["name"], status))
    return latest


# ---- callbacks ---------------------------------------------------------------------------


def apply_callback(conn, job_id: str, stage: Optional[str], progress: Optional[float], message: Optional[str]) -> str:
    """Apply an authenticated callback. Returns "unknown" (no such job), "ignored" or "accepted".

    It adds a log line and moves the bar forward; it can never finish a job.
    """
    job = repo.get_job(conn, job_id)
    if job is None:
        return "unknown"
    if job["executor"] != "github" or job["status"] != "running":
        return "ignored"
    if message:
        repo.append_log(conn, job_id, message)
    if stage and progress is not None and job["stage"] in CALLBACK_STAGES:
        if stage == "download":
            repo.raise_progress(conn, job_id, "github-fetch", RENDER_START)
        elif stage in RENDER_STAGES:
            fraction = min(max(progress, 0.0), 1.0)
            repo.raise_progress(conn, job_id, stage, min(RENDER_END, RENDER_START + (RENDER_END - RENDER_START) * fraction))
    return "accepted"


# ---- one job -----------------------------------------------------------------------------


def run_remote_job(service, job_id: str, cancel_event: Optional[threading.Event] = None, *,
                   client: Optional[GitHubClient] = None, sleep: Callable[[float], None] = time.sleep,
                   clock: Callable[[], float] = time.monotonic, wall: Callable[[], float] = time.time) -> dict:
    """Render a queued job on GitHub from start to finish. Never raises."""
    conn, config = service.conn, service.config
    job = service.get_job(job_id)
    if job["status"] != "queued":
        return job
    gh = config.github
    reporter = RemoteReporter(conn, job_id, cancel_event)
    repo.mark_running(conn, job_id)
    project = projects_repo.get_project(conn, job["project_id"])
    work = config.render_dir / job["project_id"] / job_id
    out_dir = config.exports_dir / job["project_id"] / job_id
    tag = release_tag(job_id)
    remote: Dict[str, object] = {"repo": gh.repo}  # release_tag is added once something may exist on GitHub
    run_id: Optional[int] = None
    try:
        if project is None:
            raise RenderError("The project no longer exists.")
        client = client or GitHubClient(gh)
        prepared = service.prepare(project)
        remote["warnings"] = list(prepared.warnings)

        reporter.progress("package", 0.01)
        reporter.log("Building the render package")
        package_dir = service.build_package(project, prepared, work / "package")
        problems = validate_package(package_dir)
        if problems:
            raise PackageError("The package is not valid: " + "; ".join(problems))
        asset_name = f"package-{job_id}.zip"
        digest = zip_folder(package_dir, work / asset_name)
        size = (work / asset_name).stat().st_size
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "project.json").write_text(
            json.dumps(service.export_data(project, prepared, None), ensure_ascii=False, indent=2), encoding="utf-8")
        repo.set_output_dir(conn, job_id, str(out_dir))
        reporter.progress("package", 0.05)
        _stop_if_cancelled(reporter)

        reporter.log(f"Uploading the package to GitHub ({size / 1e6:.1f} MB)")
        reporter.progress("upload", 0.06)
        remote["release_tag"] = tag
        release = client.create_release(tag, f"Render package {job_id}",
                                        "A render package for story-to-video. Deleted automatically when the render ends.")
        remote["release_id"] = release["id"]
        client.upload_asset(release, work / asset_name, asset_name)
        shutil.rmtree(work, ignore_errors=True)  # the package is on GitHub now; the result is downloaded later
        reporter.progress("upload", 0.14)
        _stop_if_cancelled(reporter)

        reporter.log(f"Starting the workflow {gh.workflow} on {gh.ref}")
        since = _iso(wall() - 60)
        inputs = {"job_id": job_id, "quality": job["quality"], "release_tag": tag,
                  "asset_name": asset_name, "package_sha256": digest,
                  "callback_url": gh.callback_url if gh.callbacks_enabled else ""}
        run = client.dispatch(inputs) or _find_run(client, job_id, since, reporter, sleep)
        run_id = int(run["id"])
        remote.update({"run_id": run_id, "run_url": run.get("html_url") or f"https://github.com/{gh.repo}/actions/runs/{run_id}"})
        repo.set_remote(conn, job_id, str(run_id), remote)
        reporter.progress("github-queued", QUEUED_PROGRESS)
        reporter.log(f"GitHub run {run_id}: {remote['run_url']}")
    except Exception as exc:
        _fail_or_stop(service, job, reporter, exc, out_dir, run_id, client, gh, remote)
        return service.get_job(job_id)
    return _watch_and_collect(service, job_id, reporter, client, remote, out_dir, sleep, clock, wall)


def resume_remote_job(service, job_id: str, cancel_event: Optional[threading.Event] = None, *,
                      client: Optional[GitHubClient] = None, sleep: Callable[[float], None] = time.sleep,
                      clock: Callable[[], float] = time.monotonic, wall: Callable[[], float] = time.time) -> dict:
    """Pick up a job that was running on GitHub when the API stopped. Never raises."""
    conn, config = service.conn, service.config
    job = service.get_job(job_id)
    remote = dict((job.get("result") or {}).get("github") or {})
    reporter = RemoteReporter(conn, job_id, cancel_event)
    out_dir = config.exports_dir / job["project_id"] / job_id
    try:
        if job["status"] != "running" or not job.get("external_id") or not remote:
            return job
        if not config.github.configured:
            raise RenderError("GitHub rendering is no longer set up, so this render could not be followed. "
                              "Set " + ", ".join(config.github.missing()) + " to see it again.")
        client = client or GitHubClient(config.github)
        reporter.log("The API was restarted; following the GitHub run again")
    except Exception as exc:
        _fail_or_stop(service, job, reporter, exc, out_dir, None, client, config.github, remote)
        return service.get_job(job_id)
    return _watch_and_collect(service, job_id, reporter, client, remote, out_dir, sleep, clock, wall)


def _stop_if_cancelled(reporter: JobReporter) -> None:
    if reporter.cancelled():
        raise RenderCancelled("The render was stopped.")


def _find_run(client: GitHubClient, job_id: str, since: str, reporter: JobReporter, sleep) -> dict:
    """GitHub may take a moment to show a new run; look a few times."""
    for attempt in range(FIND_RUN_ATTEMPTS):
        run = client.find_run(job_id, since)
        if run:
            return run
        _stop_if_cancelled(reporter)
        if attempt < FIND_RUN_ATTEMPTS - 1:
            sleep(FIND_RUN_WAIT_SECONDS)
    raise RenderError("The workflow was started, but its run did not appear on GitHub. Open the repository's Actions "
                      "tab to see whether it is there, then try again.")


def _watch_and_collect(service, job_id, reporter, client, remote, out_dir, sleep, clock, wall) -> dict:
    conn, gh = service.conn, service.config.github
    job = service.get_job(job_id)
    run_id = int(remote["run_id"] if "run_id" in remote else job["external_id"])
    try:
        run = _watch(conn, job_id, reporter, client, run_id, gh, sleep, clock)
        _collect(service, job, reporter, client, run, remote, out_dir)
    except Exception as exc:
        _fail_or_stop(service, job, reporter, exc, out_dir, run_id, client, gh, remote)
    else:
        _clean_github(reporter, client, remote)
        service.prune_old_renders(job["project_id"])
    return service.get_job(job_id)


def _watch(conn, job_id, reporter, client, run_id, gh: GitHubConfig, sleep, clock) -> dict:
    """Wait until the run is completed. Raises RenderCancelled, or RenderError on timeout."""
    deadline = clock() + gh.timeout_minutes * 60
    failures = 0
    last_key = None
    cancelling_since: Optional[float] = None
    while True:
        if cancelling_since is None and reporter.cancelled():
            reporter.log("Stopping the GitHub run")
            try:
                client.cancel_run(run_id)
            except GitHubError as exc:
                reporter.log(f"GitHub did not take the stop request: {exc}")
            cancelling_since = clock()
        try:
            run = client.get_run(run_id)
            failures = 0
        except GitHubError as exc:
            if not exc.retryable or failures + 1 >= POLL_FAILURES_ALLOWED:
                raise
            failures += 1
            reporter.log(f"Could not check the run ({exc}); trying again")
            run = None
        if run is not None:
            if run.get("status") == "completed":
                if cancelling_since is not None:
                    raise RenderCancelled("The render was stopped.")
                return run
            if cancelling_since is None:
                last_key = _show_progress(conn, job_id, reporter, client, run, last_key)
        if cancelling_since is not None and clock() - cancelling_since > CANCEL_GRACE_SECONDS:
            raise RenderCancelled("The render was stopped.")
        if cancelling_since is None and clock() > deadline:
            try:
                client.cancel_run(run_id)
            except GitHubError:
                pass
            raise RenderError(f"GitHub did not finish within {gh.timeout_minutes} minutes, so the run was stopped.")
        waited = 0.0
        while waited < gh.poll_seconds:  # sleep in slices so a stop request is noticed quickly
            sleep(min(POLL_SLICE_SECONDS, gh.poll_seconds - waited))
            waited += POLL_SLICE_SECONDS
            if cancelling_since is None and reporter.cancelled():
                break


def _show_progress(conn, job_id, reporter, client, run: dict, last_key):
    """Turn GitHub's view of the run into a stage and a bar. Writes only when something changed."""
    if run.get("status") != "in_progress":
        key = ("queued", run.get("status"))
        if key != last_key:
            reporter.progress("github-queued", QUEUED_PROGRESS)
            reporter.log("GitHub: waiting for a runner")
        return key
    state = step_state(client.list_steps(int(run["id"])))
    if state is None:
        return ("started", None)
    stage, progress, key = state
    if key != last_key:
        current = (repo.get_job(conn, job_id) or {}).get("stage")
        if key[0] == RENDER_STEP and key[1] == "in_progress" and current in RENDER_STAGES:
            reporter.progress(current, progress)  # callbacks are already reporting finer stages; keep theirs
        else:
            reporter.progress(stage, progress)
        reporter.log(f"GitHub: {key[0]} ({'running' if key[1] == 'in_progress' else 'done'})")
    return key


def _collect(service, job: dict, reporter, client, run: dict, remote: dict, out_dir: Path) -> None:
    """Download the result of a completed run and finish the job. Raises if the run did not succeed."""
    conn, config = service.conn, service.config
    job_id = job["id"]
    conclusion = run.get("conclusion")
    run_url = remote.get("run_url") or run.get("html_url") or ""
    if conclusion == "cancelled":
        raise RenderCancelled("The render was stopped.")
    reporter.progress("collect", 0.92)
    reporter.log(f"GitHub run finished: {conclusion}")

    work = config.render_dir / job["project_id"] / job_id / "result"
    shutil.rmtree(work, ignore_errors=True)
    result, runner_log, artifact = None, "", None
    for item in client.list_artifacts(int(run["id"])):
        if item.get("name") == artifact_name(job_id) and not item.get("expired"):
            artifact = item
    if artifact is not None:
        archive = work.parent / "result.zip"
        client.download_artifact(artifact["id"], archive, limit=ARTIFACT_LIMIT_BYTES)
        safe_extract(archive, work)
        archive.unlink(missing_ok=True)
        reporter.progress("collect", 0.96)
        if (work / "result.json").is_file():
            try:
                result = json.loads((work / "result.json").read_text(encoding="utf-8"))
            except ValueError:
                result = None
        if (work / "render.log").is_file():
            runner_log = (work / "render.log").read_text(encoding="utf-8", errors="replace")
    _merge_runner_log(conn, job_id, runner_log)

    if conclusion != "success" or not result or not result.get("ok"):
        reason = (result or {}).get("error")
        raise RenderError(reason or f"The GitHub run ended with '{conclusion}' and left no result."
                          + (f" See {run_url}" if run_url else ""))
    missing = [name for name in REQUIRED_FILES if not (work / name).is_file()]
    if missing:
        raise RenderError("The result from GitHub is missing " + ", ".join(missing) + ".")

    for name in RESULT_FILES:
        if (work / name).is_file() and name != "render.log":
            shutil.move(str(work / name), str(out_dir / name))
    reporter.log("Writing the project file")
    out_dir.mkdir(parents=True, exist_ok=True)
    data = _project_data(conn, job, out_dir)
    video = result["video"]
    data["render"] = {k: video[k] for k in ("width", "height", "fps", "duration_seconds")}
    (out_dir / "project.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    facts = {"video": video, "warnings": list(remote.get("warnings") or []) + list(result.get("warnings") or []),
             "render_hash": job["render_hash"], "github": {**remote, "render_seconds": result.get("render_seconds")},
             "loudness": result.get("loudness"), "qa": result.get("qa")}
    reporter.log("Finished.")
    (out_dir / "render.log").write_text(repo.get_job(conn, job_id)["log"], encoding="utf-8")
    shutil.rmtree(work.parent, ignore_errors=True)
    repo.finish(conn, job_id, "succeeded", result=facts)
    _delete_artifact(reporter, client, artifact)


def _project_data(conn, job: dict, out_dir: Path) -> dict:
    """The project.json written before the render; if it is gone (a restart cleaned up), the project as it is now."""
    try:
        return json.loads((out_dir / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        project = projects_repo.get_project(conn, job["project_id"]) or {}
        return {"title": project.get("title"), "language": project.get("language"),
                "aspect_ratio": project.get("aspect_ratio"), "story_text": project.get("story_text"),
                "storyboard": project.get("storyboard"), "settings": job["settings"], "render": None}


def _merge_runner_log(conn, job_id: str, runner_log: str) -> None:
    """Add the runner's own log lines that the callbacks did not already bring."""
    have = set((repo.get_job(conn, job_id) or {}).get("log", "").splitlines())
    for line in runner_log.splitlines():
        if line.strip() and line not in have:
            repo.append_log(conn, job_id, line)


# ---- endings -----------------------------------------------------------------------------


def _fail_or_stop(service, job: dict, reporter, exc: Exception, out_dir: Path, run_id, client, gh, remote) -> None:
    """Record how a job ended without success, stop the GitHub run if it is still going, and clean up."""
    conn = service.conn
    job_id = job["id"]
    if isinstance(exc, RenderCancelled):
        reporter.log("Stopped.")
        repo.finish(conn, job_id, "cancelled", error="The render was stopped.")
    elif isinstance(exc, (RenderError, TimelineError, ArchiveError)):
        reporter.log(f"Failed: {exc}")
        repo.finish(conn, job_id, "failed", error=str(exc))
    else:
        reporter.log("Unexpected error:\n" + traceback.format_exc(limit=6))
        repo.finish(conn, job_id, "failed", error=f"Unexpected error: {exc}")
    shutil.rmtree(out_dir, ignore_errors=True)  # without a video the export holds nothing worth keeping
    repo.set_output_dir(conn, job_id, None)
    if client is not None and run_id is not None and not isinstance(exc, RenderCancelled):
        _stop_run_quietly(client, run_id)
    if client is not None:
        _clean_github(reporter, client, remote)
    service.prune_old_renders(job["project_id"])


def _stop_run_quietly(client: GitHubClient, run_id: int) -> None:
    """Cancel the run if it is still going; harmless when it has already ended."""
    try:
        if client.get_run(run_id).get("status") != "completed":
            client.cancel_run(run_id)
    except GitHubError:
        pass


def _clean_github(reporter, client: GitHubClient, remote: dict) -> None:
    """Delete the package release and its tag. A failure is logged with what to delete by hand."""
    tag, release_id = remote.get("release_tag"), remote.get("release_id")
    if not tag:
        return
    try:
        if release_id:
            client.delete_release(release_id)
    except GitHubError as exc:
        if exc.status != 404:
            reporter.log(f"Warning: the release {tag} could not be deleted from GitHub ({exc}). Delete it by hand "
                         "on the repository's Releases page.")
    try:
        client.delete_tag(tag)
    except GitHubError as exc:
        if exc.status not in (404, 422):
            reporter.log(f"Warning: the tag {tag} could not be deleted from GitHub ({exc}).")


def _delete_artifact(reporter, client: GitHubClient, artifact: Optional[dict]) -> None:
    if artifact is None:
        return
    try:
        client.delete_artifact(artifact["id"])
    except GitHubError as exc:
        reporter.log(f"Warning: the result could not be deleted from GitHub ({exc}); it expires on its own.")
