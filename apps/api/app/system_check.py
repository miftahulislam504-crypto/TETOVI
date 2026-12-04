"""System check: is everything the app needs in place, and if not, what to do.

One list of checks serves three places: the System check panel at the top of the page (through
`GET /api/system-check`), the `scripts/doctor.py` command, and the doctor that runs every time a
Codespace starts. It imports nothing outside the standard library and the app's own light modules,
so it can run before the Python packages are installed, and say that they are missing.
"""
import importlib.util
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, List, Optional

from app.config import ROOT_DIR, Settings
from app.llm.suitability import describe_model
from app.render_engine.fonts import find_font

OK, WARN, FAIL = "ok", "warn", "fail"

REQUIRED_PACKAGES = ("fastapi", "pydantic", "uvicorn")
REQUIRED_ENCODERS = ("libx264", "aac")
REQUIRED_DECODERS = ("librsvg",)
# The filters the renderer's FFmpeg commands use: captions (ass), transitions, audio mixing and loudness.
REQUIRED_FILTERS = ("ass", "xfade", "acrossfade", "afade", "amix", "apad", "sidechaincompress", "loudnorm", "alimiter")
# Conjuncts, vowel signs, Bengali digits and the dialogue dash: what a Bengali subtitle needs from a font.
FONT_SAMPLE = "স্ত ক্ষ দ্ব ন্ত ি ী ে ো ০১২৩ আমার জীবন, আমার নিয়ম! My Life, My Rules? — ।"
FREE_DISK_WARN_GB, FREE_DISK_FAIL_GB = 2.0, 0.5

INSTALL_HINT = "Run `bash scripts/setup.sh` (a new Codespace does this by itself)."


@dataclass(frozen=True)
class Check:
    id: str
    label: str
    status: str   # ok, warn (something optional or degraded) or fail (something that must work does not)
    detail: str   # what was found
    fix: str = ""  # what to do, when status is not ok


def _run(command: List[str], timeout: float = 15.0) -> str:
    done = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    return done.stdout


def _ffmpeg_names(ffmpeg: str, listing: str) -> set:
    """The names in `ffmpeg -encoders|-decoders|-filters`. Filter lines read ' T.. name  A->A  text'."""
    names = set()
    for line in _run([ffmpeg, "-hide_banner", listing]).splitlines():
        parts = line.split()
        if len(parts) >= 2 and not line.startswith(("Encoders", "Decoders", "Filters", " ---", "---")):
            names.add(parts[1])
    return names


def check_packages() -> Check:
    missing = [name for name in REQUIRED_PACKAGES if importlib.util.find_spec(name) is None]
    if missing:
        return Check("python_packages", "Python packages", FAIL, f"Not installed: {', '.join(missing)}.",
                     "Run `pip install -r apps/api/requirements-dev.txt`. " + INSTALL_HINT)
    return Check("python_packages", "Python packages", OK, "fastapi, pydantic and uvicorn are installed.")


def check_ffmpeg(settings: Settings) -> List[Check]:
    binary = shutil.which(settings.ffmpeg_path)
    if binary is None:
        why = "Voice cannot be generated and no video can be rendered."
        return [Check("ffmpeg", "FFmpeg", FAIL, f"`{settings.ffmpeg_path}` was not found. {why}",
                      "Install it: `sudo apt-get install -y ffmpeg`. " + INSTALL_HINT)]
    try:
        first = _run([binary, "-version"]).splitlines()[0]
        encoders = _ffmpeg_names(binary, "-encoders")
        decoders = _ffmpeg_names(binary, "-decoders")
        filters = _ffmpeg_names(binary, "-filters")
    except (OSError, subprocess.SubprocessError, IndexError) as exc:
        return [Check("ffmpeg", "FFmpeg", FAIL, f"`{binary}` did not run: {exc}", "Reinstall FFmpeg. " + INSTALL_HINT)]
    checks = [Check("ffmpeg", "FFmpeg", OK, first)]
    lacking = ([f"encoder {n}" for n in REQUIRED_ENCODERS if n not in encoders]
               + [f"decoder {n}" for n in REQUIRED_DECODERS if n not in decoders]
               + [f"filter {n}" for n in REQUIRED_FILTERS if n not in filters])
    if lacking:
        checks.append(Check(
            "ffmpeg_features", "FFmpeg features", FAIL, f"This FFmpeg build lacks: {', '.join(lacking)}.",
            "Use a full FFmpeg build (with libx264, librsvg and libass). On Debian or Ubuntu: `sudo apt-get install -y ffmpeg`."))
    else:
        checks.append(Check("ffmpeg_features", "FFmpeg features", OK,
                            "libx264, AAC, SVG pictures (librsvg), captions (libass), transitions and loudness filters are present."))
    return checks


def check_font(settings: Settings) -> Check:
    found = find_font(FONT_SAMPLE, [settings.fonts_dir])
    if found is None:
        return Check("subtitle_font", "Bengali subtitle font", FAIL,
                     "No installed font can draw Bengali conjuncts, so subtitles cannot be drawn into the picture "
                     "(they would be a separate track instead).",
                     f"Put a Bengali font such as Hind Siliguri in {settings.fonts_dir}, with its licence (see assets/fonts/README.md).")
    where = "bundled with the project" if Path(found.path).resolve().is_relative_to(Path(settings.fonts_dir).resolve()) else "installed on this machine"
    return Check("subtitle_font", "Bengali subtitle font", OK, f"{found.family}, {where}; covers conjuncts and vowel signs.")


def check_voices(settings: Settings) -> Check:
    from app.tts.registry import VoiceConfigError, VoiceRegistry, load_voice_specs
    try:
        registry = VoiceRegistry(load_voice_specs(Path(settings.voices_config_path)), piper_binary=settings.piper_binary,
                                 tts_timeout=settings.tts_timeout_seconds, mms_local_files_only=settings.mms_local_files_only,
                                 elevenlabs=settings.elevenlabs)
        voices = registry.describe()
    except VoiceConfigError as exc:
        return Check("voices", "Voices", FAIL, f"models/voices.json is invalid: {exc}", "Fix the file; the message says where.")
    real = [v for v in voices if v["available"] and v["engine"] != "placeholder"]
    if real:
        return Check("voices", "Voices", OK, f"{len(real)} real voice(s) ready: {', '.join(v['id'] for v in real)}.")
    return Check("voices", "Voices", WARN,
                 "No real voice is installed. Voice generation would make a placeholder tone that does not speak.",
                 "Add a Piper voice to models/voices.json (docs/voice-engine.md). Which local voice to use is decided by the voice bake-off.")


def _check_groq(settings: Settings, llm_health: Optional[Callable[[], object]]) -> List[Check]:
    from app.llm.groq import KEYS_URL, MODELS_URL, GroqClient

    label = "Language model (Groq)"
    g = settings.groq
    if not g.api_key:
        return [Check("llm", label, FAIL, "LLM_PROVIDER is groq but GROQ_API_KEY is not set.",
                      f"Create a free key at {KEYS_URL} and put it in apps/api/.env as GROQ_API_KEY, or in a Codespaces secret. "
                      "Or set LLM_PROVIDER=ollama.")]
    if not g.model:
        return [Check("llm", label, FAIL, "GROQ_MODEL is not set. Groq retires models from time to time, so there is no default.",
                      f"Choose a model from {MODELS_URL} and set GROQ_MODEL in apps/api/.env.")]
    if llm_health is None:
        llm_health = GroqClient(g.api_key, g.model, base_url=g.base_url, timeout=g.timeout_seconds).health
    health = llm_health()
    if not health.reachable or not health.model_available:
        status = WARN if settings.llm_fallback_to_ollama else FAIL
        fix = ("Local Ollama will be used instead while this is wrong." if status == WARN else "") + \
              f" Fix GROQ_API_KEY / GROQ_MODEL in apps/api/.env (models: {MODELS_URL})."
        return [Check("llm", label, status, health.detail or "Groq cannot be used.", fix.strip())]
    return [Check("llm", label, OK, f"Groq answers and offers {health.model}."),
            Check("llm_privacy", "Story text leaves this computer", OK,
                  "With this provider the text of the story is sent to Groq to be tagged. Read Groq's data policy once. "
                  "To keep everything local set LLM_PROVIDER=ollama.")]


def check_llm(settings: Settings, llm_health: Optional[Callable[[], object]] = None) -> List[Check]:
    if settings.llm_provider == "groq":
        return _check_groq(settings, llm_health)
    if llm_health is None:
        from app.llm.ollama import OllamaClient
        client = OllamaClient(settings.ollama_base_url, settings.ollama_model, timeout=settings.ollama_timeout_seconds)
        llm_health = client.health
    health = llm_health()
    if not health.reachable:
        return [Check("llm", "Language model (Ollama)", FAIL, health.detail or f"Cannot reach Ollama at {settings.ollama_base_url}.",
                      "Start Ollama with `ollama serve`. If the command is not found, install it first: `INSTALL_OLLAMA=1 bash scripts/setup.sh`. "
                      "Without it a story cannot be turned into a storyboard.")]
    if not health.model_available:
        return [Check("llm", "Language model (Ollama)", FAIL, health.detail or f"Model {health.model} is not installed.",
                      f"Install it: `ollama pull {health.model}`.")]
    checks = [Check("llm", "Language model (Ollama)", OK, f"Ollama answers and has {health.model}.")]
    hint = describe_model(health.model)
    if hint["level"] == "tags_only":
        checks.append(Check("llm_model", "Model size", WARN, hint["summary"],
                            "Set OLLAMA_MODEL to a larger model in apps/api/.env, then restart the API."))
    else:
        checks.append(Check("llm_model", "Model size", OK, hint["summary"]))
    return checks


def check_github(settings: Settings) -> Check:
    if settings.github.configured:
        return Check("github", "Rendering on GitHub", OK, f"Token and repository are set ({settings.github.repo}).")
    return Check("github", "Rendering on GitHub", WARN,
                 f"Not set up (missing: {', '.join(settings.github.missing())}). Videos can still be rendered on this machine.",
                 "Optional. To render on GitHub Actions set GITHUB_RENDER_TOKEN and GITHUB_RENDER_REPO (docs/github-actions.md).")


def check_storage(settings: Settings) -> List[Check]:
    folder = Path(settings.database_path).parent
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder):
            pass
    except OSError as exc:
        return [Check("storage", "Storage folder", FAIL, f"Cannot write in {folder}: {exc}", "Fix the folder's permissions or set DATABASE_PATH.")]
    free_gb = shutil.disk_usage(folder).free / 1024 ** 3
    status = FAIL if free_gb < FREE_DISK_FAIL_GB else WARN if free_gb < FREE_DISK_WARN_GB else OK
    fix = "" if status == OK else "Free some space: delete old renders in storage/exports and storage/render."
    return [Check("storage", "Storage folder", OK, f"{folder} is writable."),
            Check("disk", "Free disk space", status, f"{free_gb:.1f} GB free.", fix)]


def check_env_file() -> Check:
    path = ROOT_DIR / "apps" / "api" / ".env"
    if path.is_file():
        return Check("env_file", "Settings file", OK, "apps/api/.env exists.")
    return Check("env_file", "Settings file", WARN, "apps/api/.env does not exist, so every setting has its default value.",
                 "Copy .env.example to apps/api/.env to change the model, voice or GitHub settings.")


def run_checks(settings: Settings, *, llm_health: Optional[Callable[[], object]] = None) -> List[Check]:
    """Every check, in the order the page shows them. A check that itself breaks is reported as failed, not raised."""
    steps = [
        ("python_packages", "Python packages", lambda: [check_packages()]),
        ("ffmpeg", "FFmpeg", lambda: check_ffmpeg(settings)),
        ("subtitle_font", "Bengali subtitle font", lambda: [check_font(settings)]),
        ("llm", "Language model", lambda: check_llm(settings, llm_health)),
        ("voices", "Voices", lambda: [check_voices(settings)]),
        ("storage", "Storage folder", lambda: check_storage(settings)),
        ("github", "Rendering on GitHub", lambda: [check_github(settings)]),
        ("env_file", "Settings file", lambda: [check_env_file()]),
    ]
    results: List[Check] = []
    for check_id, label, step in steps:
        try:
            results.extend(step())
        except Exception as exc:  # noqa: BLE001 - one broken check must not hide the others
            results.append(Check(check_id, label, FAIL, f"The check itself failed: {exc}", "Report this; the other checks are unaffected."))
    return results


def summarize(checks: List[Check]) -> dict:
    failed = [c for c in checks if c.status == FAIL]
    warned = [c for c in checks if c.status == WARN]
    return {"ok": not failed, "failed": len(failed), "warnings": len(warned),
            "checks": [asdict(c) for c in checks]}
