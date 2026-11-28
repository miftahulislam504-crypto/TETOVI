"""GitHub rendering: is it set up, and the callback a GitHub runner sends while it renders."""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.deps import get_db
from app.render_engine.github_api import GitHubClient
from app.render_engine.github_callback import SIGNATURE_HEADER, TIMESTAMP_HEADER, CallbackError, verify
from app.render_engine.github_remote import apply_callback
from app.schemas.render import GitHubCallbackIn, GitHubCallbackOut, GitHubCheckOut

router = APIRouter(tags=["github"])


@router.post("/github/check", response_model=GitHubCheckOut)
def check_github(settings: Settings = Depends(get_settings)):
    """Ask GitHub whether the token can see the repository, the branch and the workflow."""
    gh = settings.github
    if not gh.configured:
        message = "Set " + ", ".join(gh.missing()) + " in the API's environment, then restart the API."
        return GitHubCheckOut(ok=False, checks=[{"key": "settings", "ok": False, "message": message}])
    checks = [{"key": "settings", "ok": True, "message": f"Token and repository {gh.repo} are set."}]
    checks += GitHubClient(gh).check_setup()
    return GitHubCheckOut(ok=all(c["ok"] for c in checks) and len(checks) == 4, checks=checks)


@router.post("/render-callbacks/github", response_model=GitHubCallbackOut)
async def github_callback(request: Request, conn: sqlite3.Connection = Depends(get_db),
                          settings: Settings = Depends(get_settings)):
    """Progress from a GitHub runner. Signed with a shared secret; it can move the bar but never finish a job."""
    body = await request.body()
    secret = settings.github.callback_secret
    try:
        verify(secret, request.headers.get(TIMESTAMP_HEADER), request.headers.get(SIGNATURE_HEADER), body)
    except CallbackError as exc:
        raise HTTPException(status_code=401 if secret else 404, detail=str(exc))
    try:
        data = GitHubCallbackIn.model_validate_json(body)
    except ValidationError:
        raise HTTPException(status_code=422, detail="The callback is not valid.")
    outcome = apply_callback(conn, data.job_id, data.stage, data.progress, data.message)
    if outcome == "unknown":
        raise HTTPException(status_code=404, detail="That render does not exist.")
    return GitHubCallbackOut(accepted=outcome == "accepted")
