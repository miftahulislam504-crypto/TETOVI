"""The narration track and the final mix.

The narration is built in Python from the scene WAV files the voice engine already wrote:
each scene is padded with silence to its timeline length and the scenes are joined. The mix
(narration, music, ambient sound) is one FFmpeg run with the music pulled down whenever
someone speaks.
"""
import json
import re
import subprocess
from pathlib import Path
from typing import Callable, Dict, List, Optional

from app.render_engine.errors import PackageError, RenderError
from app.render_engine.ffmpeg_run import run_ffmpeg
from app.timeline_engine.settings import ambience_gain_db, effects_gain_db, music_gain_db
from app.voice_engine.audio import TARGET_SAMPLE_RATE, AudioProcessingError, concat, wav_duration, write_atomic

MIX_RATE = 48000
# Phase 12 / R9: the finished mix is -14 LUFS (plus or minus 1) and no true peak passes -1 dBTP, the level
# that stays clean when YouTube or a phone re-encodes it. Measured on the file, not assumed (see `master`).
TARGET_LUFS = -14.0
LUFS_TOLERANCE = 1.0
TRUE_PEAK_LIMIT_DB = -1.0
# The video's sound is AAC, and encoding raises the true peak of a limited mix by up to about 0.8 to 1.3 dB (measured:
# a mix at -2.1 dBTP read -0.75 dBTP after AAC at 128 kb/s). So the mix is mastered 1.5 dB lower, and the
# promise above holds for the finished file, which the QA report measures again (render_engine/qa.py).
AAC_HEADROOM_DB = 1.5
MASTER_ATTEMPTS = 4


def build_narration(package: Path, timeline: dict) -> bytes:
    """All scenes in order, each exactly as long as the timeline says."""
    parts: List = []
    for scene in timeline["scenes"]:
        wanted = float(scene["duration"])
        if scene["audio"]:
            path = package / scene["audio"]
            try:
                wav = path.read_bytes()
                have = wav_duration(wav)
            except (OSError, AudioProcessingError) as exc:
                raise PackageError(f"The narration of {scene['id']} cannot be read: {exc}") from exc
            parts.append(wav)
            if wanted - have > 0:
                parts.append(wanted - have)
            elif have - wanted > 0.05:
                raise PackageError(f"The narration of {scene['id']} is longer than its place on the timeline.")
        else:
            parts.append(wanted)
    try:
        return concat(parts)
    except AudioProcessingError as exc:
        raise PackageError(f"The narration cannot be joined: {exc}") from exc


def write_narration(package: Path, timeline: dict, out: Path) -> float:
    wav = build_narration(package, timeline)
    write_atomic(out, wav)
    return wav_duration(wav)


def measure_loudness(path: Path, *, ffmpeg: str = "ffmpeg") -> Dict[str, str]:
    """EBU R128 measurements of a file (FFmpeg's loudnorm, analysis pass)."""
    try:
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-i", str(path), "-af",
             "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
            capture_output=True, timeout=600)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RenderError(f"The loudness of the mix could not be measured: {exc}") from exc
    text = result.stderr.decode("utf-8", errors="replace")
    match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", text, re.S)
    if result.returncode != 0 or not match:
        raise RenderError("The loudness of the mix could not be measured.")
    return json.loads(match.group(0))


def _num(value) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def master(raw: Path, out: Path, total: float, *, ffmpeg: str = "ffmpeg",
           should_cancel: Optional[Callable[[], bool]] = None) -> dict:
    """Bring `raw` to TARGET_LUFS with no true peak over TRUE_PEAK_LIMIT_DB - AAC_HEADROOM_DB and write it to `out`,
    so that the same sound, once encoded to AAC in the video, stays under TRUE_PEAK_LIMIT_DB.

    One constant gain, then a limiter that works on a 4x oversampled signal (so it sees the peaks between
    samples), then the result is measured. If the loudness or the peak is off, the gain and the ceiling are
    corrected by what was measured and the file is made again, up to MASTER_ATTEMPTS times. The report says
    what was measured on the file that was written: `within_target` is true only when that file is inside both limits.
    """
    first = measure_loudness(raw, ffmpeg=ffmpeg)
    measured = _num(first.get("input_i"))
    peak_limit = TRUE_PEAK_LIMIT_DB - AAC_HEADROOM_DB
    report = {"target_lufs": TARGET_LUFS, "tolerance_lu": LUFS_TOLERANCE, "true_peak_limit_dbtp": TRUE_PEAK_LIMIT_DB,
              "master_peak_limit_dbtp": peak_limit, "before_lufs": measured, "attempts": 0, "gain_db": 0.0, "lufs": None, "true_peak_dbtp": None,
              "within_target": False, "note": ""}
    tail = f"aresample={MIX_RATE},apad=whole_dur={total:.3f},atrim=0:{total:.3f}"
    if measured is None or measured <= -70:
        report["note"] = "The mix is silent, so its loudness cannot be set."
        run_ffmpeg(["-i", str(raw), "-af", tail, "-ar", str(MIX_RATE), "-ac", "2", "-c:a", "pcm_s16le", str(out)],
                   ffmpeg=ffmpeg, should_cancel=should_cancel)
        return report

    def write(gain: float, ceiling: float):
        limit = 10 ** (ceiling / 20.0)
        chain = (f"volume={gain:.2f}dB,aresample={MIX_RATE * 4},alimiter=limit={limit:.4f}:attack=3:release=60:"
                 f"level=disabled,{tail}")
        run_ffmpeg(["-i", str(raw), "-af", chain, "-ar", str(MIX_RATE), "-ac", "2", "-c:a", "pcm_s16le", str(out)],
                   ffmpeg=ffmpeg, should_cancel=should_cancel)
        result = measure_loudness(out, ffmpeg=ffmpeg)
        return _num(result.get("input_i")), _num(result.get("input_tp"))

    gain = max(-24.0, min(30.0, TARGET_LUFS - measured))
    ceiling = peak_limit - 0.1  # start just under the limit; the measurement corrects it
    tried = []  # (distance from the target, gain, ceiling)
    for attempt in range(1, MASTER_ATTEMPTS + 1):
        lufs, peak = write(gain, ceiling)
        report.update(attempts=attempt, gain_db=round(gain, 2), lufs=lufs, true_peak_dbtp=peak)
        if lufs is None or peak is None:
            report["note"] = "The finished mix could not be measured."
            return report
        loud_ok = abs(lufs - TARGET_LUFS) <= LUFS_TOLERANCE
        peak_ok = peak <= peak_limit
        if loud_ok and peak_ok:
            report["within_target"] = True
            return report
        tried.append((abs(lufs - TARGET_LUFS) + max(0.0, peak - peak_limit) * 4, gain, ceiling))
        last = (gain, ceiling)
        if not peak_ok:
            ceiling -= (peak - peak_limit) + 0.2
        if not loud_ok:
            gain += TARGET_LUFS - lufs
        gain = max(-24.0, min(30.0, gain))
        if abs(gain - last[0]) < 0.01 and abs(ceiling - last[1]) < 0.01:
            break  # the correction is already at its limit: another pass would make the same file
    # It did not settle: keep the closest attempt (written again if it was not the last), and say so plainly.
    _, best_gain, best_ceiling = min(tried)
    if (best_gain, best_ceiling) != last:
        lufs, peak = write(best_gain, best_ceiling)
        report.update(gain_db=round(best_gain, 2), lufs=lufs, true_peak_dbtp=peak)
    report["note"] = ("The loudness could not be brought inside the target (the sound is too quiet to raise "
                      "enough, or too peaky for the true-peak limit); the closest result was kept.")
    return report


def mix_audio(narration: Path, music: Optional[Path], ambience: Optional[Path], total: float, out: Path,
              settings: dict, *, ffmpeg: str = "ffmpeg", should_cancel: Optional[Callable[[], bool]] = None,
              effects: Optional[Path] = None, report: Optional[dict] = None) -> Path:
    """Narration at the front, music under it (ducked while speaking), ambient sound beneath and sound effects
    on top of those (ducked a little under speech), levelled to TARGET_LUFS by `master`. The result is stereo,
    48 kHz, exactly `total` seconds. When `report` is a dict it receives what `master` measured.
    """
    inputs = ["-i", str(narration)]
    outputs = 3 if effects is not None else 2
    splits = "".join(f"[{name}]" for name in (["voice", "key"] + (["fxkey"] if effects is not None else [])))
    graph = [f"[0:a]aresample={MIX_RATE},aformat=channel_layouts=stereo,apad=whole_dur={total:.3f},"
             f"atrim=0:{total:.3f},asplit={outputs}{splits}"]
    mixed = ["[voice]"]
    index = 1
    if music is not None:
        inputs += ["-i", str(music)]
        graph.append(f"[{index}:a]volume={music_gain_db(settings['music_volume']):.2f}dB[mraw];"
                     "[mraw][key]sidechaincompress=threshold=0.02:ratio=3:attack=40:release=700:makeup=1[music]")
        mixed.append("[music]")
        index += 1
    else:
        graph.append("[key]anullsink")
    if ambience is not None:
        inputs += ["-i", str(ambience)]
        graph.append(f"[{index}:a]volume={ambience_gain_db(settings['ambience_volume']):.2f}dB[amb]")
        mixed.append("[amb]")
        index += 1
    if effects is not None:
        inputs += ["-i", str(effects)]
        graph.append(f"[{index}:a]volume={effects_gain_db(settings.get('effects_volume', 0.5)):.2f}dB[fraw];"
                     "[fraw][fxkey]sidechaincompress=threshold=0.02:ratio=2:attack=30:release=400:makeup=1[fx]")
        mixed.append("[fx]")
    graph.append(f"{''.join(mixed)}amix=inputs={len(mixed)}:normalize=0:duration=longest,"
                 f"apad=whole_dur={total:.3f},atrim=0:{total:.3f}[out]")
    raw = out.with_name(out.stem + "-raw.wav")
    run_ffmpeg([*inputs, "-filter_complex", ";".join(graph), "-map", "[out]", "-ar", str(MIX_RATE), "-ac", "2",
                "-c:a", "pcm_s16le", str(raw)], ffmpeg=ffmpeg, should_cancel=should_cancel)
    result = master(raw, out, total, ffmpeg=ffmpeg, should_cancel=should_cancel)
    if report is not None:
        report.update(result)
    raw.unlink(missing_ok=True)
    return out
