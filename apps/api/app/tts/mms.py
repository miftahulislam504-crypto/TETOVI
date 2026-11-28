"""Meta MMS-TTS adapter (VITS models through Hugging Face transformers).

The model loads on first use. The default loader needs the `transformers` and `torch`
packages and downloads the model once; set MMS_LOCAL_FILES_ONLY=1 to forbid downloads.
License note: the facebook/mms-tts-* checkpoints are CC-BY-NC 4.0 (non-commercial).
"""
import importlib.util
import io
import wave
from array import array
from typing import Callable, Optional, Sequence, Tuple

from app.tts.base import TTSHealth, TTSSynthesisError, TTSUnavailableError, VoiceSpec

# A speaker takes text and returns (float samples in -1..1, sample rate).
Speaker = Callable[[str], Tuple[Sequence[float], int]]
Loader = Callable[[str, bool], Speaker]


def _default_loader(model_id: str, local_files_only: bool) -> Speaker:
    try:
        import torch
        from transformers import AutoTokenizer, VitsModel
    except ImportError as exc:
        raise TTSUnavailableError(
            "MMS needs the 'torch' and 'transformers' packages (pip install torch transformers)."
        ) from exc
    try:
        tokenizer = AutoTokenizer.from_pretrained(model_id, local_files_only=local_files_only)
        model = VitsModel.from_pretrained(model_id, local_files_only=local_files_only)
    except Exception as exc:  # network, missing files, corrupt cache
        raise TTSUnavailableError(f"The MMS model '{model_id}' could not be loaded: {exc}") from exc
    model.eval()

    def speak(text: str):
        inputs = tokenizer(text, return_tensors="pt")
        with torch.no_grad():
            waveform = model(**inputs).waveform
        return waveform.squeeze().cpu().tolist(), int(model.config.sampling_rate)

    return speak


class MmsEngine:
    max_chars = 200

    def __init__(self, voice: VoiceSpec, *, local_files_only: bool = False,
                 loader: Optional[Loader] = None):
        self.voice = voice
        self._local_files_only = local_files_only
        self._loader = loader or _default_loader
        self._speaker: Optional[Speaker] = None

    def health(self) -> TTSHealth:
        if self._loader is _default_loader:
            for package in ("torch", "transformers"):
                if importlib.util.find_spec(package) is None:
                    return TTSHealth(False, f"The '{package}' package is not installed.")
            return TTSHealth(True, "The model loads on first use and is downloaded once if absent.")
        return TTSHealth(True)

    def synthesize(self, text: str) -> bytes:
        if self._speaker is None:
            self._speaker = self._loader(self.voice.model, self._local_files_only)
        try:
            samples, rate = self._speaker(text)
        except TTSUnavailableError:
            raise
        except Exception as exc:
            raise TTSSynthesisError(f"MMS failed on this text: {exc}") from exc
        if len(samples) == 0:
            raise TTSSynthesisError("MMS returned no audio.")
        pcm = array("h", (int(max(-1.0, min(1.0, float(x))) * 32767) for x in samples))
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(int(rate))
            out.writeframes(pcm.tobytes())
        return buffer.getvalue()
