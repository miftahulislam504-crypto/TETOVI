from dataclasses import asdict

from fastapi import APIRouter, Depends

from app.deps import get_llm
from app.llm.base import LLMClient, provider_of
from app.llm.suitability import describe_model

router = APIRouter(tags=["health"])


@router.get("/health")
def health(llm: LLMClient = Depends(get_llm)) -> dict:
    health = llm.health()
    # `model_hint` says what a model of this size can be trusted with (a guess from its name).
    cloud = bool(getattr(llm, "cloud", False))
    hint = describe_model(health.model)
    if cloud:  # a hosted model is not judged by the size in its name
        hint = {"model": health.model, "size_billions": None, "level": "cloud",
                "summary": f"A hosted model ({provider_of(llm)}). The text of the story is sent to it."}
    # The key is called "ollama" for the pages that already read it; `provider` and `cloud` say which model it is.
    return {"status": "ok", "ollama": asdict(health), "model_hint": hint, "provider": provider_of(llm), "cloud": cloud}
