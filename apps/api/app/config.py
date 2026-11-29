"""Runtime settings, read from environment variables."""
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from app.render_engine.github_api import DEFAULT_API_URL, GitHubConfig
from app.tts.elevenlabs import DEFAULT_API_URL as ELEVENLABS_API_URL
from app.tts.elevenlabs import ElevenLabsSettings

ROOT_DIR = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Settings:
    database_path: Path
    ollama_base_url: str
    ollama_model: str
    ollama_timeout_seconds: float
    ollama_num_ctx: int
    llm_max_retries: int
    cors_origins: tuple
    # Phase 3 (voice). Defaults keep code that builds Settings without them working.
    audio_dir: Path = ROOT_DIR / "storage" / "audio"
    voices_config_path: Path = ROOT_DIR / "models" / "voices.json"
    ffmpeg_path: str = "ffmpeg"
    piper_binary: str = "piper"
    tts_timeout_seconds: float = 120.0
    mms_local_files_only: bool = False
    # Phase 4 (visuals).
    frames_dir: Path = ROOT_DIR / "storage" / "frames"
    # Phase 5 (timeline and render).
    render_dir: Path = ROOT_DIR / "storage" / "render"
    exports_dir: Path = ROOT_DIR / "storage" / "exports"
    music_dir: Path = ROOT_DIR / "assets" / "music"
    fonts_dir: Path = ROOT_DIR / "assets" / "fonts"
    render_workers: int = 0  # 0 = one per CPU core, at most four
    # Phase 6 (rendering on GitHub Actions). Not configured unless a token and a repository are set.
    github: GitHubConfig = GitHubConfig()
    # Phase 8 (ElevenLabs voice). Not usable until an API key is set.
    elevenlabs: ElevenLabsSettings = ElevenLabsSettings()
    # Stopping the Codespace this API runs in. GitHub sets CODESPACE_NAME inside a Codespace; the button
    # needs a token that may stop it (CODESPACE_STOP_TOKEN, or else the render token).
    codespace_name: str = ""
    codespace_token: str = field(default="", repr=False)


def _resolve_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT_DIR / path


@lru_cache
def get_settings() -> Settings:
    origins = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    database_path = _resolve_path(os.getenv("DATABASE_PATH", "storage/projects/stvas.sqlite3"))
    return Settings(
        database_path=database_path,
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/"),
        ollama_model=os.getenv("OLLAMA_MODEL", "qwen2.5:7b"),
        ollama_timeout_seconds=float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "300")),
        ollama_num_ctx=int(os.getenv("OLLAMA_NUM_CTX", "8192")),
        llm_max_retries=int(os.getenv("LLM_MAX_RETRIES", "2")),
        cors_origins=tuple(o.strip() for o in origins.split(",") if o.strip()),
        audio_dir=_resolve_path(os.getenv("AUDIO_DIR", "storage/audio")),
        voices_config_path=_resolve_path(os.getenv("VOICES_CONFIG", "models/voices.json")),
        ffmpeg_path=os.getenv("FFMPEG_PATH", "ffmpeg"),
        piper_binary=os.getenv("PIPER_BINARY", "piper"),
        tts_timeout_seconds=float(os.getenv("TTS_TIMEOUT_SECONDS", "120")),
        mms_local_files_only=os.getenv("MMS_LOCAL_FILES_ONLY", "0").strip().lower() in ("1", "true", "yes"),
        frames_dir=_resolve_path(os.getenv("FRAMES_DIR", "storage/frames")),
        render_dir=_resolve_path(os.getenv("RENDER_DIR", "storage/render")),
        exports_dir=_resolve_path(os.getenv("EXPORTS_DIR", "storage/exports")),
        music_dir=_resolve_path(os.getenv("MUSIC_DIR", "assets/music")),
        fonts_dir=_resolve_path(os.getenv("FONTS_DIR", "assets/fonts")),
        render_workers=int(os.getenv("RENDER_WORKERS", "0")),
        github=GitHubConfig(
            token=os.getenv("GITHUB_RENDER_TOKEN", "").strip(),
            repo=os.getenv("GITHUB_RENDER_REPO", "").strip().strip("/"),
            workflow=os.getenv("GITHUB_RENDER_WORKFLOW", "render-video.yml").strip(),
            ref=os.getenv("GITHUB_RENDER_REF", "main").strip(),
            api_url=os.getenv("GITHUB_RENDER_API_URL", DEFAULT_API_URL).strip().rstrip("/"),
            poll_seconds=float(os.getenv("GITHUB_RENDER_POLL_SECONDS", "10")),
            timeout_minutes=int(os.getenv("GITHUB_RENDER_TIMEOUT_MINUTES", "120")),
            callback_url=os.getenv("GITHUB_CALLBACK_URL", "").strip().rstrip("/"),
            callback_secret=os.getenv("GITHUB_CALLBACK_SECRET", "").strip(),
        ),
        elevenlabs=ElevenLabsSettings(
            api_key=os.getenv("ELEVENLABS_API_KEY", "").strip(),
            api_url=os.getenv("ELEVENLABS_API_URL", ELEVENLABS_API_URL).strip().rstrip("/"),
            timeout_seconds=float(os.getenv("ELEVENLABS_TIMEOUT_SECONDS", "120")),
            monthly_credits=float(os.getenv("ELEVENLABS_MONTHLY_CREDITS", "10000")),
            reset_day=int(os.getenv("ELEVENLABS_RESET_DAY", "1")),
            cache_dir=_resolve_path(os.getenv("TTS_CACHE_DIR", "storage/tts_cache")),
            database_path=database_path,
        ),
        codespace_name=os.getenv("CODESPACE_NAME", "").strip(),
        codespace_token=(os.getenv("CODESPACE_STOP_TOKEN") or os.getenv("GITHUB_RENDER_TOKEN") or "").strip(),
    )
