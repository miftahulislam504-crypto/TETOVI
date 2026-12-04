"""Stopping the Codespace this API runs in, from the page.

A Codespace keeps costing free hours until it is stopped (it stops by itself only after a quiet spell). The
page offers a button for it. Stopping ends everything inside the machine, so two things are checked first:

* what a restart would lose (a render on this computer, a batch item waiting to start, a story analysis):
  the answer is "no" unless the person insists (`force`);
* that the caller is allowed: a page on another site must not be able to do this (see `origin_allowed`).

The call to GitHub needs a token of its own (`CODESPACE_STOP_TOKEN`); without it the page says which setting
is missing. The token is never part of an answer, a log line or an error.
"""
import sqlite3
from dataclasses import replace
from typing import List, Optional

from app.config import Settings
from app.render_engine.github_api import GitHubClient, GitHubError
from app.repositories import batches as batches_repo
from app.repositories import projects as projects_repo
from app.repositories import renders as renders_repo

TOKEN_SETTING = "CODESPACE_STOP_TOKEN"


class CodespaceError(Exception):
    """Stopping was refused or failed. `status_code` is the HTTP status; `busy` lists what stopping would lose."""

    def __init__(self, message: str, status_code: int, busy: Optional[List[str]] = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.busy = busy or []

    @property
    def detail(self):
        """A plain string, or (when work would be lost) the message with the reasons, so the page can ask first."""
        return {"message": self.message, "busy": self.busy} if self.busy else self.message


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def busy_reasons(conn: sqlite3.Connection) -> List[str]:
    """What stopping the machine would lose, one sentence each. Empty when nothing is in the way."""
    reasons: List[str] = []
    renders = renders_repo.lost_on_restart(conn)
    if renders:
        reasons.append(f"{_count(len(renders), 'render is', 'renders are')} in progress on this computer "
                       "and would be lost. (A render running on GitHub does not need this computer.)")
    waiting = batches_repo.waiting_items(conn)
    if waiting:
        reasons.append(f"{_count(len(waiting), 'batch item is', 'batch items are')} waiting to start and "
                       "would be cancelled.")
    jobs = projects_repo.unfinished_jobs(conn)
    if jobs:
        reasons.append(f"{_count(len(jobs), 'story analysis is', 'story analyses are')} still running and "
                       "would have to be started again.")
    return reasons


def missing_settings(settings: Settings) -> List[str]:
    """The settings still to be filled in, by environment variable name. Nothing is missing outside a Codespace."""
    if not settings.codespace_name:
        return []
    return [] if settings.codespace_token else [TOKEN_SETTING]


def origin_allowed(settings: Settings, origin: Optional[str]) -> bool:
    """A browser sends `Origin` on a request from a page. No Origin means a tool such as curl: allowed.

    A page may stop the Codespace only if its address is one of `CORS_ORIGINS`, the same list that lets it
    talk to this API at all. Without this check any web page the person opens could make the request.
    """
    if origin is None:
        return True
    allowed = {o.rstrip("/") for o in settings.cors_origins}
    return origin.rstrip("/") in allowed


def status(settings: Settings, conn: sqlite3.Connection) -> dict:
    """What the page needs to decide whether to show the button, and how."""
    if not settings.codespace_name:
        return {"in_codespace": False, "name": None, "can_stop": False, "missing": [], "message": "", "busy": []}
    missing = missing_settings(settings)
    message = ""
    if missing:
        message = (f"To stop this Codespace from here, set {', '.join(missing)} (a GitHub token with the permission "
                   "\"Codespaces lifecycle admin\") as a Codespaces secret, then restart the API. See docs/codespaces.md.")
    return {"in_codespace": True, "name": settings.codespace_name, "can_stop": not missing, "missing": missing,
            "message": message, "busy": busy_reasons(conn)}


def stop(settings: Settings, conn: sqlite3.Connection, *, force: bool = False, client: Optional[GitHubClient] = None) -> dict:
    """Ask GitHub to stop this Codespace. Raises `CodespaceError` when it must not or cannot be done."""
    if not settings.codespace_name:
        raise CodespaceError("This API is not running in a Codespace, so there is nothing to stop.", 404)
    missing = missing_settings(settings)
    if missing:
        raise CodespaceError(f"Stopping needs {', '.join(missing)}. Set it as a Codespaces secret, restart the API, "
                             "then try again. See docs/codespaces.md.", 409)
    busy = busy_reasons(conn)
    if busy and not force:
        raise CodespaceError("The Codespace was not stopped, because it would lose work. Stop anyway, or wait "
                             "until it is done.", 409, busy)
    # The stop call has no repository: only the token and the API address of the render settings are used.
    github = client or GitHubClient(replace(settings.github, token=settings.codespace_token), attempts=2)
    try:
        github.stop_codespace(settings.codespace_name)
    except GitHubError as exc:
        raise CodespaceError(str(exc), 502) from None
    return {"stopping": True, "name": settings.codespace_name}
