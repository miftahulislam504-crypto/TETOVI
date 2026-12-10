"""The sound-effects layer of the mix (update plan v2, 12.7).

The timeline says which approved file plays when (`tracks.effects`). This turns that into one stereo 48 kHz WAV
as long as the video. Files from different sources are recorded at very different levels, so each file is first
brought to the same average level; the person's `effects_volume` and the ducking under speech are applied by the
mix, not here.
"""
import math
import re
import subprocess
from pathlib import Path
from typing import Callable, Dict, List, Optional

from app.render_engine.errors import RenderError
from app.render_engine.ffmpeg_run import run_ffmpeg

RATE = 48000
TARGET_MEAN_DB = -20.0     # every effect file is brought to this average level (dBFS)
PEAK_CEILING_DB = -3.0     # ... but never so far that its loudest moment passes this
MAX_GAIN_DB = 30.0
SILENT_BELOW_DB = -70.0    # a file whose loudest moment is under this has nothing to play
ONE_SHOT_FADE = 0.04


def file_levels(path: Path, *, ffmpeg: str = "ffmpeg") -> Dict[str, float]:
    """`{"mean": dBFS, "max": dBFS}` of a file, from FFmpeg's volumedetect."""
    try:
        result = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-i", str(path), "-af", "volumedetect",
                                 "-vn", "-f", "null", "-"], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RenderError(f"The sound effect '{path.name}' could not be measured: {exc}") from exc
    text = result.stderr.decode("utf-8", errors="replace")
    mean = re.search(r"mean_volume:\s*(-?[\d.]+|-inf) dB", text)
    peak = re.search(r"max_volume:\s*(-?[\d.]+|-inf) dB", text)
    if result.returncode != 0 or not mean or not peak:
        raise RenderError(f"The sound effect '{path.name}' could not be read as audio.")
    levels = {"mean": float(mean.group(1)), "max": float(peak.group(1))}
    # Digital silence is reported as about -91 dB, not as -inf, so a floor is checked as well.
    if not all(math.isfinite(v) for v in levels.values()) or levels["max"] < SILENT_BELOW_DB:
        raise RenderError(f"The sound effect '{path.name}' is silent.")
    return levels


def gain_for(levels: Dict[str, float]) -> float:
    """dB to apply so the file's average is TARGET_MEAN_DB, without its peak passing PEAK_CEILING_DB."""
    wanted = TARGET_MEAN_DB - levels["mean"]
    allowed = PEAK_CEILING_DB - levels["max"]
    return max(-MAX_GAIN_DB, min(MAX_GAIN_DB, wanted, allowed))


def build_effects_bed(clips: List[dict], total: float, out: Path, sfx_folder: Path, *, ffmpeg: str = "ffmpeg",
                      should_cancel: Optional[Callable[[], bool]] = None) -> Optional[Path]:
    """One WAV with every effect of `clips` at its time, or None when there are no clips."""
    if not clips:
        return None
    gains: Dict[str, float] = {}
    for name in sorted({c["file"] for c in clips}):
        gains[name] = gain_for(file_levels(sfx_folder / name, ffmpeg=ffmpeg))

    inputs: List[str] = []
    graph: List[str] = []
    labels: List[str] = []
    for index, clip in enumerate(clips):
        length = round(float(clip["end"]) - float(clip["start"]), 3)
        delay = int(round(float(clip["start"]) * 1000))
        if clip["mode"] == "loop":
            inputs += ["-stream_loop", "-1", "-i", str(sfx_folder / clip["file"])]
            fade = min(1.0, length / 3)
            shape = f"afade=t=in:d={fade:.3f},afade=t=out:st={max(0.0, length - fade):.3f}:d={fade:.3f}"
        else:
            inputs += ["-i", str(sfx_folder / clip["file"])]
            shape = f"afade=t=in:d={ONE_SHOT_FADE}"  # a short file ends by itself; a long one is cut below
        graph.append(f"[{index}:a]aresample={RATE},aformat=channel_layouts=stereo,atrim=0:{length:.3f},"
                     f"asetpts=PTS-STARTPTS,volume={gains[clip['file']]:.2f}dB,{shape},"
                     f"adelay={delay}|{delay}[e{index}]")
        labels.append(f"[e{index}]")
    graph.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest,"
                 f"apad=whole_dur={total:.3f},atrim=0:{total:.3f}[out]")
    run_ffmpeg([*inputs, "-filter_complex", ";".join(graph), "-map", "[out]", "-ar", str(RATE), "-ac", "2",
                "-c:a", "pcm_s16le", str(out)], ffmpeg=ffmpeg, should_cancel=should_cancel)
    return out
