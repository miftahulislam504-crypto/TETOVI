"""The render package: everything a renderer needs, in one folder, and nothing else.

    package/
      project.json     title, language, canvas, settings, subtitle font
      timeline.json    when everything happens (see timeline_engine/timeline.py)
      manifest.json    size and SHA-256 of every other file
      scenes/          scene-001.json ...   composition and motion plan of each scene, and (from
                       Phase 7) a "rig" with the lip-sync of its dialogue
      assets/uploads/  images the user uploaded
      audio/narration/ one WAV per scene, exactly as the voice engine wrote it
      audio/music/     a music file, when the user chose one
      subtitles/       captions.srt
      fonts/           the subtitle font

A renderer reads the package and nothing else: not the database, not the storage folders.
That is what lets Phase 6 hand the folder to a GitHub Actions runner. Generated music and
ambient sound are not stored; the timeline names them and the renderer makes them.
"""
import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from app.render_engine.captions import timeline_srt
from app.render_engine.errors import PackageError
from app.render_engine.fonts import read_font
from app.timeline_engine.ambience import AMBIENCE_LABELS
from app.visual_engine.canvas import canvas_size
from app.voice_engine.audio import AudioProcessingError, TARGET_SAMPLE_RATE, wav_info
from app.render_engine.synth import AMBIENCE, PADS

PACKAGE_VERSION = 1
UPLOAD_SUFFIX = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}


@dataclass
class Package:
    root: Path
    project: dict
    timeline: dict
    scenes: List[dict]  # scene files in timeline order


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def write_package(root: Path, *, project: dict, timeline: dict, scenes: Dict[str, dict], voice_files: Dict[str, Path],
                  uploads: Dict[str, tuple], font_path: Optional[Path], music_files: Dict[str, Path],
                  settings: dict, sfx_files: Optional[Dict[str, Path]] = None) -> Path:
    """`scenes` maps scene id to {"composition", "motion"}; `uploads` maps asset id to (mime, path)."""
    root = Path(root)
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    width, height = canvas_size(project["aspect_ratio"])

    font_entry = None
    if font_path is not None:
        info = read_font(font_path)
        if info is None:
            raise PackageError(f"The font '{font_path.name}' cannot be read.")
        (root / "fonts").mkdir()
        shutil.copyfile(font_path, root / "fonts" / font_path.name)
        font_entry = {"file": f"fonts/{font_path.name}", "family": info.family}

    _write_json(root / "project.json", {
        "package_version": PACKAGE_VERSION, "project_id": project["id"], "title": project["title"],
        "language": project["language"], "aspect_ratio": project["aspect_ratio"],
        "canvas": {"width": width, "height": height}, "settings": settings, "font": font_entry,
    })
    _write_json(root / "timeline.json", timeline)
    for scene in timeline["scenes"]:
        _write_json(root / "scenes" / f"{scene['id']}.json", {"scene_id": scene["id"], **scenes[scene["id"]]})
        if scene["audio"]:
            target = root / scene["audio"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(voice_files[scene["id"]], target)
    for asset_id, (mime, path) in uploads.items():
        target = root / "assets" / "uploads" / f"{asset_id}.{UPLOAD_SUFFIX[mime]}"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    for name, path in music_files.items():
        target = root / "audio" / "music" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    for name, path in (sfx_files or {}).items():
        target = root / "audio" / "sfx" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    (root / "subtitles").mkdir()
    (root / "subtitles" / "captions.srt").write_text(timeline_srt(timeline["tracks"]["subtitles"]), encoding="utf-8")

    files = {str(p.relative_to(root)).replace("\\", "/"): {"bytes": p.stat().st_size, "sha256": _sha256(p)}
             for p in sorted(root.rglob("*")) if p.is_file()}
    _write_json(root / "manifest.json", {"package_version": PACKAGE_VERSION, "files": files})
    return root


def _read_json(path: Path, problems: List[str]):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        problems.append(f"{path.name} is missing.")
    except (OSError, ValueError) as exc:
        problems.append(f"{path.name} cannot be read: {exc}")
    return None


LIPSYNC_LETTERS = set("xsmw")


def _rig_problems(scene_id: str, rig, *, scene: dict) -> List[str]:
    """Problems in the optional "rig" of a scene file. A package without one is valid (Phase 6)."""
    if rig is None:
        return []
    if not isinstance(rig, dict) or not isinstance(rig.get("enabled"), bool):
        return [f"scenes/{scene_id}.json has a rig that is not valid."]
    problems: List[str] = []
    entries = rig.get("lipsync", [])
    if not isinstance(entries, list):
        return [f"The lip-sync of {scene_id} is not a list."]
    start, end = float(scene["start"]), float(scene["end"])
    for entry in entries:
        try:
            first, last, fps, frames = float(entry["start"]), float(entry["end"]), int(entry["fps"]), entry["frames"]
            str(entry["speaker_id"])
        except (KeyError, TypeError, ValueError):
            problems.append(f"A lip-sync entry of {scene_id} is incomplete.")
            continue
        if last <= first or fps <= 0 or first < start - 0.002 or last > end + 0.002:
            problems.append(f"The lip-sync of {entry.get('segment_id', '?')} does not fit inside {scene_id}.")
        elif not isinstance(frames, str) or not set(frames) <= LIPSYNC_LETTERS:
            problems.append(f"The lip-sync of {entry.get('segment_id', '?')} has unknown mouth shapes.")
    return problems


def _polish_problems(scene_id: str, polish, *, scene: dict) -> List[str]:
    """Problems in the optional "polish" of a scene file (Phase 13). A package without one is valid."""
    if polish is None:
        return []
    if not isinstance(polish, dict):
        return [f"scenes/{scene_id}.json has a polish plan that is not valid."]
    problems: List[str] = []
    for key in ("enter", "exit"):
        value = polish.get(key, [])
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            problems.append(f"The {key} list of {scene_id} is not a list of character ids.")
    start, end = float(scene["visual_start"]), float(scene["visual_end"])
    for item in polish.get("bubbles", []):
        try:
            first, last = float(item["start"]), float(item["end"])
            ok = item["type"] in ("speech", "thought") and item["icon"] in ("question", "exclaim") and str(item["character_id"])
        except (KeyError, TypeError, ValueError):
            problems.append(f"A bubble of {scene_id} is incomplete.")
            continue
        if not ok:
            problems.append(f"A bubble of {scene_id} has an unknown type or symbol.")
        elif last <= first or first < start - 0.002 or last > end + 0.65:
            problems.append(f"A bubble of {scene_id} does not fit inside the scene.")
    return problems


def validate_package(root: Path) -> List[str]:
    """Every problem that would make a render fail or come out wrong, in plain words."""
    root = Path(root)
    problems: List[str] = []
    project = _read_json(root / "project.json", problems)
    timeline = _read_json(root / "timeline.json", problems)
    manifest = _read_json(root / "manifest.json", problems)
    if project is None or timeline is None:
        return problems
    if project.get("package_version") != PACKAGE_VERSION:
        problems.append(f"The package version {project.get('package_version')} is not supported (expected {PACKAGE_VERSION}).")
        return problems

    if manifest is not None:
        for name, entry in manifest.get("files", {}).items():
            path = root / name
            if not path.is_file():
                problems.append(f"{name} is listed in the manifest but missing.")
            elif path.stat().st_size != entry["bytes"] or _sha256(path) != entry["sha256"]:
                problems.append(f"{name} has changed since the package was made.")

    scenes = timeline.get("scenes") or []
    if not scenes:
        problems.append("The timeline has no scenes.")
        return problems
    total = float(timeline.get("duration_seconds", 0))
    if total <= 0:
        problems.append("The timeline has no length.")
    previous_end = 0.0
    for scene in scenes:
        sid = scene["id"]
        if abs(float(scene["start"]) - previous_end) > 0.002:
            problems.append(f"{sid} does not start where the previous scene ends.")
        if float(scene["duration"]) <= 0 or float(scene["visual_end"]) <= float(scene["visual_start"]):
            problems.append(f"{sid} has no length.")
        previous_end = float(scene["end"])
        scene_file = root / "scenes" / f"{sid}.json"
        data = _read_json(scene_file, problems)
        if data is not None:
            if "composition" not in data or "motion" not in data:
                problems.append(f"scenes/{sid}.json has no composition or motion plan.")
            else:
                problems += _rig_problems(sid, data.get("rig"), scene=scene)
                problems += _polish_problems(sid, data.get("polish"), scene=scene)
                composition = data["composition"]
                wanted = {composition["background"].get("asset_id")} | {c.get("asset_id") for c in composition["characters"]}
                for asset_id in filter(None, wanted):
                    if not list((root / "assets" / "uploads").glob(f"{asset_id}.*")):
                        problems.append(f"The image '{asset_id}' used by {sid} is missing.")
        if scene["audio"]:
            audio = root / scene["audio"]
            if not audio.is_file():
                problems.append(f"The narration of {sid} is missing.")
            else:
                try:
                    channels, width_bytes, rate, frames = wav_info(audio.read_bytes())
                except (OSError, AudioProcessingError) as exc:
                    problems.append(f"The narration of {sid} is not a readable WAV file: {exc}")
                else:
                    if (channels, width_bytes, rate) != (1, 2, TARGET_SAMPLE_RATE):
                        problems.append(f"The narration of {sid} is not mono 16-bit at {TARGET_SAMPLE_RATE} Hz.")
                    elif frames / rate > float(scene["duration"]) + 0.05:
                        problems.append(f"The narration of {sid} is longer than its place on the timeline.")
    if abs(previous_end - total) > 0.002:
        problems.append("The last scene does not end at the end of the timeline.")

    cues = timeline["tracks"]["subtitles"]
    last = 0.0
    for cue in cues:
        if float(cue["end"]) <= float(cue["start"]) or float(cue["start"]) < last - 0.002:
            problems.append(f"Subtitle {cue['index']} overlaps another or has no length.")
            break
        last = float(cue["end"])
    if cues and last > total + 0.002:
        problems.append("A subtitle ends after the end of the video.")

    for clip in timeline["tracks"]["music"]:
        if clip["source"] == "file" and not (root / "audio" / "music" / clip["file"]).is_file():
            problems.append(f"The music file '{clip['file']}' is missing.")
        if clip["source"] == "generated" and clip["mood"] not in PADS:
            problems.append(f"Unknown music mood '{clip['mood']}'.")
    for clip in timeline["tracks"]["sfx"]:
        if clip["sound"] not in AMBIENCE or clip["sound"] not in AMBIENCE_LABELS:
            problems.append(f"Unknown ambient sound '{clip['sound']}'.")
    for clip in timeline["tracks"].get("effects", []):  # Phase 12.7; a timeline without effects has no such track
        if not (root / "audio" / "sfx" / clip["file"]).is_file():
            problems.append(f"The sound-effect file '{clip['file']}' is missing.")
        if clip["mode"] not in ("loop", "once") or float(clip["end"]) <= float(clip["start"]) \
                or float(clip["end"]) > total + 0.002:
            problems.append(f"The sound effect '{clip['sfx']}' has a bad place on the timeline.")

    if timeline["settings"]["subtitles"] in ("burned", "both") and cues:
        font = project.get("font")
        if font is None:
            problems.append("Subtitles are to be drawn into the picture but the package has no font.")
        else:
            info = read_font(root / font["file"])
            if info is None:
                problems.append(f"The subtitle font '{font['file']}' cannot be read.")
            else:
                missing = info.missing("".join(c["text"] for c in cues))
                if missing:
                    problems.append(f"The subtitle font '{info.family}' has no glyph for: {' '.join(missing[:12])}")
    return problems


def load_package(root: Path) -> Package:
    problems = validate_package(root)
    if problems:
        raise PackageError("The render package is not valid: " + " ".join(problems[:6]))
    root = Path(root)
    project = json.loads((root / "project.json").read_text(encoding="utf-8"))
    timeline = json.loads((root / "timeline.json").read_text(encoding="utf-8"))
    scenes = [json.loads((root / "scenes" / f"{s['id']}.json").read_text(encoding="utf-8")) for s in timeline["scenes"]]
    return Package(root=root, project=project, timeline=timeline, scenes=scenes)
