"""Render a package to an MP4. Reads the package folder and nothing else.

    python -m app.render_engine.cli PACKAGE_DIR OUT_DIR --quality preview
"""
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional

from app.render_engine import audio as audio_mod
from app.render_engine import synth
from app.render_engine.effects_bed import build_effects_bed
from app.render_engine.qa import check_video
from app.render_engine.captions import build_ass, build_cards_ass, timeline_srt
from app.render_engine.errors import RenderCancelled, RenderError
from app.render_engine.fonts import find_font, read_font
from app.render_engine.frames import plan_frames, render_pieces, scene_svg, load_assets
from app.render_engine.package import load_package
from app.render_engine.quality import get_quality, output_size
from app.render_engine.video import encode_final, probe, render_transition, storyboard_sheet

# Share of the progress bar each stage takes.
WEIGHTS = {"check": 0.01, "frames": 0.55, "transitions": 0.06, "audio": 0.10, "encode": 0.26, "finish": 0.02}
STAGES = list(WEIGHTS)

ProgressFn = Callable[[str, float], None]


@dataclass
class RenderResult:
    video: Path
    narration: Path
    captions: Path
    storyboard: Optional[Path]
    duration_seconds: float
    width: int
    height: int
    fps: int
    subtitles: str
    warnings: List[str] = field(default_factory=list)
    probe: Optional[dict] = None
    loudness: Optional[dict] = None  # what was measured on the finished mix (Phase 12 / R9)
    qa: Optional[dict] = None        # the automatic report on the finished file (Phase 13.7)


def check_ffmpeg(ffmpeg: str) -> None:
    """The encoders and the SVG decoder this renderer needs, or a message saying what to install."""
    try:
        encoders = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=30).stdout
        decoders = subprocess.run([ffmpeg, "-hide_banner", "-decoders"], capture_output=True, text=True, timeout=30).stdout
    except FileNotFoundError as exc:
        raise RenderError("ffmpeg was not found. Install FFmpeg or set FFMPEG_PATH.") from exc
    except subprocess.SubprocessError as exc:
        raise RenderError(f"ffmpeg did not answer: {exc}") from exc
    missing = []
    if "libx264" not in encoders:
        missing.append("the H.264 encoder (libx264)")
    if " aac " not in encoders:
        missing.append("the AAC encoder")
    if "svg" not in decoders.lower():
        missing.append("SVG support (librsvg)")
    if missing:
        raise RenderError("This FFmpeg build lacks " + ", ".join(missing) + ". Install a full FFmpeg build.")


class _Progress:
    def __init__(self, sink: Optional[ProgressFn]):
        self.sink = sink

    def report(self, stage: str, fraction: float) -> None:
        if self.sink is None:
            return
        before = sum(WEIGHTS[s] for s in STAGES[:STAGES.index(stage)])
        self.sink(stage, round(min(1.0, before + WEIGHTS[stage] * min(max(fraction, 0.0), 1.0)), 4))


def render_package(package_dir: Path, out_dir: Path, *, quality_id: str = "final", ffmpeg: str = "ffmpeg",
                   workers: Optional[int] = None, progress: Optional[ProgressFn] = None,
                   log: Callable[[str], None] = lambda message: None,
                   should_cancel: Optional[Callable[[], bool]] = None) -> RenderResult:
    should_cancel = should_cancel or (lambda: False)
    meter = _Progress(progress)
    quality = get_quality(quality_id)
    workers = workers or max(1, min(os.cpu_count() or 1, 4))
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "work"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir()
    warnings: List[str] = []

    try:
        meter.report("check", 0.0)
        check_ffmpeg(ffmpeg)
        package = load_package(package_dir)
        timeline, project = package.timeline, package.project
        width, height = output_size(project["aspect_ratio"], quality)
        total = float(timeline["duration_seconds"])
        plan = plan_frames(timeline, quality.fps)
        log(f"{len(timeline['scenes'])} scenes, {total:.1f} s, {width}x{height} at {quality.fps} fps ({quality.label})")
        meter.report("check", 1.0)

        # Narration is both a deliverable and the clock the mix is built on.
        narration = out_dir / "narration.wav"
        audio_mod.write_narration(package.root, timeline, narration)

        log(f"Drawing {plan.total_frames} frames on {workers} worker(s)")
        clips = render_pieces(package.root, timeline, package.scenes, plan, (width, height), work, ffmpeg=ffmpeg,
                              workers=workers, on_progress=lambda f: meter.report("frames", f), should_cancel=should_cancel)

        for number, boundary in enumerate(b for b in plan.boundaries if b.kind != "cut"):
            clips[boundary.clip] = render_transition(boundary, plan, clips, work, ffmpeg=ffmpeg, should_cancel=should_cancel)
            meter.report("transitions", (number + 1) / max(1, sum(1 for b in plan.boundaries if b.kind != "cut")))
        meter.report("transitions", 1.0)

        log("Making music, ambient sound and the final mix")
        tracks = timeline["tracks"]
        music_files = {c["file"]: package.root / "audio" / "music" / c["file"] for c in tracks["music"] if c["source"] == "file"}
        music = synth.build_bed(tracks["music"], total, work / "music.wav", work / "synth", kind="music", ffmpeg=ffmpeg,
                                music_files=music_files, should_cancel=should_cancel)
        meter.report("audio", 0.4)
        ambience = synth.build_bed(tracks["sfx"], total, work / "ambience.wav", work / "synth", kind="ambience",
                                   ffmpeg=ffmpeg, should_cancel=should_cancel)
        meter.report("audio", 0.6)
        effects = None
        if tracks.get("effects"):  # Phase 12.7: only when the setting is on and an approved file was found
            effects = build_effects_bed(tracks["effects"], total, work / "effects.wav", package.root / "audio" / "sfx",
                                        ffmpeg=ffmpeg, should_cancel=should_cancel)
        meter.report("audio", 0.7)
        loudness: dict = {}
        mix = audio_mod.mix_audio(narration, music, ambience, total, work / "mix.wav", timeline["settings"],
                                  ffmpeg=ffmpeg, should_cancel=should_cancel, effects=effects, report=loudness)
        if loudness.get("note"):
            warnings.append(loudness["note"])
        elif not loudness.get("within_target"):
            warnings.append(f"The mix measures {loudness.get('lufs')} LUFS and {loudness.get('true_peak_dbtp')} dBTP, "
                            f"outside the target of {audio_mod.TARGET_LUFS:g} LUFS and {audio_mod.TRUE_PEAK_LIMIT_DB:g} dBTP.")
        log(f"Mix loudness: {loudness.get('lufs')} LUFS, true peak {loudness.get('true_peak_dbtp')} dBTP "
            f"({loudness.get('attempts', 0)} pass(es))")
        meter.report("audio", 1.0)

        # Subtitles: a file for the export, and drawn into the picture when asked and possible.
        captions = out_dir / "captions.srt"
        captions.write_text(timeline_srt(tracks["subtitles"]), encoding="utf-8")
        mode = timeline["settings"]["subtitles"]
        ass_name = fonts_dir = None
        soft = None
        if mode in ("burned", "both") and tracks["subtitles"]:
            font = project.get("font")
            info = read_font(package.root / font["file"]) if font else None
            if info is None:
                warnings.append("No subtitle font was available, so subtitles are a separate track instead of being drawn into the picture.")
                mode = "soft"
            else:
                (work / "fonts").mkdir()
                shutil.copyfile(info.path, work / "fonts" / info.path.name)
                (work / "captions.ass").write_text(build_ass(tracks["subtitles"], width, height, info.family,
                                                                    bool(timeline["settings"].get("subtitle_highlight"))), encoding="utf-8")
                ass_name, fonts_dir = "captions.ass", "fonts"
        if mode in ("soft", "both") and tracks["subtitles"]:
            soft = captions
        card_files: List[str] = []
        if tracks.get("cards"):  # Phase 13: the title card and the closing card, through the same font
            font = project.get("font")
            info = read_font(package.root / font["file"]) if font else None
            if info is None:
                warnings.append("No font was available for the title or closing card, so they are not in the video.")
            else:
                (work / "fonts").mkdir(exist_ok=True)
                shutil.copyfile(info.path, work / "fonts" / info.path.name)
                (work / "cards.ass").write_text(build_cards_ass(tracks["cards"], width, height, info.family), encoding="utf-8")
                card_files, fonts_dir = ["cards.ass"], "fonts"
        for line in warnings:
            log("Warning: " + line)

        log("Encoding the video")
        video = out_dir / "video.mp4"
        encode_final(plan, clips, work, mix, video, quality=quality, total_seconds=total,
                     fade_in=timeline["fade_in_seconds"], fade_out=timeline["fade_out_seconds"],
                     language=project["language"], ass_name=ass_name, fonts_dir=fonts_dir, srt=soft,
                     more_ass=card_files, ffmpeg=ffmpeg,
                     on_frame=lambda n: meter.report("encode", n / max(plan.total_frames, 1)), should_cancel=should_cancel)

        facts = probe(video, ffmpeg)
        if facts is not None:
            if abs(facts["frames"] - plan.total_frames) > 1:
                raise RenderError(f"The video has {facts['frames']} frames but {plan.total_frames} were planned.")
            if abs(facts["duration"] - total) > 0.25:
                raise RenderError(f"The video is {facts['duration']:.2f} s long but the timeline is {total:.2f} s.")
            if (facts["width"], facts["height"]) != (width, height):
                raise RenderError("The video has the wrong picture size.")
        else:
            warnings.append("ffprobe is not installed, so the finished file was not checked.")

        log("Checking the finished video")
        qa = check_video(video, expected={"width": width, "height": height, "fps": quality.fps, "duration": total},
                         facts=facts, timeline=timeline, subtitles=mode, ffmpeg=ffmpeg)
        for item in qa["checks"]:
            log(f"Check {item['key']}: {item['status']}. {item['message']}")
            if item["status"] == "fail":
                warnings.append(f"Check {item['key']}: {item['message']}")

        sheet = _contact_sheet(package, quality, work, out_dir / "storyboard.jpg", ffmpeg)
        meter.report("finish", 1.0)
        return RenderResult(video=video, narration=narration, captions=captions, storyboard=sheet, duration_seconds=total,
                            width=width, height=height, fps=quality.fps, subtitles=mode, warnings=warnings, probe=facts,
                            loudness=loudness, qa=qa)
    except RenderCancelled:
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _contact_sheet(package, quality, work: Path, out: Path, ffmpeg: str) -> Optional[Path]:
    """One picture per scene, a third of the way in. A nice-to-have: a failure here never fails the render."""
    try:
        folder = work / "sheet"
        folder.mkdir()
        tile_w = 480
        canvas = package.project["canvas"]
        tile = (tile_w, int(round(tile_w * canvas["height"] / canvas["width"] / 2)) * 2)
        paths = []
        for index, scene in enumerate(package.scenes, start=1):
            ts = package.timeline["scenes"][index - 1]
            frame = int((ts["visual_start"] + (ts["visual_end"] - ts["visual_start"]) / 3) * 30)
            svg = scene_svg(scene, load_assets(package.root, scene["composition"]), ts, frame, 30, tile)
            path = folder / f"s{index:03d}.svg"
            path.write_text(svg, encoding="utf-8")
            paths.append(path)
        columns = 3 if canvas["width"] >= canvas["height"] else 4
        return storyboard_sheet(paths, columns, tile, out, work, ffmpeg=ffmpeg)
    except (RenderError, OSError):
        return None
