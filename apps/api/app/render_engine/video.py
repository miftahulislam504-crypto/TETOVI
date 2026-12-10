"""Transition clips and the final encode."""
import json
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from app.render_engine.errors import RenderError
from app.render_engine.ffmpeg_run import run_ffmpeg
from app.render_engine.frames import INTERMEDIATE, Boundary, FramePlan, xfade_argument
from app.render_engine.quality import Quality

LANGUAGE_TAG = {"bn": "ben", "en": "eng"}


def render_transition(boundary: Boundary, plan: FramePlan, clips: Dict[str, Path], work: Path, *,
                      ffmpeg: str = "ffmpeg", should_cancel: Optional[Callable[[], bool]] = None) -> Path:
    """Blend the end of one scene into the start of the next. Both inputs are exactly as long as
    the transition, so it starts at once and fills them."""
    out = work / f"{boundary.clip}.mp4"
    seconds = boundary.frames / plan.fps
    graph = (f"[0:v][1:v]xfade={xfade_argument(boundary.kind)}:duration={seconds:.4f}:offset=0,"
             f"fps={plan.fps},format=yuv420p[v]")
    run_ffmpeg(["-i", str(clips[boundary.tail]), "-i", str(clips[boundary.head]), "-filter_complex", graph,
                "-map", "[v]", *INTERMEDIATE, "-r", str(plan.fps), "-frames:v", str(boundary.frames), "-an", str(out)],
               ffmpeg=ffmpeg, should_cancel=should_cancel)
    return out


def write_concat_list(plan: FramePlan, clips: Dict[str, Path], work: Path) -> Path:
    listing = work / "sequence.txt"
    listing.write_text("".join(f"file '{clips[name].name}'\n" for name in plan.sequence), encoding="utf-8")
    return listing


def encode_final(plan: FramePlan, clips: Dict[str, Path], work: Path, mix: Path, out: Path, *, quality: Quality,
                 total_seconds: float, fade_in: float, fade_out: float, language: str,
                 ass_name: Optional[str] = None, fonts_dir: Optional[str] = None, srt: Optional[Path] = None,
                 more_ass: Optional[List[str]] = None, ffmpeg: str = "ffmpeg", on_frame: Optional[Callable[[int], None]] = None,
                 should_cancel: Optional[Callable[[], bool]] = None) -> Path:
    """Join the clips, draw burned subtitles, fade in and out, add the audio and write the MP4.

    Runs inside `work` so that every path the filters see is a plain relative name; filter
    arguments treat ':' and '\\' specially, which would break drive letters on Windows.
    """
    listing = write_concat_list(plan, clips, work)
    filters: List[str] = []
    for name in ([ass_name] if ass_name else []) + list(more_ass or []):  # captions first, cards over them
        filters.append(f"ass=filename={name}" + (f":fontsdir={fonts_dir}" if fonts_dir else ""))
    filters.append(f"fade=t=in:st=0:d={fade_in:.3f}")
    filters.append(f"fade=t=out:st={max(total_seconds - fade_out, 0):.3f}:d={fade_out:.3f}")
    filters.append("format=yuv420p")
    inputs = ["-f", "concat", "-safe", "0", "-i", listing.name, "-i", mix.name]
    maps = ["-map", "0:v", "-map", "1:a"]
    subtitle_args: List[str] = []
    if srt is not None:
        shutil.copyfile(srt, work / "captions.srt")
        inputs += ["-i", "captions.srt"]
        maps += ["-map", "2:s"]
        subtitle_args = ["-c:s", "mov_text", "-metadata:s:s:0", f"language={LANGUAGE_TAG.get(language, 'und')}"]
    run_ffmpeg([*inputs, *maps, "-vf", ",".join(filters),
                "-c:v", "libx264", "-preset", quality.preset, "-crf", str(quality.crf), "-r", str(plan.fps),
                "-c:a", "aac", "-b:a", quality.audio_bitrate, "-ar", "48000", *subtitle_args,
                "-t", f"{total_seconds:.3f}", "-movflags", "+faststart", str(out)],
               ffmpeg=ffmpeg, cwd=work, on_frame=on_frame, should_cancel=should_cancel)
    return out


def _ffprobe(ffmpeg: str) -> Optional[str]:
    path = Path(ffmpeg)
    name = path.name.replace("ffmpeg", "ffprobe") if "ffmpeg" in path.name else "ffprobe"
    candidate = str(path.with_name(name)) if path.parent != Path(".") else name
    return shutil.which(candidate) or shutil.which("ffprobe")


def probe(video: Path, ffmpeg: str = "ffmpeg") -> Optional[dict]:
    """Facts about a finished file, or None when ffprobe is not installed."""
    tool = _ffprobe(ffmpeg)
    if tool is None:
        return None
    result = subprocess.run([tool, "-v", "error", "-count_frames", "-show_entries",
                             "stream=codec_type,codec_name,width,height,r_frame_rate,nb_read_frames,duration"
                             ":format=duration,size", "-of", "json", str(video)], capture_output=True, timeout=300)
    if result.returncode != 0:
        raise RenderError("The finished video cannot be read back: " + result.stderr.decode("utf-8", "replace")[-300:])
    data = json.loads(result.stdout.decode("utf-8"))
    streams = {s["codec_type"]: s for s in data.get("streams", [])}
    video_stream, audio_stream = streams.get("video"), streams.get("audio")
    if not video_stream or not audio_stream:
        raise RenderError("The finished video is missing its picture or its sound.")
    num, _, den = video_stream["r_frame_rate"].partition("/")
    return {
        "video_codec": video_stream["codec_name"], "audio_codec": audio_stream["codec_name"],
        "width": int(video_stream["width"]), "height": int(video_stream["height"]),
        "fps": float(num) / float(den or 1), "frames": int(video_stream.get("nb_read_frames", 0)),
        "duration": float(data["format"]["duration"]), "bytes": int(data["format"]["size"]),
    }


def storyboard_sheet(svgs: List[Path], columns: int, tile_size: Tuple[int, int], out: Path, work: Path, *,
                     ffmpeg: str = "ffmpeg") -> Path:
    """Contact sheet of one picture per scene (JPEG)."""
    rows = -(-len(svgs) // columns)
    run_ffmpeg(["-framerate", "1", "-i", str(work / "sheet" / "s%03d.svg"), "-vf",
                f"tile={columns}x{rows}:padding=10:margin=10:color=white", "-frames:v", "1", "-q:v", "3", str(out)],
               ffmpeg=ffmpeg)
    return out
