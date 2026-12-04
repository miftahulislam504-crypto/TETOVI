"""Render several projects, one after another (Phase 8).

A batch is a list of projects, one quality and one place to render (this computer or GitHub).
Items are rendered one at a time: a local render already uses every core, and one at a time
keeps a burst from using up GitHub's free minutes. An item gets its render job only when its
turn comes, so it renders the project as it is then, and a render started by hand in the
meantime simply takes its place in the same queue. A project that fails does not stop the others.

A batch has no stored status: it is worked out from its items. That keeps it right after a
restart, when nothing is driving the batch any more (see `BatchService.sync`).
"""
import time
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

from app.render_engine.quality import QUALITIES
from app.render_engine.service import (
    EXECUTORS, RenderBusyError, RenderNotReadyError, RenderService, RenderServiceError, RenderSettingsError,
)
from app.repositories import batches as repo
from app.repositories import projects as projects_repo
from app.repositories import renders as renders_repo

MAX_ITEMS = 50
TERMINAL_ITEM = ("succeeded", "failed", "cancelled", "skipped")
TERMINAL_JOB = ("succeeded", "failed", "cancelled")
# What the driver does while it waits, in seconds. Tests make this small.
POLL_SECONDS = 1.0


class BatchError(Exception):
    """Base class for batch errors the API reports to the user."""


class BatchInputError(BatchError):
    """HTTP 422."""


class BatchNotFoundError(BatchError):
    """HTTP 404."""


class BatchNothingToDoError(BatchError):
    """None of the projects can be rendered yet (HTTP 409)."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def derive_status(batch: dict) -> str:
    """queued, running, succeeded, partial, failed or cancelled, from the items."""
    statuses = [item["status"] for item in batch["items"]]
    if "running" in statuses:
        return "running"
    if "queued" in statuses:
        return "queued" if all(s == "queued" for s in statuses) else "running"
    done = statuses.count("succeeded")
    if done == len(statuses):
        return "succeeded"
    if batch["cancel_requested"] and "cancelled" in statuses:
        return "cancelled"
    if done == 0:
        return "cancelled" if all(s == "cancelled" for s in statuses) else "failed"
    return "partial"


class BatchService:
    def __init__(self, conn, render: RenderService):
        self.conn, self.render = conn, render

    # ---- creating ----------------------------------------------------------------------

    def create(self, project_ids: List[str], quality: str, executor: str = "local", name: Optional[str] = None) -> dict:
        if not project_ids:
            raise BatchInputError("Choose at least one project.")
        if len(project_ids) > MAX_ITEMS:
            raise BatchInputError(f"A batch holds at most {MAX_ITEMS} projects.")
        if len(set(project_ids)) != len(project_ids):
            raise BatchInputError("A project is listed more than once.")
        if quality not in QUALITIES:
            raise RenderSettingsError(f"quality must be one of: {', '.join(QUALITIES)}.")
        if executor not in EXECUTORS:
            raise RenderSettingsError(f"executor must be one of: {', '.join(EXECUTORS)}.")
        if executor == "github" and not self.render.config.github.configured:
            raise RenderNotReadyError("Rendering on GitHub is not set up. Set "
                                      + ", ".join(self.render.config.github.missing()) + " (see docs/github-actions.md).")
        items = []
        for project_id in project_ids:
            project = projects_repo.get_project(self.conn, project_id)
            if project is None:
                raise BatchInputError(f"The project {project_id} does not exist.")
            problems = [c["message"] for c in self.render.readiness(project, executor) if not c["ok"]]
            items.append({"project_id": project_id, "project_title": project["title"],
                          "status": "skipped" if problems else "queued", "error": " ".join(problems) or None})
        if all(item["status"] == "skipped" for item in items):
            raise BatchNothingToDoError("None of these projects can be rendered yet. " + " ".join(
                f"{item['project_title']}: {item['error']}" for item in items))
        label = (name or "").strip() or f"Batch of {len(items)} project{'s' if len(items) != 1 else ''}"
        batch = repo.create_batch(self.conn, name=label, quality=quality, executor=executor, items=items)
        return self.out(batch)

    # ---- reading -----------------------------------------------------------------------

    def sync(self, batch: dict) -> dict:
        """Copy the end of a job onto its item. The driver does this while it runs; this covers a
        job that finished with nobody driving the batch (a GitHub render followed again after a restart)."""
        changed = False
        for item in batch["items"]:
            if item["status"] != "running" or not item["job_id"]:
                continue
            job = renders_repo.get_job(self.conn, item["job_id"])
            if job is None:
                fields = {"status": "failed", "error": "The render no longer exists."}
            elif job["status"] in TERMINAL_JOB:
                fields = {"status": job["status"], "error": job["error"]}
            else:
                continue
            repo.set_item(self.conn, batch["id"], item["position"], finished_at=job["finished_at"] if job else None, **fields)
            changed = True
        return repo.get_batch(self.conn, batch["id"]) if changed else batch

    def get_raw(self, batch_id: str) -> dict:
        batch = repo.get_batch(self.conn, batch_id)
        if batch is None:
            raise BatchNotFoundError(f"Batch {batch_id} does not exist.")
        return self.sync(batch)

    def get(self, batch_id: str) -> dict:
        return self.out(self.get_raw(batch_id), with_jobs=True)

    def list(self, limit: int = 20) -> List[dict]:
        return [self.out(self.sync(batch)) for batch in repo.list_batches(self.conn, limit)]

    def out(self, batch: dict, with_jobs: bool = False) -> dict:
        counts = {name: 0 for name in ("queued", "running", "succeeded", "failed", "cancelled", "skipped")}
        fractions, items = [], []
        for item in batch["items"]:
            counts[item["status"]] += 1
            job = renders_repo.get_job(self.conn, item["job_id"]) if item["job_id"] else None
            if item["status"] in TERMINAL_ITEM:
                fractions.append(1.0)
            elif item["status"] == "running" and job is not None:
                fractions.append(float(job["progress"]))
            else:
                fractions.append(0.0)
            items.append({
                "position": item["position"], "project_id": item["project_id"], "project_title": item["project_title"],
                "status": item["status"], "error": item["error"], "started_at": item["started_at"],
                "finished_at": item["finished_at"], "job_id": item["job_id"],
                "job": self.render.job_out(job) if (with_jobs and job is not None) else None,
            })
        total = len(items)
        return {"id": batch["id"], "name": batch["name"], "quality": batch["quality"], "executor": batch["executor"],
                "status": derive_status(batch), "created_at": batch["created_at"],
                "cancel_requested": batch["cancel_requested"], "total": total, "counts": counts,
                "progress": round(sum(fractions) / total, 4) if total else 0.0, "items": items}

    # ---- stopping and retrying ---------------------------------------------------------

    def cancel(self, batch_id: str) -> dict:
        """Stop the batch: items not started are cancelled, and the running item's render is stopped."""
        batch = self.get_raw(batch_id)
        repo.request_cancel(self.conn, batch_id)
        repo.cancel_queued_items(self.conn, batch_id, "The batch was stopped before this item started.")
        for item in batch["items"]:
            if item["status"] == "running" and item["job_id"]:
                try:
                    self.render.cancel(item["job_id"])
                except RenderServiceError:
                    pass
        return self.get(batch_id)

    def retry(self, batch_id: str) -> dict:
        """A new batch of everything in this one that did not succeed, rendered as the projects are now."""
        batch = self.get_raw(batch_id)
        again = [item["project_id"] for item in batch["items"]
                 if item["status"] != "succeeded" and projects_repo.get_project(self.conn, item["project_id"]) is not None]
        if not again:
            raise BatchNothingToDoError("Everything in this batch has already succeeded.")
        return self.create(again, batch["quality"], batch["executor"], f"{batch['name']} (again)")

    # ---- the driver --------------------------------------------------------------------

    def run(self, batch_id: str, start_job: Callable[[str], None], cancel_job: Callable[[str], None],
            poll_seconds: float = POLL_SECONDS, sleep: Callable[[float], None] = time.sleep) -> None:
        """Render the queued items in order. Meant for a worker thread with its own connection.

        `start_job(job_id)` hands a new render job to a worker and returns at once; `cancel_job(job_id)`
        asks the worker to stop it. Never raises: what happens to each item is on the item.
        """
        batch = repo.get_batch(self.conn, batch_id)
        if batch is None:
            return
        for item in batch["items"]:
            if item["status"] != "queued":
                continue
            position = item["position"]
            if repo.cancel_requested(self.conn, batch_id):
                repo.set_item(self.conn, batch_id, position, status="cancelled",
                              error="The batch was stopped before this item started.", finished_at=_now())
                continue
            try:
                self._run_item(batch, item, start_job, cancel_job, poll_seconds, sleep)
            except Exception as exc:  # a bug must not leave the item "running" forever
                repo.set_item(self.conn, batch_id, position, status="failed", error=f"Unexpected error: {exc}",
                              finished_at=_now())

    def _run_item(self, batch, item, start_job, cancel_job, poll_seconds, sleep) -> None:
        batch_id, position = batch["id"], item["position"]
        project = projects_repo.get_project(self.conn, item["project_id"])
        if project is None:
            repo.set_item(self.conn, batch_id, position, status="failed", error="The project no longer exists.",
                          finished_at=_now())
            return
        if not repo.start_item(self.conn, batch_id, position, _now()):
            return  # Stop cancelled this item after it was read: it must not come back to life
        job = None
        while job is None:
            try:
                job = self.render.create_job(project, batch["quality"], batch["executor"])
            except RenderBusyError:  # the project is rendering for someone else: wait for it
                if repo.cancel_requested(self.conn, batch_id):
                    repo.set_item(self.conn, batch_id, position, status="cancelled",
                                  error="The batch was stopped while this item waited.", finished_at=_now())
                    return
                sleep(poll_seconds)
            except RenderServiceError as exc:
                repo.set_item(self.conn, batch_id, position, status="failed", error=str(exc), finished_at=_now())
                return
        repo.set_item(self.conn, batch_id, position, job_id=job["id"])
        start_job(job["id"])
        asked = False
        while True:
            current = renders_repo.get_job(self.conn, job["id"])
            if current is None:
                repo.set_item(self.conn, batch_id, position, status="failed", error="The render no longer exists.",
                              finished_at=_now())
                return
            if current["status"] in TERMINAL_JOB:
                repo.set_item(self.conn, batch_id, position, status=current["status"], error=current["error"],
                              finished_at=current["finished_at"] or _now())
                return
            if not asked and repo.cancel_requested(self.conn, batch_id):
                asked = True
                try:
                    self.render.cancel(job["id"])
                except RenderServiceError:
                    pass
                cancel_job(job["id"])
            sleep(poll_seconds)
