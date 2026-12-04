#!/usr/bin/env python3
"""Turn the measurement reports of a spike run into a short Markdown summary (for the GitHub Actions run page)."""
import json
import sys
from pathlib import Path

PASS_LIMIT_MINUTES = 30  # the proposed pass condition for a one-minute video on a GitHub runner


def load(path):
    file = Path(path)
    return json.loads(file.read_text(encoding="utf-8")) if file.is_file() else None


def line(name, ok, detail):
    return f"| {name} | {'pass' if ok else 'FAIL'} | {detail} |"


def main(out="out"):
    short, long_ = load(f"{out}/report10.json"), load(f"{out}/report_speed.json")
    rows = ["| Condition | Result | Measured |", "| --- | --- | --- |"]
    if short:
        sync = short.get("sync", {})
        rows.append(line("Format 1080x1920, 30 fps, with sound", all(short["checks"][k] for k in
                         ("size_is_1080x1920", "fps_is_30", "has_audio")),
                         f"{short['file']['width']}x{short['file']['height']}, {short['file']['fps']} fps, {short['file']['audio_codec']}"))
        rows.append(line("Sound and picture in sync (within one frame, 33 ms)", short["checks"].get("sound_and_picture_within_one_frame", False),
                         f"beep minus flash = {sync.get('beep_minus_flash_ms')} ms"))
        rows.append("| Bengali letters shaped right | look at the stills | see `still-*.png` in the artifact |")
    if long_:
        minutes = long_["render"]["wall_seconds"] / 60
        rows.append(line(f"One-minute video renders within {PASS_LIMIT_MINUTES} minutes", long_["checks"]["render_finished"] and minutes <= PASS_LIMIT_MINUTES,
                         f"{minutes:.1f} min for {long_['file']['duration_seconds']:.0f} s of video"))
    print("## Remotion spike\n")
    print("\n".join(rows))
    print("\n### Speed and memory\n")
    print("| Test | Video | Render time | Per video second | Peak memory | CPU cores |")
    print("| --- | --- | --- | --- | --- | --- |")
    for name, report in (("features", short), ("speed", long_)):
        if report:
            r = report["render"]
            print(f"| {name} | {report['file']['duration_seconds']:.1f} s | {r['wall_seconds']:.0f} s | "
                  f"{r['render_seconds_per_video_second']} s | {r['peak_memory_mb']} MB | {r['cpu_cores']} |")
    print("\nThe two conditions that are measured are in the table above; the Bengali check is for your eyes.")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
