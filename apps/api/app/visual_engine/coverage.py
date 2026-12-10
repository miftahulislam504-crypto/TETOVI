"""Pictures that could not be matched, as problems the approve gate can show (update plan v2, 11.4, rule 14).

A storyboard made by the story engine v2 carries the director's tags for every scene. If a place, a
prop or a pose in them has no picture, the scene would be drawn with a placeholder or a stand-in, so
approval is blocked until the user picks a picture, uploads one, or accepts the problem knowingly.
A storyboard without director tags is not judged here: its pictures are keyword guesses and are shown
as such in the Visual tab, but they were never a promise of the story.
"""
from typing import Dict, List, Optional

from app.visual_engine.resolver import resolve_scene


def _close(alternatives: List[dict]) -> str:
    names = [a["label"] for a in alternatives[:3]]
    return f" The nearest pictures are: {', '.join(names)}." if names else ""


def visual_problems(storyboard: dict, overrides_by_scene: Optional[Dict[str, dict]] = None,
                    asset_kinds: Optional[Dict[str, str]] = None) -> List[str]:
    overrides_by_scene, asset_kinds = overrides_by_scene or {}, asset_kinds or {}
    problems: List[str] = []
    for number, scene in enumerate(storyboard.get("scenes", []), start=1):
        if not scene.get("direction"):
            continue
        report = resolve_scene(storyboard, scene, overrides_by_scene.get(scene["id"], {}), asset_kinds)
        where = f'Scene {number} (“{scene.get("title", "")}”)'
        place = report["location"]
        if place["status"] == "unresolved":
            if place["wanted"] in ("unknown", "") or not place["wanted"]:
                problems.append(f"{where}: the story does not say where this happens. Choose a place in the Visual tab.")
            else:
                problems.append(f"{where}: there is no picture of the place “{place['label']}” yet. Choose one of the pictures "
                                f"we have, or upload your own, in the Visual tab.{_close(place['alternatives'])}")
        for prop in report["props"]:
            if prop["status"] == "unresolved":
                problems.append(f"{where}: there is no picture of the prop “{prop['label']}” yet. Remove it or choose another in the Visual tab.")
        for cid, pair in report["characters"].items():
            if pair["pose"]["status"] == "unresolved":
                problems.append(f"{where}: there is no picture of the pose “{pair['pose']['label']}” yet for {cid}. Choose another pose in the Visual tab.")
    return problems
