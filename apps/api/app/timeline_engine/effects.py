"""Where the sound effects of each scene go on the timeline (update plan v2, 12.7).

A scene's `sfx` list holds ids from assets/vocab/sfx.json. A sound that runs under a scene (traffic, crowd, rain)
is a *loop*: it plays from the start to the end of the scene and neighbouring scenes with the same sound join up.
A short sound (a door, a phone buzz) is played *once*, a moment after the scene begins; a whoosh is the exception:
it is placed on the cut into the scene, where the picture changes.

A sound with no approved file in assets/sfx is never skipped quietly: it is returned as `missing` with the reason.
"""
from typing import Dict, Iterable, List, Optional, Tuple

LOOPING = frozenset({"night_ambience", "distant_traffic", "clock_tick", "footsteps", "keyboard",
                     "crowd_murmur", "wind", "rain"})
ON_THE_CUT = frozenset({"whoosh"})
WHOOSH_TRANSITIONS = frozenset({"whip", "zoom"})  # Phase 13.4: these get a whoosh on the cut without being asked
ONE_SHOT_DELAY_SECONDS = 0.35
MAX_ONE_SHOT_SECONDS = 6.0
LOOP_FADE_SECONDS = 1.0


def place_effects(scenes: List[dict], scene_sfx: Dict[str, Iterable[str]], library: Dict[str, str],
                  known_ids: Iterable[str], auto_whoosh: bool = False) -> Tuple[List[dict], List[dict]]:
    """`scenes` are the timeline scenes (with `start`, `end`, `visual_start`); `scene_sfx` maps scene id to its sfx ids;
    `library` maps an sfx id to the name of its approved file; `known_ids` is the closed vocabulary.

    Returns `(clips, missing)`. A clip is `{sfx, file, mode, start, end, scene_ids}`; `missing` is a list of
    `{scene_id, sfx, reason}`. With `auto_whoosh` a scene that a whip or zoom transition leads into gets a whoosh on
    the cut, as if its `sfx` list had one (and a whoosh with no approved file is reported like any other sound).
    """
    known = set(known_ids)
    clips: List[dict] = []
    missing: List[dict] = []
    open_loops: Dict[str, dict] = {}  # sfx id to the loop that is still running up to the previous scene

    for scene in scenes:
        wanted = list(dict.fromkeys(scene_sfx.get(scene["id"], [])))
        if auto_whoosh and scene.get("transition_in", {}).get("type") in WHOOSH_TRANSITIONS and "whoosh" not in wanted:
            wanted.append("whoosh")
        loops_here = set()
        for sfx in wanted:
            if sfx not in known:
                missing.append({"scene_id": scene["id"], "sfx": sfx, "reason": "not in the sound-effect vocabulary"})
                continue
            file = library.get(sfx)
            if file is None:
                missing.append({"scene_id": scene["id"], "sfx": sfx,
                                "reason": "no approved CC0 file for it in assets/sfx"})
                continue
            if sfx in LOOPING:
                loops_here.add(sfx)
                running = open_loops.get(sfx)
                if running is not None and abs(running["end"] - scene["start"]) < 1e-6:
                    running["end"] = scene["end"]
                    running["scene_ids"].append(scene["id"])
                else:
                    clip = {"sfx": sfx, "file": file, "mode": "loop", "start": scene["start"], "end": scene["end"],
                            "scene_ids": [scene["id"]]}
                    clips.append(clip)
                    open_loops[sfx] = clip
            else:
                if sfx in ON_THE_CUT:
                    start = max(0.0, scene["visual_start"])
                else:
                    start = scene["start"] + ONE_SHOT_DELAY_SECONDS
                end = min(scene["end"], start + MAX_ONE_SHOT_SECONDS)
                if end - start < 0.05:
                    missing.append({"scene_id": scene["id"], "sfx": sfx, "reason": "the scene is too short for it"})
                    continue
                clips.append({"sfx": sfx, "file": file, "mode": "once", "start": round(start, 3),
                              "end": round(end, 3), "scene_ids": [scene["id"]]})
        for sfx in [k for k in open_loops if k not in loops_here]:
            del open_loops[sfx]  # a loop that this scene does not ask for ends with the scene before

    for clip in clips:
        clip["start"], clip["end"] = round(clip["start"], 3), round(clip["end"], 3)
    clips.sort(key=lambda c: (c["start"], c["sfx"]))
    return clips, missing


def library_from_tracks(tracks: Iterable) -> Dict[str, str]:
    """`{sfx id: file name}` from usable manifest tracks. Several files for one id: the first by name wins."""
    library: Dict[str, str] = {}
    for track in sorted(tracks, key=lambda t: t.file):
        if track.sfx and track.sfx not in library:
            library[track.sfx] = track.file
    return library


def effects_files(clips: Optional[List[dict]]) -> List[str]:
    return sorted({c["file"] for c in clips or []})
