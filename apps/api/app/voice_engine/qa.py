"""Audio check for one spoken line (Phase 12.4).

A voice can fail without raising an error: it repeats a word until the text ends, mumbles, drops half a
sentence or clips. These show as numbers: how many letters per second were spoken, how much of the
line is silence, how loud the peak is. The check compares them with limits. The limits are first
estimates (marked below) and are meant to be tuned on real voices.

`fail` means the line is probably unusable; `warn` means look at it. Neither stops anything: the
line stays playable and the user decides. A `fail` is regenerated once automatically (for a voice that
costs no credits) and is then shown red.
"""
import statistics
import unicodedata
from array import array
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from app.voice_engine.audio import TARGET_SAMPLE_RATE, _read_target_frames

OK, WARN, FAIL = "ok", "warn", "fail"

# --- limits: first estimates, not measured on a real voice yet -------------------------------------
RATE_TOLERANCE = 0.35          # letters per second may differ from the voice's normal by this much (plan: ±35%)
DEFAULT_RATE = {"bn": 13.0, "en": 12.5}  # letters per second at normal speed: a guess from ordinary speech
MIN_SAMPLES_FOR_BASELINE = 4   # lines of the same voice needed before their own pace is the yardstick
SILENCE_WARN, SILENCE_FAIL = 0.35, 0.55  # share of the spoken time that is silent
CLIP_WARN, CLIP_FAIL = 0.0002, 0.002     # share of samples at full scale
PEAK_QUIET_FAIL_DBFS = -40.0   # a line whose loudest moment is quieter than this is effectively silent
MIN_SPEECH_SECONDS = 0.15
_WINDOW = 0.02                 # seconds per window when looking for silence
_SILENT_LEVEL = 0.003          # a window whose loudest sample is below this share of full scale is silent
_FULL_SCALE = 32767


@dataclass(frozen=True)
class Issue:
    code: str
    level: str  # "warn" | "fail"
    message: str


@dataclass(frozen=True)
class QAResult:
    status: str  # ok | warn | fail
    issues: List[Issue] = field(default_factory=list)
    metrics: Dict[str, Optional[float]] = field(default_factory=dict)
    basis: str = "default"  # where the expected pace came from: voice | learned | default

    def to_dict(self) -> dict:
        return {"status": self.status, "basis": self.basis, "metrics": self.metrics,
                "issues": [{"code": i.code, "level": i.level, "message": i.message} for i in self.issues]}


def count_letters(text: str) -> int:
    """Letters, digits and Bengali vowel signs: what a voice actually pronounces."""
    return sum(1 for ch in text if unicodedata.category(ch)[0] in "LMN")


def _dbfs(level: float) -> float:
    import math
    return -120.0 if level <= 0 else round(20 * math.log10(level / _FULL_SCALE), 1)


def measure(wav: bytes) -> Dict[str, float]:
    """Peak, RMS of the louder windows, share of clipped samples, and silent seconds of a target-format WAV."""
    samples = array("h")
    samples.frombytes(_read_target_frames(wav))
    total = len(samples)
    if total == 0:
        return {"peak_dbfs": -120.0, "rms_dbfs": -120.0, "clipped_ratio": 0.0, "silent_seconds": 0.0}
    peak = max(max(samples), -min(samples))
    clipped = sum(1 for s in samples if s >= _FULL_SCALE or s <= -_FULL_SCALE)
    window = max(1, int(TARGET_SAMPLE_RATE * _WINDOW))
    silent_windows, loud_sum, loud_count = 0, 0.0, 0
    limit = _SILENT_LEVEL * _FULL_SCALE
    for start in range(0, total, window):
        part = samples[start:start + window]
        if max(max(part), -min(part)) < limit:
            silent_windows += 1
        else:
            loud_sum += sum(s * s for s in part)
            loud_count += len(part)
    rms = (loud_sum / loud_count) ** 0.5 if loud_count else 0.0
    return {"peak_dbfs": _dbfs(peak), "rms_dbfs": _dbfs(rms), "clipped_ratio": clipped / total,
            "silent_seconds": silent_windows * _WINDOW}


def expected_rate(language: str, voice_rate: Optional[float], learned: List[float]) -> "tuple[float, str]":
    """(letters per second at normal speed, where the number came from)."""
    if voice_rate:
        return float(voice_rate), "voice"
    if len(learned) >= MIN_SAMPLES_FOR_BASELINE:
        return float(statistics.median(learned)), "learned"
    return DEFAULT_RATE.get(language, DEFAULT_RATE["bn"]), "default"


def check_line(wav: bytes, *, spoken_text: str, speech_seconds: float, gap_seconds: float, speed: float,
               language: str, voice_rate: Optional[float] = None, learned: Optional[List[float]] = None,
               unknown_english: Optional[List[str]] = None, digits_left: Optional[List[str]] = None) -> QAResult:
    base, basis = expected_rate(language, voice_rate, learned or [])
    letters = count_letters(spoken_text)
    issues: List[Issue] = []
    measured = measure(wav)
    metrics: Dict[str, Optional[float]] = {
        "letters": float(letters), "speech_seconds": round(speech_seconds, 3),
        "peak_dbfs": measured["peak_dbfs"], "rms_dbfs": measured["rms_dbfs"],
        "clipped_ratio": round(measured["clipped_ratio"], 5),
    }

    if speech_seconds < MIN_SPEECH_SECONDS:
        issues.append(Issue("too_short", FAIL, "The audio is almost empty."))
    if measured["peak_dbfs"] < PEAK_QUIET_FAIL_DBFS:
        issues.append(Issue("silent", FAIL, f"The audio is nearly silent (peak {measured['peak_dbfs']} dBFS)."))

    metrics["letters_per_second"] = metrics["expected_letters_per_second"] = metrics["pace_ratio"] = None
    if speech_seconds >= MIN_SPEECH_SECONDS and letters > 0:
        rate = letters / speech_seconds
        expected = base * speed
        ratio = rate / expected if expected else 1.0
        metrics.update(letters_per_second=round(rate, 2), expected_letters_per_second=round(expected, 2),
                       pace_ratio=round(ratio, 2), normalized_rate=round(rate / speed, 3) if speed else None)
        if ratio < 1 - RATE_TOLERANCE:
            level = FAIL if basis != "default" else WARN
            issues.append(Issue("too_slow", level, f"The line is {round((1 / ratio - 1) * 100)}% longer than this voice "
                                "normally takes for this text: it may repeat or stall."))
        elif ratio > 1 + RATE_TOLERANCE:
            level = FAIL if basis != "default" else WARN
            issues.append(Issue("too_fast", level, f"The line is {round((1 - 1 / ratio) * 100)}% shorter than this voice "
                                "normally takes for this text: words may be cut."))

    silent = max(0.0, measured["silent_seconds"] - gap_seconds)
    share = silent / speech_seconds if speech_seconds > 0 else 0.0
    metrics["silence_ratio"] = round(min(share, 1.0), 3)
    if share >= SILENCE_FAIL:
        issues.append(Issue("silence", FAIL, f"{round(share * 100)}% of the line is silence."))
    elif share >= SILENCE_WARN:
        issues.append(Issue("silence", WARN, f"{round(share * 100)}% of the line is silence."))

    clipped = measured["clipped_ratio"]
    if clipped >= CLIP_FAIL:
        issues.append(Issue("clipping", FAIL, "The sound is distorted (it hits the loudest level)."))
    elif clipped >= CLIP_WARN:
        issues.append(Issue("clipping", WARN, "A few samples hit the loudest level."))

    if unknown_english:
        shown = ", ".join(unknown_english[:5])
        issues.append(Issue("unknown_english", WARN, f"No pronunciation is set for: {shown}. Add it under Pronunciation "
                            "or the voice may say it wrongly."))
    if digits_left:
        issues.append(Issue("digits_left", WARN, f"These numbers could not be turned into words: {', '.join(digits_left[:5])}. "
                            "Write them out in words."))

    status = FAIL if any(i.level == FAIL for i in issues) else WARN if issues else OK
    return QAResult(status=status, issues=issues, metrics=metrics, basis=basis)


def summarize(results: List[Optional[dict]]) -> Dict[str, int]:
    """Counts of ok / warn / fail / unchecked over stored results (None = no check yet)."""
    counts = {OK: 0, WARN: 0, FAIL: 0, "unchecked": 0}
    for item in results:
        counts[item["status"] if item and item.get("status") in counts else "unchecked"] += 1
    return counts
