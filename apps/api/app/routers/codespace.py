"""Stop the GitHub Codespace this API runs in. Outside a Codespace there is nothing to stop."""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request

from app.config import Settings, get_settings
from app.deps import get_db
from app.render_engine.github_api import GitHubClient, GitHubConfig, GitHubError
from app.repositories import batches as batches_repo
from app.repositories import renders as renders_repo
from app.schemas.codespace import CodespaceBusyOut, CodespaceOut, CodespaceStopIn, CodespaceStopOut

router = APIRouter(tags=["codespace"])

CODESPACES_URL = "https://github.com/codespaces"


def _missing(settings: Settings) -> list:
    return [] if settings.codespace_token else ["CODESPACE_STOP_TOKEN"]


def _busy(conn: sqlite3.Connection) -> CodespaceBusyOut:
    active = renders_repo.count_active(conn)
    return CodespaceBusyOut(local_renders=active["local"], github_renders=active["github"],
                            batch_items=batches_repo.count_active_items(conn))


@router.get("/codespace", response_model=CodespaceOut)
def codespace_status(conn: sqlite3.Connection = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Whether this API runs in a Codespace, whether it can stop it, and what a stop would interrupt."""
    return CodespaceOut(available=bool(settings.codespace_name), name=settings.codespace_name or None,
                        can_stop=bool(settings.codespace_token), missing=_missing(settings),
                        busy=_busy(conn), url=CODESPACES_URL)


def _check_origin(request: Request, settings: Settings) -> None:
    """A page on another site must not be able to stop the Codespace. Browsers always send Origin on a POST."""
    origin = request.headers.get("origin")
    allowed = settings.cors_origins
    if origin and "*" not in allowed and origin not in allowed:
        raise HTTPException(status_code=403, detail="This request came from a page that is not allowed to use the API.")


@router.post("/codespace/stop", response_model=CodespaceStopOut)
def stop_codespace(body: CodespaceStopIn, request: Request, conn: sqlite3.Connection = Depends(get_db),
                   settings: Settings = Depends(get_settings)):
    _check_origin(request, settings)
    if not settings.codespace_name:
        raise HTTPException(status_code=404, detail="This API is not running in a GitHub Codespace, so there is nothing to stop.")
    if not settings.codespace_token:
        raise HTTPException(status_code=409, detail="Set " + ", ".join(_missing(settings)) +
                            " in the API's environment, then restart the API.")
    busy = _busy(conn)
    if not body.force and (busy.local_renders or busy.batch_items):
        raise HTTPException(status_code=409, detail="A render is still running on this computer. Stopping now would lose it.")
    client = GitHubClient(GitHubConfig(token=settings.codespace_token, api_url=settings.github.api_url))
    try:
        client.stop_codespace(settings.codespace_name)
    except GitHubError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return CodespaceStopOut(stopping=True, name=settings.codespace_name, url=CODESPACES_URL)
