"""Command line: render a package folder to an MP4 without the web app.

    python -m app.render_engine.cli PACKAGE_DIR OUT_DIR [--quality preview|standard|final]
"""
import argparse
import sys
from pathlib import Path

from app.render_engine.errors import RenderError
from app.render_engine.package import validate_package
from app.render_engine.pipeline import render_package
from app.render_engine.quality import DEFAULT_QUALITY, QUALITIES


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Render a story-to-video render package to MP4.")
    parser.add_argument("package", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--quality", choices=sorted(QUALITIES), default=DEFAULT_QUALITY)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)

    problems = validate_package(args.package)
    if problems:
        print("The package is not valid:", *problems, sep="\n  - ", file=sys.stderr)
        return 2
    if args.validate_only:
        print("The package is valid.")
        return 0
    last = {"stage": ""}

    def progress(stage: str, fraction: float) -> None:
        if stage != last["stage"] or fraction >= 1.0:
            print(f"[{fraction * 100:5.1f}%] {stage}", flush=True)
            last["stage"] = stage

    try:
        result = render_package(args.package, args.out, quality_id=args.quality, ffmpeg=args.ffmpeg,
                                workers=args.workers, progress=progress, log=lambda m: print(m, flush=True))
    except RenderError as exc:
        print(f"Render failed: {exc}", file=sys.stderr)
        return 1
    print(f"Done: {result.video}  ({result.width}x{result.height}, {result.fps} fps, {result.duration_seconds:.1f} s)")
    for warning in result.warnings:
        print("Warning:", warning)
    return 0


if __name__ == "__main__":
    sys.exit(main())
