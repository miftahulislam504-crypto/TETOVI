"""WAV helpers (standard library) and the FFmpeg processing step.

Every file the voice engine stores is mono, 16-bit PCM at TARGET_SAMPLE_RATE.
"""
import io
import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Callable, List, Union

from app.voice_engine.emotion import Prosody

TARGET_SAMPLE_RATE = 24000
SILENCE_THRESHOLD = "-50dB"
MIN_SPEECH_SECONDS = 0.05


class AudioProcessingError(Exception):
    """Audio could not be read, processed or merged."""


class FFmpegNotFoundError(AudioProcessingError):
    """The ffmpeg program is not installed or not on the path."""


def wav_info(data: bytes):
    """(channels, sample width in bytes, sample rate, frame count) of WAV bytes."""
    try:
        with wave.open(io.BytesIO(data), "rb") as reader:
            return reader.getnchannels(), reader.getsampwidth(), reader.getframerate(), reader.getnframes()
    except (wave.Error, EOFError) as exc:
        raise AudioProcessingError(f"The audio is not a readable WAV file: {exc}") from exc


def wav_duration(data: bytes) -> float:
    _, _, rate, frames = wav_info(data)
    return frames / rate if rate else 0.0


def _read_target_frames(data: bytes) -> bytes:
    channels, width, rate, _ = wav_info(data)
    if (channels, width, rate) != (1, 2, TARGET_SAMPLE_RATE):
        raise AudioProcessingError(
            f"Expected mono 16-bit audio at {TARGET_SAMPLE_RATE} Hz, "
            f"got {channels} channel(s), {width * 8}-bit, {rate} Hz."
        )
    with wave.open(io.BytesIO(data), "rb") as reader:
        return reader.readframes(reader.getnframes())


def concat(parts: List[Union[bytes, float]]) -> bytes:
    """Join target-format WAV files; a float is that many seconds of silence."""
    frames = bytearray()
    for part in parts:
        if isinstance(part, (int, float)):
            frames.extend(b"\x00\x00" * int(round(float(part) * TARGET_SAMPLE_RATE)))
        else:
            frames.extend(_read_target_frames(part))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(TARGET_SAMPLE_RATE)
        writer.writeframes(bytes(frames))
    return buffer.getvalue()


def tempo_filters(factor: float) -> List[str]:
    """atempo only accepts 0.5 to 2.0 per filter, so larger changes are chained."""
    filters = []
    while factor > 2.0:
        filters.append("atempo=2.0")
        factor /= 2.0
    while factor < 0.5:
        filters.append("atempo=0.5")
        factor /= 0.5
    if abs(factor - 1.0) > 1e-3:
        filters.append(f"atempo={factor:.4f}")
    return filters


def build_filter(prosody: Prosody) -> str:
    """The ffmpeg -af chain: resample, trim silence at both ends, pitch, tempo, gain, limit.

    Pitch is shifted by changing the sample rate and then restoring the tempo, which also
    moves the voice's formants. That is fine for small shifts (about 2 semitones) and
    sounds artificial beyond that.
    """
    trim = f"silenceremove=start_periods=1:start_threshold={SILENCE_THRESHOLD},afade=t=in:d=0.01"
    chain = [f"aresample={TARGET_SAMPLE_RATE}", trim, "areverse", trim, "areverse"]
    tempo = prosody.speed
    if abs(prosody.pitch) > 1e-3:
        shifted_rate = int(round(TARGET_SAMPLE_RATE * 2 ** (prosody.pitch / 12)))
        chain += [f"asetrate={shifted_rate}", f"aresample={TARGET_SAMPLE_RATE}"]
        tempo = prosody.speed / (shifted_rate / TARGET_SAMPLE_RATE)
    chain += tempo_filters(tempo)
    if abs(prosody.gain_db) > 1e-3:
        chain.append(f"volume={prosody.gain_db:.2f}dB")
    # level=disabled: by default alimiter scales its output back up to 0 dB, which defeats the limit.
    chain.append("alimiter=limit=0.95:level=disabled")
    return ",".join(chain)


class AudioProcessor:
    def __init__(self, ffmpeg: str = "ffmpeg", timeout: float = 120.0, runner: Callable = subprocess.run):
        self.ffmpeg = ffmpeg
        self.timeout = timeout
        self._runner = runner

    def available(self) -> bool:
        return shutil.which(self.ffmpeg) is not None

    def process(self, wav: bytes, prosody: Prosody) -> bytes:
        """Return target-format WAV bytes with silence trimmed and the prosody applied."""
        wav_info(wav)  # reject non-WAV input before starting ffmpeg
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "in.wav", Path(tmp) / "out.wav"
            source.write_bytes(wav)
            command = [
                self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                "-i", str(source), "-af", build_filter(prosody),
                "-ar", str(TARGET_SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", str(target),
            ]
            try:
                result = self._runner(command, capture_output=True, timeout=self.timeout)
            except FileNotFoundError as exc:
                raise FFmpegNotFoundError(
                    "ffmpeg was not found. Install FFmpeg or set FFMPEG_PATH."
                ) from exc
            except subprocess.TimeoutExpired as exc:
                raise AudioProcessingError(f"ffmpeg took longer than {self.timeout:.0f} s.") from exc
            if result.returncode != 0:
                tail = result.stderr.decode("utf-8", errors="replace").strip()[-400:]
                raise AudioProcessingError(f"ffmpeg failed: {tail}")
            if not target.is_file():
                raise AudioProcessingError("ffmpeg produced no output file.")
            processed = target.read_bytes()
        if wav_duration(processed) < MIN_SPEECH_SECONDS:
            raise AudioProcessingError("The voice produced only silence for this text.")
        return processed


def write_atomic(path: Path, data: bytes) -> None:
    """Write a file so a reader never sees it half written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
