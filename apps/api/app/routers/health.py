from dataclasses import asdict

from fastapi import APIRouter, Depends

from app.deps import get_llm
from app.llm.base import LLMClient

router = APIRouter(tags=["health"])


@router.get("/health")
def health(llm: LLMClient = Depends(get_llm)) -> dict:
    return {"status": "ok", "ollama": asdict(llm.health())}
