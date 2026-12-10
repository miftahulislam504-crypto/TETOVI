"""Visual work for one project: compose, render, store, report state, manage uploads.

Framework-free: the router maps the exceptions below to HTTP status codes. A scene's frame
is derived from the storyboard every time, so "outdated" is found by comparing hashes,
exactly as the voice engine does for audio.
"""
import hashlib
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.repositories import visuals as repo
from app.visual_engine.assets import EXTENSIONS, KINDS, MAX_ASSET_BYTES, sniff_image
from app.visual_engine.composer import compose_scene, composition_hash, validate_overrides
from app.visual_engine.library import BACKGROUNDS, PROPS, catalog
from app.visual_engine.motion import plan_motion
from app.visual_engine.registry import kit_summary
from app.visual_engine.scene_graph import build_scene_graph
from app.story_engine.vocab import load_vocabulary
from app.visual_engine.raster import FrameRasterizer, RasterError
from app.visual_engine.svg import Assets, render_frame
from app.voice_engine.audio import write_atomic

PREVIEW_MIN_SECONDS, PREVIEW_MAX_SECONDS = 4.0, 10.0


class VisualError(Exception):
    """Base class for problems the caller can fix."""


class VisualNotReadyError(VisualError):
    """The project has no storyboard yet (HTTP 409)."""


class SceneNotFoundError(VisualError):
    """No such scene in the current storyboard (HTTP 404)."""


class AssetNotFoundError(VisualError):
    """No such uploaded image (HTTP 404)."""


class AssetError(VisualError):
    """The upload is not acceptable (HTTP 422)."""


def remove_project_frames(frames_dir: Path, project_id: str) -> None:
    shutil.rmtree(Path(frames_dir) / project_id, ignore_errors=True)


class VisualService:
    def __init__(self, conn, frames_dir: Path, rasterizer: FrameRasterizer):
        self.conn = conn
        self.frames_dir = Path(frames_dir)
        self.rasterizer = rasterizer

    # ---- paths -------------------------------------------------------------------------

    def _project_dir(self, project_id: str) -> Path:
        return self.frames_dir / project_id

    def svg_path(self, project_id: str, scene_id: str) -> Path:
        return self._project_dir(project_id) / "scenes" / f"{scene_id}.svg"

    def png_path(self, project_id: str, scene_id: str) -> Path:
        return self._project_dir(project_id) / "scenes" / f"{scene_id}.png"

    def _asset_path(self, project_id: str, asset_id: str, mime: str) -> Path:
        return self._project_dir(project_id) / "assets" / f"{asset_id}.{EXTENSIONS[mime]}"

    # ---- composing ---------------------------------------------------------------------

    @staticmethod
    def _storyboard(project: dict) -> dict:
        if project["storyboard"] is None:
            raise VisualNotReadyError("Generate a storyboard before creating visuals.")
        return project["storyboard"]

    @staticmethod
    def _scene(storyboard: dict, scene_id: str) -> Tuple[dict, Optional[dict]]:
        scenes = storyboard["scenes"]
        for index, scene in enumerate(scenes):
            if scene["id"] == scene_id:
                return scene, (scenes[index - 1] if index > 0 else None)
        raise SceneNotFoundError(f"Scene '{scene_id}' does not exist.")

    def _build(self, project: dict, scene: dict, previous: Optional[dict], rows: Dict[str, dict],
               assets: List[dict]) -> dict:
        storyboard = project["storyboard"]
        kinds = {a["id"]: a["kind"] for a in assets}
        digests = {a["id"]: a["sha256"] for a in assets}
        overrides = (rows.get(scene["id"]) or {}).get("overrides", {})
        composition = compose_scene(storyboard, scene, project["aspect_ratio"], overrides, kinds)
        canvas = composition["canvas"]
        motion = plan_motion(scene, previous, canvas["width"], canvas["height"])
        return {"composition": composition, "motion": motion, "overrides": overrides,
                "hash": composition_hash(composition, motion, digests)}

    def _load_assets(self, project_id: str, composition: dict) -> Assets:
        wanted = {composition["background"].get("asset_id")} | {c.get("asset_id") for c in composition["characters"]}
        loaded: Assets = {}
        for asset_id in filter(None, wanted):
            row = repo.get_asset(self.conn, project_id, asset_id)
            if row and Path(row["path"]).is_file():
                loaded[asset_id] = (row["mime"], Path(row["path"]).read_bytes())
        return loaded

    # ---- state -------------------------------------------------------------------------

    def _status(self, project_id: str, scene_id: str, built: dict, row: Optional[dict]) -> str:
        if row is None or row["status"] == "pending":
            return "pending"
        if row["status"] == "failed":
            return "failed"
        if not row["svg_path"] or not Path(row["svg_path"]).is_file():
            return "pending"
        return "ready" if row["visual_hash"] == built["hash"] else "stale"

    def state(self, project: dict) -> dict:
        storyboard = self._storyboard(project)
        project_id = project["id"]
        rows, assets = repo.get_rows(self.conn, project_id), repo.list_assets(self.conn, project_id)
        scenes, previous, profiles = [], None, {}
        for scene in storyboard["scenes"]:
            built = self._build(project, scene, previous, rows, assets)
            row, composition, motion = rows.get(scene["id"]), built["composition"], built["motion"]
            status = self._status(project_id, scene["id"], built, row)
            background = composition["background"]
            for person in composition["characters"]:
                profiles.setdefault(person["id"], person["profile"])
            scenes.append({
                "scene_id": scene["id"], "title": scene["title"], "status": status,
                "error": row["error"] if row and status == "failed" else None,
                "version": built["hash"], "template": composition["template"],
                "background": {"id": background["id"], "source": background["source"], "asset_id": background["asset_id"],
                               "label": ("Uploaded image" if background["id"] == "custom"
                                         else BACKGROUNDS.get(background["id"], "No picture yet"))},
                "props": [{"id": p["id"], "label": PROPS[p["id"]]} for p in composition["props"]],
                "weather": composition["weather"],
                "characters": [{"id": p["id"], "name": p["name"], "expression": p["expression"], "pose": p["pose"],
                                "facing": p["facing"], "asset_id": p["asset_id"]} for p in composition["characters"]],
                "camera": motion["camera"]["move"], "duration_seconds": motion["duration_seconds"],
                "transition_in": motion["transition_in"], "transition_out": motion["transition_out"],
                "overrides": built["overrides"], "warnings": composition["warnings"],
                "has_png": status == "ready" and bool(row["png_path"]) and Path(row["png_path"]).is_file(),
                "coverage": self.coverage_of(composition),
            })
            previous = scene
        characters = [{"id": c["id"], "name": c["name"], "profile": profiles[c["id"]]}
                      for c in storyboard["characters"] if c["id"] in profiles]
        return {
            "ready": all(s["status"] == "ready" for s in scenes),
            "png_available": self.rasterizer.available(),
            "catalog": catalog(),
            "characters": characters,
            "assets": [self._asset_out(a) for a in assets],
            "scenes": scenes,
            "coverage": self.coverage_summary(scenes),
        }

    @staticmethod
    def coverage_of(composition: dict) -> dict:
        """The resolver's report for one scene, flattened for the editor: every decision, with its colour."""
        report = composition["resolution"]
        items = [report["location"]] + list(report["props"])
        if report["metaphor"]:
            items.append(report["metaphor"])
        for cid, pair in report["characters"].items():
            items += [{**pair["pose"], "character_id": cid}, {**pair["expression"], "character_id": cid}]
        summary = report["summary"]
        return {"status": summary["status"], "green": summary["green"], "yellow": summary["yellow"], "red": summary["red"],
                "v2": report["v2"], "items": items}

    @staticmethod
    def coverage_summary(scenes: List[dict]) -> dict:
        counts = {"ok": 0, "review": 0, "unresolved": 0}
        for scene in scenes:
            counts[scene["coverage"]["status"]] += 1
        return {"scenes": len(scenes), "green": counts["ok"], "yellow": counts["review"], "red": counts["unresolved"],
                "kit": kit_summary(load_vocabulary())}

    def scene_graphs(self, project: dict) -> List[dict]:
        """The Scene Graph of every scene (see schemas/scene_graph.py)."""
        storyboard = self._storyboard(project)
        rows, assets = repo.get_rows(self.conn, project["id"]), repo.list_assets(self.conn, project["id"])
        graphs, previous = [], None
        for order, scene in enumerate(storyboard["scenes"], start=1):
            built = self._build(project, scene, previous, rows, assets)
            graphs.append(build_scene_graph(scene, built["composition"], order))
            previous = scene
        return graphs

    @staticmethod
    def _asset_out(row: dict) -> dict:
        return {"id": row["id"], "kind": row["kind"], "filename": row["filename"], "mime": row["mime"],
                "bytes": row["bytes"], "version": row["sha256"][:12]}

    # ---- single scene ------------------------------------------------------------------

    def _built_scene(self, project: dict, scene_id: str) -> Tuple[dict, dict, List[dict]]:
        storyboard = self._storyboard(project)
        scene, previous = self._scene(storyboard, scene_id)
        rows, assets = repo.get_rows(self.conn, project["id"]), repo.list_assets(self.conn, project["id"])
        return self._build(project, scene, previous, rows, assets), scene, assets

    def composition(self, project: dict, scene_id: str) -> dict:
        built, _scene, _assets = self._built_scene(project, scene_id)
        return {"composition": built["composition"], "motion": built["motion"], "version": built["hash"]}

    def frame_svg(self, project: dict, scene_id: str, *, progress: float = 0.0, animated: bool = False) -> str:
        """The scene as it is now (never stale), at a point in its camera move or looping."""
        built, _scene, _assets = self._built_scene(project, scene_id)
        assets = self._load_assets(project["id"], built["composition"])
        seconds = min(max(built["motion"]["duration_seconds"], PREVIEW_MIN_SECONDS), PREVIEW_MAX_SECONDS)
        return render_frame(built["composition"], built["motion"], assets, progress=progress,
                            animated=animated, loop_seconds=seconds)

    def stored_frame(self, project: dict, scene_id: str, kind: str) -> Optional[Path]:
        """The frame file written by `generate`, or None when it is missing or outdated."""
        built, _scene, _assets = self._built_scene(project, scene_id)
        row = repo.get_rows(self.conn, project["id"]).get(scene_id)
        if row is None or row["status"] != "ready" or row["visual_hash"] != built["hash"]:
            return None
        path = row["svg_path"] if kind == "svg" else row["png_path"]
        return Path(path) if path and Path(path).is_file() else None

    # ---- generating --------------------------------------------------------------------

    def generate(self, project: dict, scene_id: Optional[str] = None, force: bool = False) -> dict:
        """Write SVG (and PNG when possible) for the scenes that are missing, outdated or failed."""
        storyboard = self._storyboard(project)
        if scene_id is not None:
            self._scene(storyboard, scene_id)
        project_id = project["id"]
        rows, assets = repo.get_rows(self.conn, project_id), repo.list_assets(self.conn, project_id)
        attempted, generated, failures, previous = 0, 0, [], None
        for scene in storyboard["scenes"]:
            current_previous, previous = previous, scene
            if scene_id is not None and scene["id"] != scene_id:
                continue
            built = self._build(project, scene, current_previous, rows, assets)
            if not force and self._status(project_id, scene["id"], built, rows.get(scene["id"])) == "ready":
                continue
            attempted += 1
            try:
                svg = render_frame(built["composition"], built["motion"], self._load_assets(project_id, built["composition"]))
                png = None
                if self.rasterizer.available():
                    png = self.rasterizer.svg_to_png(svg)
                svg_path, png_path = self.svg_path(project_id, scene["id"]), self.png_path(project_id, scene["id"])
                write_atomic(svg_path, svg.encode("utf-8"))
                if png is not None:
                    write_atomic(png_path, png)
                elif png_path.exists():
                    png_path.unlink()  # a PNG of an older frame must not outlive this one
                repo.save_frame(self.conn, project_id, scene["id"], visual_hash=built["hash"],
                                svg_path=str(svg_path), png_path=str(png_path) if png is not None else None)
                generated += 1
            except (RasterError, OSError) as exc:
                repo.save_failure(self.conn, project_id, scene["id"], str(exc))
                failures.append({"scene_id": scene["id"], "error": str(exc)})
        return {"attempted": attempted, "generated": generated, "failures": failures}

    # ---- choices -----------------------------------------------------------------------

    def set_overrides(self, project: dict, scene_id: str, overrides: dict) -> None:
        storyboard = self._storyboard(project)
        scene, _previous = self._scene(storyboard, scene_id)
        kinds = {a["id"]: a["kind"] for a in repo.list_assets(self.conn, project["id"])}
        clean = validate_overrides(overrides, scene, kinds)
        repo.set_overrides(self.conn, project["id"], scene_id, clean)

    # ---- uploaded images ---------------------------------------------------------------

    def add_asset(self, project_id: str, kind: str, filename: str, data: bytes) -> dict:
        if kind not in KINDS:
            raise AssetError("kind must be 'background' or 'character'.")
        if not data:
            raise AssetError("The upload is empty.")
        if len(data) > MAX_ASSET_BYTES:
            raise AssetError(f"The image is larger than {MAX_ASSET_BYTES // (1024 * 1024)} MB.")
        mime = sniff_image(data)
        if mime is None:
            raise AssetError("Only PNG, JPEG and WebP images are accepted.")
        digest = hashlib.sha256(data).hexdigest()
        placeholder = repo.add_asset(self.conn, project_id, kind=kind, filename=(filename or "image")[:120],
                                     mime=mime, size=len(data), sha256=digest, path="")
        path = self._asset_path(project_id, placeholder["id"], mime)
        try:
            write_atomic(path, data)
        except OSError:
            repo.delete_asset(self.conn, project_id, placeholder["id"])
            raise
        self.conn.execute("UPDATE visual_assets SET path = ? WHERE project_id = ? AND id = ?",
                          (str(path), project_id, placeholder["id"]))
        self.conn.commit()
        return self._asset_out(repo.get_asset(self.conn, project_id, placeholder["id"]))

    def asset_file(self, project_id: str, asset_id: str) -> Tuple[Path, str]:
        row = repo.get_asset(self.conn, project_id, asset_id)
        if row is None or not Path(row["path"]).is_file():
            raise AssetNotFoundError(f"Image '{asset_id}' does not exist.")
        return Path(row["path"]), row["mime"]

    def delete_asset(self, project_id: str, asset_id: str) -> None:
        row = repo.get_asset(self.conn, project_id, asset_id)
        if row is None:
            raise AssetNotFoundError(f"Image '{asset_id}' does not exist.")
        repo.delete_asset(self.conn, project_id, asset_id)
        if row["path"]:
            Path(row["path"]).unlink(missing_ok=True)
