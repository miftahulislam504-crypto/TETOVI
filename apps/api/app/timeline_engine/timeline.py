"""Audio-driven timeline: the one place that decides when everything happens.

The narration is the clock. A scene lasts as long as its voice-over (pauses included), scenes
follow one another, and everything else is placed against that:

  * a transition is centred on the cut between two scenes, so the picture changes while the
    narration carries on and no scene loses any of its speech;
  * subtitles come from the measured sentence timings of the voice engine;
  * music follows the scene mood and ambient sound follows the scene's place and weather;
  * the video ends a moment after the last word and fades out.

Pure functions on plain dicts. The same inputs always give the same timeline.
"""
import hashlib
import json
from typing import Dict, List, Optional

from app.timeline_engine.ambience import ambience_for, mood_for
from app.visual_engine.motion import MAX_TRANSITION_SHARE, TRANSITION_SECONDS
from app.voice_engine.subtitles import TimedChunk, build_cues

TIMELINE_VERSION = 1
MIN_SCENE_SECONDS = 1.5      # a scene never flashes by, whatever its voice-over
END_HOLD_SECONDS = 1.0       # after the last word; the final fade happens here
FADE_IN_SECONDS = 0.5
FADE_OUT_SECONDS = 0.9
MUSIC_CROSSFADE_SECONDS = 1.5


class TimelineError(Exception):
    """The timeline cannot be built from what exists (HTTP 409)."""


def _round(value: float) -> float:
    return round(float(value), 3)


def effective_transition(kind: str, left_seconds: float, right_seconds: float) -> dict:
    """A transition between two scenes is never longer than a third of the shorter one."""
    kind = kind if kind in TRANSITION_SECONDS else "cut"
    seconds = min(TRANSITION_SECONDS[kind], MAX_TRANSITION_SHARE * min(left_seconds, right_seconds))
    if kind == "cut" or seconds < 0.1:
        return {"type": "cut", "seconds": 0.0}
    return {"type": kind, "seconds": _round(seconds)}


def _scene_durations(storyboard: dict, voice_state: dict) -> Dict[str, dict]:
    voice_scenes = {s["scene_id"]: s for s in voice_state["scenes"]}
    durations = {}
    for scene in storyboard["scenes"]:
        voiced = voice_scenes.get(scene["id"])
        if voiced is not None:
            if voiced["status"] != "ready" or voiced["duration_seconds"] is None:
                raise TimelineError(f"The voice for {scene['id']} is not ready.")
            seconds, spoken = float(voiced["duration_seconds"]), True
        else:
            # Nothing to speak (the text normalized to nothing): use the writer's estimate.
            seconds, spoken = float(scene["estimated_duration_seconds"]), False
        durations[scene["id"]] = {"seconds": max(seconds, MIN_SCENE_SECONDS), "spoken": spoken, "voice": voiced}
    return durations


def _merge_runs(items: List[dict], key: str) -> List[dict]:
    """Join neighbouring clips that carry the same sound, so it plays without a break."""
    merged: List[dict] = []
    for item in items:
        last = merged[-1] if merged else None
        if last and last[key] == item[key] and abs(last["end"] - item["start"]) < 1e-6:
            last["end"] = item["end"]
            last["scene_ids"].append(item["scene_id"])
        else:
            merged.append({**item, "scene_ids": [item["scene_id"]]})
    for clip in merged:
        clip.pop("scene_id", None)
    return merged


def build_timeline(project: dict, voice_state: dict, compositions: Dict[str, dict], settings: dict,
                   music_file_name: Optional[str] = None) -> dict:
    """`compositions` maps scene id to the composition dict of the visual engine."""
    storyboard = project["storyboard"]
    if storyboard is None:
        raise TimelineError("Generate a storyboard first.")
    if not voice_state.get("ready"):
        raise TimelineError("Generate voice for every scene first.")
    durations = _scene_durations(storyboard, voice_state)
    scenes_in = storyboard["scenes"]

    # 1. Narration clock: scenes one after another.
    cursor, spans = 0.0, []
    for scene in scenes_in:
        seconds = durations[scene["id"]]["seconds"]
        spans.append((cursor, cursor + seconds))
        cursor += seconds
    narration_end = cursor
    total = narration_end + END_HOLD_SECONDS

    # 2. Transitions sit on the cuts. The scene's own `transition` leads into the next scene.
    cuts = []
    for index in range(len(scenes_in) - 1):
        left, right = scenes_in[index], scenes_in[index + 1]
        cuts.append(effective_transition(left["transition"], durations[left["id"]]["seconds"],
                                         durations[right["id"]]["seconds"]))
    cuts.append({"type": "cut", "seconds": 0.0})  # after the last scene; the final fade covers it

    scenes_out: List[dict] = []
    for index, scene in enumerate(scenes_in):
        start, end = spans[index]
        into = cuts[index - 1] if index > 0 else {"type": "cut", "seconds": 0.0}
        out_of = cuts[index]
        last = index == len(scenes_in) - 1
        scenes_out.append({
            "id": scene["id"], "index": index, "title": scene["title"], "emotion": scene["emotion"],
            "start": _round(start), "end": _round(total if last else end),
            "duration": _round((total if last else end) - start),
            "narration_end": _round(end),
            "visual_start": _round(start - into["seconds"] / 2),
            "visual_end": _round(total if last else end + out_of["seconds"] / 2),
            "transition_in": into, "transition_out": out_of,
            "spoken": durations[scene["id"]]["spoken"],
            "audio": f"audio/narration/{scene['id']}.wav" if durations[scene["id"]]["spoken"] else None,
        })

    # 3. Voice segments and subtitles at absolute times.
    voice_track, chunks = [], []
    for scene_out in scenes_out:
        voiced = durations[scene_out["id"]]["voice"]
        if voiced is None:
            continue
        for segment in voiced["segments"]:
            base = scene_out["start"]
            voice_track.append({
                "id": segment["id"], "scene_id": scene_out["id"], "kind": segment["kind"],
                "speaker_id": segment["speaker_id"], "emotion": segment["emotion"], "text": segment["text"],
                "start": _round(base + segment["start_seconds"]), "end": _round(base + segment["end_seconds"]),
            })
            chunks.extend(
                TimedChunk(text=c["text"], start=base + segment["start_seconds"] + c["start"],
                           end=base + segment["start_seconds"] + c["end"])
                for c in segment["chunks"]
            )
    captions = [{"index": cue.index, "start": _round(cue.start), "end": _round(cue.end), "text": cue.text}
                for cue in build_cues(chunks)]

    # 4. Music and ambient sound.
    music = []
    if settings["music"] == "generated":
        music = _merge_runs([{"scene_id": s["id"], "start": s["start"], "end": s["end"], "mood": mood_for(s["emotion"])}
                             for s in scenes_out], "mood")
        for clip in music:
            clip.update({"source": "generated", "fade": MUSIC_CROSSFADE_SECONDS})
    elif settings["music"] == "file" and music_file_name:
        music = [{"source": "file", "file": music_file_name, "start": 0.0, "end": _round(total),
                  "scene_ids": [s["id"] for s in scenes_out], "fade": MUSIC_CROSSFADE_SECONDS}]

    sfx = []
    if settings["ambience"]:
        per_sound: Dict[str, List[dict]] = {}
        for s in scenes_out:
            for sound in ambience_for(compositions[s["id"]]["composition"]):
                per_sound.setdefault(sound, []).append(
                    {"scene_id": s["id"], "start": s["start"], "end": s["end"], "sound": sound})
        for sound in sorted(per_sound):
            for clip in _merge_runs(per_sound[sound], "sound"):
                clip.update({"kind": "ambience", "fade": MUSIC_CROSSFADE_SECONDS})
                sfx.append(clip)
        sfx.sort(key=lambda c: (c["start"], c["sound"]))

    timeline = {
        "version": TIMELINE_VERSION,
        "project_id": project["id"], "title": project["title"], "language": project["language"],
        "aspect_ratio": project["aspect_ratio"],
        "duration_seconds": _round(total), "narration_seconds": _round(narration_end),
        "fade_in_seconds": FADE_IN_SECONDS, "fade_out_seconds": FADE_OUT_SECONDS,
        "scenes": scenes_out,
        "tracks": {"voice": voice_track, "subtitles": captions, "music": music, "sfx": sfx},
        "settings": {**{k: settings[k] for k in ("subtitles", "music", "music_volume", "ambience", "ambience_volume")},
                     # settings made before Phase 7 have no such key and keep the old, basic movement
                     "character_motion": settings.get("character_motion", "basic")},
    }
    return timeline


def timeline_hash(timeline: dict, extra: Optional[dict] = None) -> str:
    """Changes whenever anything that reaches the video changes."""
    payload = json.dumps({"timeline": timeline, "extra": extra or {}}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
