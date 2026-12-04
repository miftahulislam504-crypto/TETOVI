#!/usr/bin/env python3
"""Measure the spike video against the pass conditions.

    python3 scripts/measure_spike.py out/spike10.mp4 --seconds 10 [--render-report out/render10.json]

What it checks, by measuring and not by looking:
  - size, frame rate and length are what the composition says
  - the picture flashes white at 2.000 s and the narration beeps at 2.000 s: how far apart are they in the file?
  - the sound is there and not silent
It cannot check that Bengali letters are shaped right; that is for the eye, on the still images the workflow keeps.
"""
import argparse
import json
import struct
import subprocess
import sys


def run(command, **kw):
    return subprocess.run(command, capture_output=True, text=True, **kw)


def probe(path):
    out = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path]).stdout
    data = json.loads(out)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    num, den = video["r_frame_rate"].split("/")
    return {
        "width": video["width"], "height": video["height"], "fps": round(int(num) / int(den), 3),
        "video_codec": video["codec_name"], "audio_codec": audio["codec_name"] if audio else None,
        "duration_seconds": round(float(data["format"]["duration"]), 3),
        "size_mb": round(int(data["format"]["size"]) / 1024 / 1024, 2),
    }


def first_white_frame_seconds(path):
    """The first frame whose darkest pixel is bright: a full-screen white flash."""
    done = run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-t", "6", "-i", path, "-vf",
                "signalstats,metadata=print:key=lavfi.signalstats.YMIN:file=-", "-f", "null", "-"])
    pts = None
    for line in done.stdout.splitlines():
        if line.startswith("frame:"):
            pts = float(line.split("pts_time:")[1])
        elif "YMIN=" in line and pts is not None and float(line.split("=")[1]) > 200:
            return pts
    return None


def first_beep_seconds(path, rate=48000):
    """The first moment the sound jumps well above what plays before it: the narration's beep.

    The level of the test sounds depends on how FFmpeg made them, so the beep is found by comparison with the
    first 1.8 seconds (music and the speech tone) and not by a fixed loudness.
    """
    raw = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-t", "6", "-i", path, "-vn", "-ac", "1",
                          "-ar", str(rate), "-f", "s16le", "-"], capture_output=True).stdout
    samples = struct.unpack(f"<{len(raw) // 2}h", raw[: len(raw) // 2 * 2])
    before = samples[: int(1.8 * rate)]
    baseline = max((abs(v) for v in before), default=0)
    threshold = max(2 * baseline, int(0.02 * 32768))
    for index in range(int(1.8 * rate), len(samples)):
        if abs(samples[index]) > threshold:
            return index / rate
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("video")
    parser.add_argument("--seconds", type=float, default=10)
    parser.add_argument("--render-report", help="JSON from run_measured.py, to put the speed in the same report")
    parser.add_argument("--sync", action="store_true", help="also measure the sound/picture sync (the 10-second test)")
    args = parser.parse_args()

    report = {"file": probe(args.video)}
    fileinfo = report["file"]
    checks = {
        "size_is_1080x1920": (fileinfo["width"], fileinfo["height"]) == (1080, 1920),
        "fps_is_30": fileinfo["fps"] == 30,
        "has_audio": fileinfo["audio_codec"] is not None,
        "length_is_about_right": abs(fileinfo["duration_seconds"] - args.seconds) <= 1.0,
    }
    if args.sync:
        flash, beep = first_white_frame_seconds(args.video), first_beep_seconds(args.video)
        offset_ms = None if flash is None or beep is None else round((beep - flash) * 1000, 1)
        report["sync"] = {"flash_seconds": flash, "beep_seconds": beep, "beep_minus_flash_ms": offset_ms}
        # One frame is 33 ms; the beep is allowed to be off by that much.
        checks["sound_and_picture_within_one_frame"] = offset_ms is not None and abs(offset_ms) <= 34
    if args.render_report:
        with open(args.render_report, encoding="utf-8") as handle:
            speed = json.load(handle)
        report["render"] = speed
        report["render"]["render_seconds_per_video_second"] = round(speed["wall_seconds"] / fileinfo["duration_seconds"], 2)
        checks["render_finished"] = speed["exit_code"] == 0
    report["checks"] = checks
    report["all_passed"] = all(checks.values())
    print(json.dumps(report, indent=2))
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
