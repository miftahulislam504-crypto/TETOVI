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
from app.timeline_engine.settings import ambience_gain_db, music_gain_db
from app.voice_engine.audio import TARGET_SAMPLE_RATE, AudioProcessingError, concat, wav_duration, write_atomic

MIX_RATE = 48000
TARGET_LUFS = -16.0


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


def mix_audio(narration: Path, music: Optional[Path], ambience: Optional[Path], total: float, out: Path,
              settings: dict, *, ffmpeg: str = "ffmpeg", should_cancel: Optional[Callable[[], bool]] = None) -> Path:
    """Narration at the front, music under it (ducked while speaking), ambient sound beneath,
    levelled to about -16 LUFS. The result is stereo, 48 kHz, exactly `total` seconds.

    Loudness is fixed in two passes: measure the whole mix, then apply one constant gain.
    """
    inputs = ["-i", str(narration)]
    graph = [f"[0:a]aresample={MIX_RATE},aformat=channel_layouts=stereo,apad=whole_dur={total:.3f},"
             f"atrim=0:{total:.3f},asplit=2[voice][key]"]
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
    graph.append(f"{''.join(mixed)}amix=inputs={len(mixed)}:normalize=0:duration=longest,"
                 f"apad=whole_dur={total:.3f},atrim=0:{total:.3f}[out]")
    raw = out.with_name(out.stem + "-raw.wav")
    run_ffmpeg([*inputs, "-filter_complex", ";".join(graph), "-map", "[out]", "-ar", str(MIX_RATE), "-ac", "2",
                "-c:a", "pcm_s16le", str(raw)], ffmpeg=ffmpeg, should_cancel=should_cancel)
    measured = float(measure_loudness(raw, ffmpeg=ffmpeg)["input_i"])
    gain = max(-12.0, min(24.0, TARGET_LUFS - measured)) if measured > -70 else 0.0
    # A plain gain, then a limiter for the odd peak. FFmpeg's own loudnorm switches to following the
    # loudness moment by moment whenever the loudness range is wide, which is always true here.
    norm = (f"volume={gain:.2f}dB,alimiter=limit=0.89:level=disabled,"
            f"aresample={MIX_RATE},apad=whole_dur={total:.3f},atrim=0:{total:.3f}")
    run_ffmpeg(["-i", str(raw), "-af", norm, "-ar", str(MIX_RATE), "-ac", "2", "-c:a", "pcm_s16le", str(out)],
               ffmpeg=ffmpeg, should_cancel=should_cancel)
    raw.unlink(missing_ok=True)
    return out
