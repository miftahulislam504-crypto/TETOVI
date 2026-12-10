"""Frame planning and drawing.

The picture is cut into pieces that FFmpeg can join cheaply. A scene shows for longer than its
narration, because each transition is centred on the cut and both scenes are on screen
while it runs. So a scene yields up to three pieces:

    head   the part shared with the previous scene   (blended into a transition clip)
    body   the part that is only this scene          (used as it is)
    tail   the part shared with the next scene       (blended into a transition clip)

All boundaries are whole frame numbers computed from absolute times, so rounding never
accumulates and the picture stays in step with the narration.
"""
import mimetypes
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from app.render_engine.errors import PackageError, RenderCancelled
from app.render_engine.ffmpeg_run import run_ffmpeg
from app.visual_engine.rig import poses_for
from app.visual_engine.svg import render_frame

# Scenes are intermediate files, so they are kept close to lossless; the final pass compresses.
INTERMEDIATE = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p"]


@dataclass(frozen=True)
class Piece:
    name: str
    scene_index: int
    role: str      # head | body | tail
    first: int     # absolute frame numbers, last is exclusive
    last: int

    @property
    def frames(self) -> int:
        return self.last - self.first


@dataclass(frozen=True)
class Boundary:
    index: int           # between scene `index` and `index + 1`
    kind: str            # xfade effect name, or "cut"
    frames: int          # shared frames; 0 for a cut
    tail: Optional[str]  # piece names
    head: Optional[str]
    clip: str            # name of the blended clip


@dataclass
class FramePlan:
    fps: int
    total_frames: int
    pieces: List[Piece]
    boundaries: List[Boundary]
    sequence: List[str]  # clip names in playing order

    def piece(self, name: str) -> Piece:
        return next(p for p in self.pieces if p.name == name)


# xfade effect used for each transition type of the story
XFADE = {"fade": "fadeblack", "dissolve": "fade", "slide": "slideleft", "whip": "smoothleft", "zoom": "zoomthrough", "flash": "fadewhite"}


def zoom_through_expr(zoom: float = 0.6) -> str:
    """The xfade expression for a zoom-through (Phase 13.4): the picture leaving pushes in while the picture arriving
    starts pushed in and settles, with a cross-fade between them. FFmpeg's own `zoomin` passes through an almost
    white, flat frame in the middle (the automatic frame check flagged it), so this one is written out.
    `P` runs from 1 to 0 over the transition; a0/a1/a2 and b0/b1/b2 read a pixel of each plane of each picture."""
    za, zb = f"(1+{zoom}*(1-P))", f"(1+{zoom}*P)"

    def sample(source: str, z: str) -> str:
        x, y = f"clip(W/2+(X-W/2)/{z},0,W-1)", f"clip(H/2+(Y-H/2)/{z},0,H-1)"
        return f"if(eq(PLANE,0),{source}0({x},{y}),if(eq(PLANE,1),{source}1({x},{y}),{source}2({x},{y})))"

    return f"{sample('a', za)}*P+{sample('b', zb)}*(1-P)"


def xfade_argument(kind: str) -> str:
    """The `transition=...` part of an xfade filter for one of the values of XFADE."""
    if kind == "zoomthrough":
        return f"transition=custom:expr='{zoom_through_expr()}'"
    return f"transition={kind}"


def plan_frames(timeline: dict, fps: int) -> FramePlan:
    scenes = timeline["scenes"]
    total_frames = int(round(float(timeline["duration_seconds"]) * fps))
    overlaps: List[int] = []
    cuts: List[int] = []
    for scene in scenes[:-1]:
        overlaps.append(int(round(float(scene["transition_out"]["seconds"]) * fps)))
        cuts.append(int(round(float(scene["narration_end"]) * fps)))
    windows: List[Tuple[int, int]] = []
    for k in range(len(scenes)):
        first = 0 if k == 0 else cuts[k - 1] - overlaps[k - 1] // 2
        last = total_frames if k == len(scenes) - 1 else cuts[k] + (overlaps[k] + 1) // 2
        windows.append((first, last))

    pieces: List[Piece] = []
    boundaries: List[Boundary] = []
    sequence: List[str] = []
    for k, (first, last) in enumerate(windows):
        into = windows[k - 1][1] - first if k > 0 else 0
        out_of = last - windows[k + 1][0] if k < len(scenes) - 1 else 0
        if last - first - into - out_of <= 0:
            raise PackageError(f"{scenes[k]['id']} is too short for its transitions at {fps} frames per second.")
        if into > 0:
            pieces.append(Piece(f"s{k:03d}-head", k, "head", first, first + into))
        pieces.append(Piece(f"s{k:03d}-body", k, "body", first + into, last - out_of))
        if out_of > 0:
            pieces.append(Piece(f"s{k:03d}-tail", k, "tail", last - out_of, last))
        sequence.append(f"s{k:03d}-body")
        if k < len(scenes) - 1:
            kind = scenes[k]["transition_out"]["type"]
            if out_of > 0 and kind in XFADE:
                clip = f"x{k:03d}"
                boundaries.append(Boundary(k, XFADE[kind], out_of, f"s{k:03d}-tail", f"s{k + 1:03d}-head", clip))
                sequence.append(clip)
            else:
                boundaries.append(Boundary(k, "cut", 0, None, None, ""))
    return FramePlan(fps=fps, total_frames=total_frames, pieces=pieces, boundaries=boundaries, sequence=sequence)


def load_assets(package: Path, composition: dict) -> Dict[str, Tuple[str, bytes]]:
    """Uploaded images a scene uses, read from the package."""
    wanted = {composition["background"].get("asset_id")} | {c.get("asset_id") for c in composition["characters"]}
    assets: Dict[str, Tuple[str, bytes]] = {}
    for asset_id in filter(None, wanted):
        matches = sorted((package / "assets" / "uploads").glob(f"{asset_id}.*"))
        if not matches:
            raise PackageError(f"The image '{asset_id}' used by a scene is missing from the package.")
        mime = mimetypes.guess_type(matches[0].name)[0] or "application/octet-stream"
        assets[asset_id] = (mime, matches[0].read_bytes())
    return assets


def scene_svg(scene: dict, assets: dict, timeline_scene: dict, frame: int, fps: int, size: Tuple[int, int]) -> str:
    start, end = float(timeline_scene["visual_start"]), float(timeline_scene["visual_end"])
    t = frame / fps
    progress = 0.0 if end <= start else min(1.0, max(0.0, (t - start) / (end - start)))
    rig = None
    polish = scene.get("polish")  # Phase 13; a package without it is drawn as in Phase 12
    rig_plan = scene.get("rig")  # Phase 7; a package without it is drawn as in Phase 6
    if rig_plan and rig_plan.get("enabled"):
        rig = poses_for(scene["composition"], scene["composition"]["emotion"], rig_plan.get("lipsync", []),
                        video_time=t, scene_time=t - start, polish=polish, scene_seconds=end - start)
    return render_frame(scene["composition"], scene["motion"], assets, progress=progress,
                        idle_seconds=max(0.0, t - start), pixel_size=size, rig=rig,
                        polish=polish, video_time=t, scene_seconds=end - start)


def _encode_piece(piece: Piece, scene: dict, assets: dict, timeline_scene: dict, plan: FramePlan,
                  size: Tuple[int, int], work: Path, ffmpeg: str, on_frames: Callable[[str, int], None],
                  should_cancel: Callable[[], bool]) -> Path:
    folder = work / "frames" / piece.name
    folder.mkdir(parents=True, exist_ok=True)
    try:
        for number in range(piece.frames):
            if number % 25 == 0 and should_cancel():
                raise RenderCancelled("The render was stopped.")
            svg = scene_svg(scene, assets, timeline_scene, piece.first + number, plan.fps, size)
            (folder / f"f{number:06d}.svg").write_text(svg, encoding="utf-8")
        out = work / f"{piece.name}.mp4"
        run_ffmpeg(["-framerate", str(plan.fps), "-i", str(folder / "f%06d.svg"), *INTERMEDIATE,
                    "-r", str(plan.fps), "-an", str(out)],
                   ffmpeg=ffmpeg, on_frame=lambda n: on_frames(piece.name, n), should_cancel=should_cancel)
        on_frames(piece.name, piece.frames)
        return out
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def render_pieces(package: Path, timeline: dict, scenes: List[dict], plan: FramePlan, size: Tuple[int, int],
                  work: Path, *, ffmpeg: str = "ffmpeg", workers: int = 1,
                  on_progress: Optional[Callable[[float], None]] = None,
                  should_cancel: Optional[Callable[[], bool]] = None) -> Dict[str, Path]:
    """Draw and encode every piece. `scenes` are the package's scene files, in timeline order."""
    should_cancel = should_cancel or (lambda: False)
    total = sum(p.frames for p in plan.pieces)
    done: Dict[str, int] = {}
    lock = threading.Lock()

    def on_frames(name: str, count: int) -> None:
        with lock:
            done[name] = count
            if on_progress is not None:
                on_progress(min(1.0, sum(done.values()) / max(total, 1)))

    assets_by_scene = {k: load_assets(package, s["composition"]) for k, s in enumerate(scenes)}
    results: Dict[str, Path] = {}
    pool = ThreadPoolExecutor(max_workers=max(1, workers))
    try:
        futures = {
            pool.submit(_encode_piece, piece, scenes[piece.scene_index], assets_by_scene[piece.scene_index],
                        timeline["scenes"][piece.scene_index], plan, size, work, ffmpeg, on_frames, should_cancel): piece
            for piece in plan.pieces
        }
        for future in as_completed(futures):
            results[futures[future].name] = future.result()
    except BaseException:
        for future in futures:
            future.cancel()
        raise
    finally:
        pool.shutdown(wait=True)
    return results
