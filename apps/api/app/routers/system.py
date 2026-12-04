"""System check: is everything the app needs in place, and if not, what to do."""
from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.deps import get_llm
from app.llm.base import LLMClient
from app.system_check import run_checks, summarize

router = APIRouter(tags=["system"])


@router.get("/system-check")
def system_check(settings: Settings = Depends(get_settings), llm: LLMClient = Depends(get_llm)) -> dict:
    return summarize(run_checks(settings, llm_health=llm.health))
