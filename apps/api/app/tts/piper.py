"""Piper adapter. Runs the Piper command line program once per piece of text.

Command: <binary> -m MODEL [-c CONFIG] [-s SPEAKER] -f OUT.wav, text on stdin. `binary` may be
several words, for example "python -m piper". Short flags are used because they are shared by
the older piper binary and the newer piper-tts package.
"""
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from app.tts.base import TTSHealth, TTSSynthesisError, TTSUnavailableError, VoiceSpec


class PiperEngine:
    max_chars = 250

    def __init__(self, voice: VoiceSpec, *, binary: str = "piper", timeout: float = 120.0,
                 runner: Callable = subprocess.run):
        self.voice = voice
        self.timeout = timeout
        self._runner = runner
        self._command = shlex.split(binary, posix=(os.name != "nt"))

    def health(self) -> TTSHealth:
        if not self._command or shutil.which(self._command[0]) is None:
            return TTSHealth(False, f"Piper program '{' '.join(self._command)}' was not found.")
        if not Path(self.voice.model).is_file():
            return TTSHealth(False, f"Model file not found: {self.voice.model}")
        return TTSHealth(True)

    def synthesize(self, text: str) -> bytes:
        status = self.health()
        if not status.available:
            raise TTSUnavailableError(status.detail)
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "out.wav"
            command = [*self._command, "-m", self.voice.model]
            if self.voice.config:
                command += ["-c", self.voice.config]
            if self.voice.speaker is not None:
                command += ["-s", str(self.voice.speaker)]
            command += ["-f", str(out_path)]
            try:
                result = self._runner(
                    command, input=text.encode("utf-8"), capture_output=True, timeout=self.timeout
                )
            except FileNotFoundError as exc:
                raise TTSUnavailableError(f"Piper could not be started: {exc}") from exc
            except subprocess.TimeoutExpired as exc:
                raise TTSSynthesisError(f"Piper took longer than {self.timeout:.0f} s.") from exc
            if result.returncode != 0:
                tail = result.stderr.decode("utf-8", errors="replace").strip()[-400:]
                raise TTSSynthesisError(f"Piper exited with code {result.returncode}: {tail}")
            if not out_path.is_file() or out_path.stat().st_size == 0:
                raise TTSSynthesisError("Piper produced no audio file.")
            return out_path.read_bytes()
