"""Voice Studio API: pick a voice, generate narration, preview, adjust, export subtitles."""
import logging
import sqlite3
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse

from app.audio_http import RangeNotSatisfiable, parse_byte_range
from app.config import Settings, get_settings
from app.deps import get_audio_processor, get_db, get_voice_registry
from app.repositories import projects as repo
from app.repositories import voice_ratings as ratings_repo
from app.schemas.voice import (
    CastSuggestionOut, CreditsOut, GenerateVoiceRequest, GenerateVoiceResponse, PronunciationIn, PronunciationOut, SegmentOverridesIn,
    SetCastRequest, SetCreditsUsedRequest, SetEmotionModelRequest, SetEnglishWordsRequest, VoiceCreditsOut,
    VoiceListOut, VoiceRatingRequest, VoiceStateOut, VoiceTestOut, VoiceTestRequest,
)
from app.tts.base import TTSSynthesisError, TTSUnavailableError
from app.tts.registry import VoiceRegistry
from app.voice_engine.pronunciation import get_store as get_pronunciation_store
from app.voice_engine.voice_test import VoiceTestError, VoiceTester, apply_ratings
from app.voice_engine.audio import AudioProcessingError, AudioProcessor, FFmpegNotFoundError
from app.voice_engine.service import (
    SegmentNotFoundError, VoiceNotReadyError, VoiceSelectionError, VoiceService,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["voice"])

JOB_GENERATE_VOICE = "generate_voice"


def _service(conn: sqlite3.Connection, registry: VoiceRegistry, processor: AudioProcessor,
             settings: Settings) -> VoiceService:
    return VoiceService(conn, registry, processor, settings.audio_dir,
                        pronunciation=get_pronunciation_store(settings.pronunciation_path))


def _project_or_404(conn: sqlite3.Connection, project_id: str) -> dict:
    project = repo.get_project(conn, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


def _http_error(exc: Exception) -> HTTPException:
    """Map a voice-engine exception to the HTTP error the client should see."""
    if isinstance(exc, VoiceNotReadyError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, VoiceSelectionError):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, SegmentNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, FFmpegNotFoundError):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, TTSUnavailableError):
        return HTTPException(status_code=503, detail=f"The selected voice cannot run: {exc}")
    return HTTPException(status_code=502, detail=f"Voice generation failed: {exc}")


def _wav_response(path: Path, request: Request) -> Response:
    data = path.read_bytes()
    size = len(data)
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-cache"}
    try:
        byte_range = parse_byte_range(request.headers.get("range"), size)
    except RangeNotSatisfiable:
        return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{size}"})
    if byte_range is None:
        return Response(content=data, media_type="audio/wav", headers=headers)
    first, last = byte_range
    headers["Content-Range"] = f"bytes {first}-{last}/{size}"
    return Response(content=data[first:last + 1], status_code=206, media_type="audio/wav", headers=headers)


@router.get("/voices", response_model=VoiceListOut)
def list_voices(conn: sqlite3.Connection = Depends(get_db), registry: VoiceRegistry = Depends(get_voice_registry),
                processor: AudioProcessor = Depends(get_audio_processor)):
    voices = apply_ratings(registry.describe(), ratings_repo.get_all(conn), registry)
    return {"voices": voices, "ffmpeg_available": processor.available()}


def _tester(conn: sqlite3.Connection, registry: VoiceRegistry, processor: AudioProcessor,
            settings: Settings) -> VoiceTester:
    return VoiceTester(conn, registry, processor, settings.audio_dir,
                       pronunciation=get_pronunciation_store(settings.pronunciation_path))


def _test_error(exc: VoiceTestError) -> HTTPException:
    message = str(exc)
    if "not registered" in message:
        return HTTPException(status_code=404, detail=message)
    if message.startswith(("This voice is metered", "Play the three")):
        return HTTPException(status_code=409, detail=message)
    if "cannot run" in message or "FFmpeg" in message:
        return HTTPException(status_code=503, detail=message)
    return HTTPException(status_code=422, detail=message)


@router.get("/voices/{voice_id}/test", response_model=VoiceTestOut)
def get_voice_test(voice_id: str, conn: sqlite3.Connection = Depends(get_db),
                   registry: VoiceRegistry = Depends(get_voice_registry),
                   processor: AudioProcessor = Depends(get_audio_processor),
                   settings: Settings = Depends(get_settings)):
    """The three test lines of a voice, which of them have been made, and the rating it was given."""
    try:
        return _tester(conn, registry, processor, settings).state(voice_id)
    except VoiceTestError as exc:
        raise _test_error(exc)


@router.post("/voices/{voice_id}/test", response_model=VoiceTestOut)
def make_voice_test(voice_id: str, body: Optional[VoiceTestRequest] = None,
                    conn: sqlite3.Connection = Depends(get_db),
                    registry: VoiceRegistry = Depends(get_voice_registry),
                    processor: AudioProcessor = Depends(get_audio_processor),
                    settings: Settings = Depends(get_settings)):
    """Speak the three test lines with this voice so they can be played and rated."""
    try:
        return _tester(conn, registry, processor, settings).generate(
            voice_id, allow_credits=bool(body and body.allow_credits))
    except VoiceTestError as exc:
        raise _test_error(exc)
    except Exception as exc:  # the engine failed: show why, never a bare 500
        raise _http_error(exc)


@router.get("/voices/{voice_id}/test/{number}/audio")
def get_voice_test_audio(voice_id: str, number: int, request: Request, conn: sqlite3.Connection = Depends(get_db),
                         registry: VoiceRegistry = Depends(get_voice_registry),
                         processor: AudioProcessor = Depends(get_audio_processor),
                         settings: Settings = Depends(get_settings)):
    tester = _tester(conn, registry, processor, settings)
    try:
        tester.state(voice_id)  # 404 for an unknown voice
    except VoiceTestError as exc:
        raise _test_error(exc)
    path = tester.sample_path(voice_id, number)
    if number < 1 or not path.is_file():
        raise HTTPException(status_code=404, detail="This test line has not been made yet.")
    return _wav_response(path, request)


@router.put("/voices/{voice_id}/rating", response_model=VoiceTestOut)
def rate_voice(voice_id: str, body: VoiceRatingRequest, conn: sqlite3.Connection = Depends(get_db),
               registry: VoiceRegistry = Depends(get_voice_registry),
               processor: AudioProcessor = Depends(get_audio_processor),
               settings: Settings = Depends(get_settings)):
    """Your 1 to 5 after listening. 4 or more makes the voice verified."""
    try:
        return _tester(conn, registry, processor, settings).rate(voice_id, body.score, body.note)
    except VoiceTestError as exc:
        raise _test_error(exc)


@router.delete("/voices/{voice_id}/rating", response_model=VoiceTestOut)
def clear_voice_rating(voice_id: str, conn: sqlite3.Connection = Depends(get_db),
                       registry: VoiceRegistry = Depends(get_voice_registry),
                       processor: AudioProcessor = Depends(get_audio_processor),
                       settings: Settings = Depends(get_settings)):
    try:
        return _tester(conn, registry, processor, settings).clear_rating(voice_id)
    except VoiceTestError as exc:
        raise _test_error(exc)


@router.get("/voice/credits", response_model=CreditsOut)
def get_credits(registry: VoiceRegistry = Depends(get_voice_registry)):
    """Credits used and left on the metered voice service this period."""
    return registry.credits()


@router.put("/voice/credits", response_model=CreditsOut)
def set_credits_used(body: SetCreditsUsedRequest, registry: VoiceRegistry = Depends(get_voice_registry)):
    """Correct this machine's count to match the provider's dashboard."""
    if not registry.set_credits_used(body.used):
        raise HTTPException(status_code=409, detail="No credit count is kept: the voice service is not set up.")
    return registry.credits()


@router.get("/projects/{project_id}/voice", response_model=VoiceStateOut)
def get_voice_state(project_id: str, conn: sqlite3.Connection = Depends(get_db),
                    registry: VoiceRegistry = Depends(get_voice_registry),
                    processor: AudioProcessor = Depends(get_audio_processor),
                    settings: Settings = Depends(get_settings)):
    project = _project_or_404(conn, project_id)
    try:
        return _service(conn, registry, processor, settings).state(project)
    except VoiceNotReadyError as exc:
        raise _http_error(exc)


@router.post("/projects/{project_id}/voice/generate", response_model=GenerateVoiceResponse)
def generate_voice(project_id: str, body: Optional[GenerateVoiceRequest] = None,
                   conn: sqlite3.Connection = Depends(get_db),
                   registry: VoiceRegistry = Depends(get_voice_registry),
                   processor: AudioProcessor = Depends(get_audio_processor),
                   settings: Settings = Depends(get_settings)):
    """Generate voice for one scene, or for every scene. Only segments that are missing,
    stale or failed are synthesized unless `force` is set."""
    body = body or GenerateVoiceRequest()
    project = _project_or_404(conn, project_id)
    service = _service(conn, registry, processor, settings)
    job = repo.create_job(conn, project_id, JOB_GENERATE_VOICE)
    try:
        result = service.generate(project, scene_id=body.scene_id, force=body.force)
    except (VoiceNotReadyError, VoiceSelectionError, SegmentNotFoundError, FFmpegNotFoundError,
            TTSUnavailableError, TTSSynthesisError, AudioProcessingError) as exc:
        repo.finish_job(conn, job["id"], status="failed", attempts=0, error=str(exc))
        logger.warning("generate-voice: %s", exc)
        raise _http_error(exc)
    failed = len(result["failures"])
    job = repo.finish_job(
        conn, job["id"], status="failed" if failed else "succeeded", attempts=result["attempted"],
        error=f"{failed} segment(s) failed: " + "; ".join(f["error"] for f in result["failures"][:3]) if failed else None,
    )
    return {"state": service.state(project), "job": job, **result}


@router.post("/projects/{project_id}/voice/segments/{segment_id}/regenerate",
             response_model=GenerateVoiceResponse)
def regenerate_segment(project_id: str, segment_id: str, conn: sqlite3.Connection = Depends(get_db),
                       registry: VoiceRegistry = Depends(get_voice_registry),
                       processor: AudioProcessor = Depends(get_audio_processor),
                       settings: Settings = Depends(get_settings)):
    project = _project_or_404(conn, project_id)
    service = _service(conn, registry, processor, settings)
    job = repo.create_job(conn, project_id, JOB_GENERATE_VOICE)
    try:
        result = service.regenerate_segment(project, segment_id)
    except (VoiceNotReadyError, VoiceSelectionError, SegmentNotFoundError, FFmpegNotFoundError,
            TTSUnavailableError, TTSSynthesisError, AudioProcessingError) as exc:
        repo.finish_job(conn, job["id"], status="failed", attempts=0, error=str(exc))
        raise _http_error(exc)
    failed = len(result["failures"])
    job = repo.finish_job(conn, job["id"], status="failed" if failed else "succeeded", attempts=1,
                          error=result["failures"][0]["error"] if failed else None)
    return {"state": service.state(project), "job": job, **result}


@router.put("/projects/{project_id}/voice/segments/{segment_id}", response_model=VoiceStateOut)
def set_segment_overrides(project_id: str, segment_id: str, body: SegmentOverridesIn,
                          conn: sqlite3.Connection = Depends(get_db),
                          registry: VoiceRegistry = Depends(get_voice_registry),
                          processor: AudioProcessor = Depends(get_audio_processor),
                          settings: Settings = Depends(get_settings)):
    project = _project_or_404(conn, project_id)
    service = _service(conn, registry, processor, settings)
    try:
        service.set_overrides(project, segment_id, body.model_dump(exclude_none=True))
        return service.state(project)
    except (VoiceNotReadyError, SegmentNotFoundError) as exc:
        raise _http_error(exc)


@router.put("/projects/{project_id}/voice/cast", response_model=VoiceStateOut)
def set_cast(project_id: str, body: SetCastRequest, conn: sqlite3.Connection = Depends(get_db),
             registry: VoiceRegistry = Depends(get_voice_registry),
             processor: AudioProcessor = Depends(get_audio_processor),
             settings: Settings = Depends(get_settings)):
    """Choose which voice speaks each character's dialogue (replaces the whole cast)."""
    project = _project_or_404(conn, project_id)
    service = _service(conn, registry, processor, settings)
    try:
        service.set_cast(project, body.voices)
        return service.state(project)
    except (VoiceNotReadyError, VoiceSelectionError) as exc:
        raise _http_error(exc)


@router.get("/projects/{project_id}/voice/cast-suggestion", response_model=List[CastSuggestionOut])
def suggest_cast_voices(project_id: str, conn: sqlite3.Connection = Depends(get_db),
                        registry: VoiceRegistry = Depends(get_voice_registry),
                        processor: AudioProcessor = Depends(get_audio_processor),
                        settings: Settings = Depends(get_settings)):
    """A proposed voice for each character, from the gender and age in the story. Saves nothing."""
    project = _project_or_404(conn, project_id)
    try:
        return _service(conn, registry, processor, settings).suggest_cast(project)
    except VoiceNotReadyError as exc:
        raise _http_error(exc)


@router.put("/projects/{project_id}/voice/emotion-model", response_model=VoiceStateOut)
def set_emotion_model(project_id: str, body: SetEmotionModelRequest, conn: sqlite3.Connection = Depends(get_db),
                      registry: VoiceRegistry = Depends(get_voice_registry),
                      processor: AudioProcessor = Depends(get_audio_processor),
                      settings: Settings = Depends(get_settings)):
    """Choose how emotion is performed: 'basic' (each line on its own) or 'contextual' (shaped by its neighbours)."""
    project = _project_or_404(conn, project_id)
    service = _service(conn, registry, processor, settings)
    try:
        service.set_emotion_model(project, body.emotion_model)
        return service.state(project)
    except (VoiceNotReadyError, VoiceSelectionError) as exc:
        raise _http_error(exc)


@router.put("/projects/{project_id}/voice/english-words", response_model=VoiceStateOut)
def set_english_words(project_id: str, body: SetEnglishWordsRequest, conn: sqlite3.Connection = Depends(get_db),
                      registry: VoiceRegistry = Depends(get_voice_registry),
                      processor: AudioProcessor = Depends(get_audio_processor),
                      settings: Settings = Depends(get_settings)):
    """How English words inside Bengali text are spoken: 'phonetic' (through the pronunciation dictionary) or
    'as_is' (handed to the voice untouched)."""
    project = _project_or_404(conn, project_id)
    service = _service(conn, registry, processor, settings)
    try:
        service.set_english_words(project, body.english_words)
        return service.state(project)
    except (VoiceNotReadyError, VoiceSelectionError) as exc:
        raise _http_error(exc)


@router.get("/voice/pronunciation", response_model=PronunciationOut)
def get_pronunciation(conn: sqlite3.Connection = Depends(get_db), registry: VoiceRegistry = Depends(get_voice_registry),
                      processor: AudioProcessor = Depends(get_audio_processor),
                      settings: Settings = Depends(get_settings)):
    try:
        return {"entries": _service(conn, registry, processor, settings).pronunciation_entries()}
    except ValueError as exc:  # a file that cannot be read is shown, not hidden
        raise HTTPException(status_code=500, detail=str(exc))


@router.put("/voice/pronunciation", response_model=PronunciationOut)
def put_pronunciation(body: PronunciationIn, conn: sqlite3.Connection = Depends(get_db),
                      registry: VoiceRegistry = Depends(get_voice_registry),
                      processor: AudioProcessor = Depends(get_audio_processor),
                      settings: Settings = Depends(get_settings)):
    """Replace the whole dictionary. Lines whose spoken form changes become 'stale' and are made again."""
    try:
        return {"entries": _service(conn, registry, processor, settings).save_pronunciation(body.entries)}
    except VoiceSelectionError as exc:
        raise _http_error(exc)


@router.get("/projects/{project_id}/voice/credits", response_model=VoiceCreditsOut)
def get_project_credits(project_id: str, conn: sqlite3.Connection = Depends(get_db),
                        registry: VoiceRegistry = Depends(get_voice_registry),
                        processor: AudioProcessor = Depends(get_audio_processor),
                        settings: Settings = Depends(get_settings)):
    """What generating the pending lines would cost on a metered voice, and what is left."""
    project = _project_or_404(conn, project_id)
    try:
        return _service(conn, registry, processor, settings).credit_estimate(project)
    except VoiceNotReadyError as exc:
        raise _http_error(exc)


@router.get("/projects/{project_id}/voice/segments/{segment_id}/audio")
def get_segment_audio(project_id: str, segment_id: str, request: Request,
                      conn: sqlite3.Connection = Depends(get_db),
                      registry: VoiceRegistry = Depends(get_voice_registry),
                      processor: AudioProcessor = Depends(get_audio_processor),
                      settings: Settings = Depends(get_settings)):
    project = _project_or_404(conn, project_id)
    try:
        path = _service(conn, registry, processor, settings).segment_audio(project, segment_id)
    except (VoiceNotReadyError, SegmentNotFoundError) as exc:
        raise _http_error(exc)
    if path is None:
        raise HTTPException(status_code=404, detail="This segment has no audio yet.")
    return _wav_response(path, request)


@router.get("/projects/{project_id}/voice/scenes/{scene_id}/audio")
def get_scene_audio(project_id: str, scene_id: str, request: Request,
                    conn: sqlite3.Connection = Depends(get_db),
                    registry: VoiceRegistry = Depends(get_voice_registry),
                    processor: AudioProcessor = Depends(get_audio_processor),
                    settings: Settings = Depends(get_settings)):
    project = _project_or_404(conn, project_id)
    service = _service(conn, registry, processor, settings)
    try:
        known = {scene["scene_id"] for scene in service.state(project)["scenes"]}
        if scene_id not in known:
            raise SegmentNotFoundError(f"Scene '{scene_id}' has nothing to speak.")
        path = service.ensure_scene_audio(project, scene_id)
    except (VoiceNotReadyError, SegmentNotFoundError) as exc:
        raise _http_error(exc)
    if path is None:
        raise HTTPException(status_code=409, detail="Generate voice for every segment of this scene first.")
    return _wav_response(path, request)


@router.get("/projects/{project_id}/subtitles.srt", response_class=PlainTextResponse)
def get_subtitles(project_id: str, conn: sqlite3.Connection = Depends(get_db),
                  registry: VoiceRegistry = Depends(get_voice_registry),
                  processor: AudioProcessor = Depends(get_audio_processor),
                  settings: Settings = Depends(get_settings)):
    project = _project_or_404(conn, project_id)
    try:
        srt = _service(conn, registry, processor, settings).build_srt(project)
    except VoiceNotReadyError as exc:
        raise _http_error(exc)
    return PlainTextResponse(srt, media_type="application/x-subrip; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="captions.srt"'})
