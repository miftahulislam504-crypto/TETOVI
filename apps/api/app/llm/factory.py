"""Build the LLM client the settings ask for."""
from app.config import Settings
from app.llm.base import LLMClient
from app.llm.cache import LLMCache
from app.llm.fallback import FallbackLLM
from app.llm.groq import GroqClient
from app.llm.ollama import OllamaClient


def build_ollama(settings: Settings) -> OllamaClient:
    return OllamaClient(
        base_url=settings.ollama_base_url, model=settings.ollama_model, timeout=settings.ollama_timeout_seconds,
        num_ctx=settings.ollama_num_ctx, total_timeout=settings.ollama_total_timeout_seconds,
        temperature=settings.ollama_temperature, repeat_penalty=settings.ollama_repeat_penalty or None,
        keep_alive=settings.ollama_keep_alive or None,
    )


def build_llm(settings: Settings) -> LLMClient:
    local = build_ollama(settings)
    if settings.llm_provider != "groq":
        return local
    g = settings.groq
    cloud = GroqClient(
        api_key=g.api_key, model=g.model, base_url=g.base_url, timeout=g.timeout_seconds,
        total_timeout=g.total_timeout_seconds, max_attempts=g.max_attempts, max_wait=g.max_rate_limit_wait_seconds,
        reasoning_effort=g.reasoning_effort, temperature=settings.ollama_temperature,
        cache=LLMCache(settings.llm_cache_dir) if settings.llm_cache_enabled else None,
    )
    return FallbackLLM(cloud, local) if settings.llm_fallback_to_ollama else cloud
