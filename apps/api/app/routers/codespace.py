"""Stop the Codespace this API runs in (and say whether that is possible)."""
import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from app import codespace
from app.config import Settings, get_settings
from app.deps import get_db
from app.schemas.codespace import CodespaceStatusOut, CodespaceStopIn, CodespaceStopOut

router = APIRouter(tags=["codespace"])


@router.get("/codespace", response_model=CodespaceStatusOut)
def codespace_status(settings: Settings = Depends(get_settings), conn: sqlite3.Connection = Depends(get_db)):
    """Outside a Codespace `in_codespace` is false and the page shows nothing."""
    return codespace.status(settings, conn)


@router.post("/codespace/stop", response_model=CodespaceStopOut)
def stop_codespace(request: Request, body: Optional[CodespaceStopIn] = None,
                   settings: Settings = Depends(get_settings), conn: sqlite3.Connection = Depends(get_db)):
    """Ask GitHub to stop this Codespace. Refused (409) while work would be lost, unless `force` is true."""
    if not codespace.origin_allowed(settings, request.headers.get("origin")):
        raise HTTPException(status_code=403, detail="This page is not allowed to stop the Codespace. "
                            "Add its address to CORS_ORIGINS if it should be.")
    try:
        return codespace.stop(settings, conn, force=bool(body and body.force))
    except codespace.CodespaceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
