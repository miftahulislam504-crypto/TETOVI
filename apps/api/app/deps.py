"""FastAPI dependencies."""
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Iterator

from fastapi import Depends, HTTPException

from app.config import Settings, get_settings
from app.database import connect
from app.llm.base import LLMClient
from app.llm.ollama import OllamaClient
from app.tts.elevenlabs import ElevenLabsSettings
from app.tts.registry import VoiceConfigError, VoiceRegistry, load_voice_specs
from app.visual_engine.raster import FrameRasterizer
from app.voice_engine.audio import AudioProcessor


def get_db(settings: Settings = Depends(get_settings)) -> Iterator[sqlite3.Connection]:
    conn = connect(settings.database_path)
    try:
        yield conn
    finally:
        conn.close()


def get_llm(settings: Settings = Depends(get_settings)) -> LLMClient:
    return OllamaClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout=settings.ollama_timeout_seconds,
        num_ctx=settings.ollama_num_ctx,
    )


@lru_cache
def _registry(config_path: str, piper_binary: str, timeout: float, mms_local_only: bool,
              elevenlabs: ElevenLabsSettings) -> VoiceRegistry:
    # Cached so a loaded speech model is reused between requests. Editing voices.json
    # takes effect after the API restarts.
    return VoiceRegistry(
        load_voice_specs(Path(config_path)), piper_binary=piper_binary,
        tts_timeout=timeout, mms_local_files_only=mms_local_only, elevenlabs=elevenlabs,
    )


def get_voice_registry(settings: Settings = Depends(get_settings)) -> VoiceRegistry:
    try:
        return _registry(str(settings.voices_config_path), settings.piper_binary,
                         settings.tts_timeout_seconds, settings.mms_local_files_only, settings.elevenlabs)
    except VoiceConfigError as exc:
        raise HTTPException(status_code=500, detail=f"Voice configuration error: {exc}")


def get_audio_processor(settings: Settings = Depends(get_settings)) -> AudioProcessor:
    return AudioProcessor(ffmpeg=settings.ffmpeg_path)


def get_rasterizer(settings: Settings = Depends(get_settings)) -> FrameRasterizer:
    return FrameRasterizer(ffmpeg=settings.ffmpeg_path)
