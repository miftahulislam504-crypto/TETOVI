"""Automatic quality report on a finished video (update plan v2, 13.7; targets from the reference analysis, R1 and R9).

It looks at the file that was written, not at what was planned: its size and codecs, its length, the loudness and
true peak of its sound after encoding, how many frames actually change, a handful of frames (never all black, all
white or flat), and, when subtitles were meant to be drawn in, whether caption pixels are there.

The report never stops a render. A check that fails is a warning to read; a check that could not be done says
"skipped" and why, and is not counted as a pass.
"""
import re
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from app.render_engine import audio as audio_mod
from app.render_engine.captions import caption_layout

# The share of frames that must differ from the one before (the references move in 95 to 99% of their frames).
MOVING_TARGET = 0.90
# Mean difference of luma (0 to 255) between two frames, measured at a quarter of the size, above which a frame
# counts as moving. A still frame that went through the encoder differs by exactly 0; a blinking eye is above this.
MOVE_THRESHOLD = 0.003
SAMPLES = 8
MAX_CAPTION_CUES = 3
BRIGHT = 215            # grey level that caption letters (white, with a dark edge) reach
CAPTION_LOOK_WIDTH = 720  # frames are looked at no smaller than this: thin letters fade away when shrunk more


def _check(key: str, status: str, message: str, **values) -> dict:
    return {"key": key, "status": status, "ok": status == "pass", "message": message, **values}


def _stdout(args: List[str], timeout: int = 600) -> Optional[bytes]:
    try:
        done = subprocess.run(args, capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def _ffmpeg(ffmpeg: str, *args: str, timeout: int = 600):
    return subprocess.run([ffmpeg, "-hide_banner", "-nostdin", *args], capture_output=True, timeout=timeout)


# ---- moving frames --------------------------------------------------------------------------------------

def moving_frames(video: Path, *, ffmpeg: str = "ffmpeg", fps: float = 30.0) -> Optional[dict]:
    """`{ratio, frames, moving, longest_still_seconds}`, or None when the file could not be analysed."""
    try:
        done = _ffmpeg(ffmpeg, "-i", str(video), "-an", "-vf",
                       "scale=iw/4:-2,format=yuv420p,tblend=all_mode=difference,signalstats,"
                       "metadata=print:key=lavfi.signalstats.YAVG:file=-", "-f", "null", "-")
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    values = [float(v) for v in re.findall(r"lavfi\.signalstats\.YAVG=([\d.]+)", done.stdout.decode("utf-8", "replace"))]
    values = values[1:]  # the first frame has nothing before it to differ from
    if not values:
        return None
    moving = [v > MOVE_THRESHOLD for v in values]
    longest = run = 0
    for flag in moving:
        run = 0 if flag else run + 1
        longest = max(longest, run)
    return {"ratio": sum(moving) / len(moving), "frames": len(values), "moving": sum(moving),
            "longest_still_seconds": round(longest / fps, 2)}


# ---- sample frames ----------------------------------------------------------------------------------------

def _gray_frame(video: Path, at: float, width: int, ffmpeg: str):
    """(pixels, width, height) of one frame as 8-bit grey, or None."""
    probe = _ffmpeg(ffmpeg, "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", "-vf",
                    f"scale={width}:-2,format=gray", "-f", "rawvideo", "-")
    data = probe.stdout
    if probe.returncode != 0 or not data:
        return None
    # The height comes from the byte count and the width we asked for.
    height = len(data) // width
    return (data, width, height) if height > 0 and height * width == len(data) else None


def sample_frames(video: Path, duration: float, *, ffmpeg: str = "ffmpeg", count: int = SAMPLES) -> List[dict]:
    out = []
    for i in range(count):
        at = duration * (i + 0.5) / count
        frame = _gray_frame(video, at, 96, ffmpeg)
        if frame is None:
            out.append({"time": round(at, 2), "mean": None, "spread": None, "ok": False})
            continue
        data = frame[0]
        mean = sum(data) / len(data)
        spread = (sum((p - mean) ** 2 for p in data) / len(data)) ** 0.5
        out.append({"time": round(at, 2), "mean": round(mean, 1), "spread": round(spread, 1),
                    "ok": 8 < mean < 247 and spread > 3})
    return out


# ---- captions ---------------------------------------------------------------------------------------------

def _band_bright(frame, size: int, bottom: int, full_height: int) -> float:
    """Share of near-white pixels in the strip where a caption of `size` pixels stands, from the layout."""
    data, width, height = frame
    top = max(0.0, (full_height - bottom - 3.2 * size) / full_height)
    low = min(1.0, (full_height - bottom + 0.5 * size) / full_height)
    rows = data[int(top * height) * width:int(low * height) * width]
    return sum(1 for p in rows if p >= BRIGHT) / max(len(rows), 1)


def caption_pixels(video: Path, cues: List[dict], width: int, height: int, duration: float, *,
                   ffmpeg: str = "ffmpeg") -> Optional[dict]:
    """Are caption pixels in the picture while a cue is on? Compared with a moment with no cue when there is one;
    otherwise the strip just has to hold some near-white pixels. Returns `{seen, checked}` or None."""
    if not cues:
        return None
    size, bottom, _ = caption_layout(width, height)
    look = min(width, CAPTION_LOOK_WIDTH)
    scale = look / width
    size, bottom = size * scale, bottom * scale
    height = int(height * scale)
    chosen = [cues[int(i * (len(cues) - 1) / max(MAX_CAPTION_CUES - 1, 1))] for i in range(min(MAX_CAPTION_CUES, len(cues)))]
    spans = sorted((c["start"], c["end"]) for c in cues)
    quiet = None
    cursor = 0.0
    for start, end in spans + [(duration, duration)]:
        if start - cursor >= 0.4:
            quiet = cursor + (start - cursor) / 2
            break
        cursor = max(cursor, end)
    baseline = None
    if quiet is not None:
        frame = _gray_frame(video, quiet, look, ffmpeg)
        baseline = _band_bright(frame, size, bottom, height) if frame else None
    seen = checked = 0
    for cue in chosen:
        frame = _gray_frame(video, (cue["start"] + cue["end"]) / 2, look, ffmpeg)
        if frame is None:
            continue
        checked += 1
        bright = _band_bright(frame, size, bottom, height)
        if bright > (baseline + 0.002 if baseline is not None else 0.003):
            seen += 1
    return {"seen": seen, "checked": checked} if checked else None


# ---- the report ------------------------------------------------------------------------------------------

def check_video(video: Path, *, expected: Dict, facts: Optional[dict], timeline: dict, subtitles: str,
                ffmpeg: str = "ffmpeg") -> dict:
    """The QA report: `{passed, checks: [{key, status, ok, message, ...}]}`.

    `expected` holds `width`, `height`, `fps`, `duration`. `facts` is what `probe` read from the file (None when
    ffprobe is missing). `subtitles` is the mode the video was made with.
    """
    checks: List[dict] = []
    width, height, fps, duration = expected["width"], expected["height"], expected["fps"], expected["duration"]

    if facts is None:
        checks.append(_check("format", "skipped", "ffprobe is not installed, so the file was not read back."))
    else:
        problems = []
        if (facts["width"], facts["height"]) != (width, height):
            problems.append(f"size {facts['width']}x{facts['height']}, expected {width}x{height}")
        if abs(facts["fps"] - fps) > 0.01:
            problems.append(f"{facts['fps']:g} frames per second, expected {fps:g}")
        if facts["video_codec"] != "h264" or facts["audio_codec"] != "aac":
            problems.append(f"codecs {facts['video_codec']}/{facts['audio_codec']}, expected h264/aac")
        checks.append(_check("format", "fail" if problems else "pass",
                             "; ".join(problems) if problems else
                             f"{width}x{height}, {fps:g} fps, h264 and aac."))
        scenes = len(timeline.get("scenes", []))
        off = abs(facts["duration"] - duration)
        checks.append(_check("duration", "pass" if off <= 0.25 else "fail",
                             f"{facts['duration']:.2f} s for {scenes} scene(s); the timeline says {duration:.2f} s.",
                             seconds=round(facts["duration"], 2)))

    try:
        loud = audio_mod.measure_loudness(video, ffmpeg=ffmpeg)
        lufs, peak = audio_mod._num(loud.get("input_i")), audio_mod._num(loud.get("input_tp"))
    except Exception as exc:  # measuring is a check, not a render step: say it could not be done
        lufs = peak = None
        loud_error = str(exc)
    else:
        loud_error = ""
    if lufs is None or peak is None:
        checks.append(_check("loudness", "skipped", loud_error or "The sound of the finished file could not be measured."))
    else:
        ok = abs(lufs - audio_mod.TARGET_LUFS) <= audio_mod.LUFS_TOLERANCE and peak <= audio_mod.TRUE_PEAK_LIMIT_DB
        checks.append(_check("loudness", "pass" if ok else "fail",
                             f"{lufs:.1f} LUFS and {peak:.1f} dBTP measured on the finished file; the target is "
                             f"{audio_mod.TARGET_LUFS:g} LUFS (plus or minus {audio_mod.LUFS_TOLERANCE:g}) and at most "
                             f"{audio_mod.TRUE_PEAK_LIMIT_DB:g} dBTP.", lufs=lufs, true_peak_dbtp=peak))

    motion = moving_frames(video, ffmpeg=ffmpeg, fps=fps)
    if motion is None:
        checks.append(_check("motion", "skipped", "The frames could not be compared."))
    else:
        checks.append(_check("motion", "pass" if motion["ratio"] >= MOVING_TARGET else "fail",
                             f"{motion['ratio'] * 100:.0f}% of the frames move (at least {MOVING_TARGET * 100:.0f}% wanted); "
                             f"the longest still stretch is {motion['longest_still_seconds']:g} s.",
                             ratio=round(motion["ratio"], 4), longest_still_seconds=motion["longest_still_seconds"]))

    frames = sample_frames(video, duration, ffmpeg=ffmpeg)
    bad = [f["time"] for f in frames if not f["ok"]]
    checks.append(_check("frames", "fail" if bad else "pass",
                         f"Frame(s) at {', '.join(f'{t:g} s' for t in bad)} look empty (all dark, all bright or flat)."
                         if bad else f"{len(frames)} sample frames all show a picture."))

    if subtitles in ("burned", "both"):
        found = caption_pixels(video, timeline.get("tracks", {}).get("subtitles", []), width, height, duration,
                               ffmpeg=ffmpeg)
        if found is None:
            checks.append(_check("captions", "skipped", "There was no caption to look for, or its frame could not be read."))
        else:
            checks.append(_check("captions", "pass" if found["seen"] == found["checked"] else "fail",
                                 f"Caption pixels found in {found['seen']} of {found['checked']} sampled caption(s).",
                                 seen=found["seen"], checked=found["checked"]))
    else:
        checks.append(_check("captions", "skipped", "Subtitles are not drawn into the picture in this video."))

    return {"passed": all(c["status"] != "fail" for c in checks), "checks": checks}
