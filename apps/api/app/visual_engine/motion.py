"""Camera, parallax, idle and transition instructions for one scene.

The plan is plain data: two camera keyframes over scene progress 0..1, a parallax factor per
layer, and the transitions. The preview animation, the still frames (start and end) and the
Phase 5 renderer all read this one plan, so they cannot disagree. Progress is 0..1 rather
than seconds because the real scene length comes from the voice-over (Phase 5).
"""
from typing import Dict, List, Optional, Tuple

PARALLAX: Dict[str, float] = {"sky": 0.15, "far": 0.35, "mid": 0.65, "ground": 1.0, "characters": 1.0, "fore": 1.25}

# whip, zoom and flash (Phase 13.4): a quick sideways whip, a push into the next picture, and a white flash for a memory
TRANSITION_SECONDS = {"cut": 0.0, "fade": 0.6, "dissolve": 0.9, "slide": 0.7, "whip": 0.3, "zoom": 0.55, "flash": 0.7}
MAX_TRANSITION_SHARE = 0.35  # of the scene length

# amplitude (px) and period (s) of the slow breathing movement of a standing character
_IDLE = {
    "neutral": (3.0, 3.2), "happy": (5.0, 2.6), "sad": (2.0, 4.0), "angry": (4.0, 2.4), "fearful": (3.5, 1.4),
    "surprised": (3.0, 3.0), "tense": (2.5, 2.0), "calm": (2.5, 4.2), "hopeful": (3.5, 3.2), "determined": (3.0, 3.0),
}

PAN_SHARE = 0.045  # of the frame width (or height, for a tilt) each way
DRIFT_SCALE = 1.02  # a "static" camera still drifts a little, so a still image does not feel frozen
ZOOM_SCALE = 1.14
PAN_SCALE = 1.10


def _keyframes(camera: str, width: int, height: int) -> List[dict]:
    d, dy = PAN_SHARE * width, PAN_SHARE * height
    moves = {
        "static": ((1.0, 0, 0), (DRIFT_SCALE, 0, 0)),
        "zoom_in": ((1.0, 0, 0), (ZOOM_SCALE, 0, 0)),
        "zoom_out": ((ZOOM_SCALE, 0, 0), (1.0, 0, 0)),
        # The camera moves left, so the picture moves right.
        "pan_left": ((PAN_SCALE, -d, 0), (PAN_SCALE, d, 0)),
        "pan_right": ((PAN_SCALE, d, 0), (PAN_SCALE, -d, 0)),
        "tilt_up": ((PAN_SCALE, 0, -dy), (PAN_SCALE, 0, dy)),
        "tilt_down": ((PAN_SCALE, 0, dy), (PAN_SCALE, 0, -dy)),
    }
    start, end = moves.get(camera, moves["static"])
    return [{"t": 0.0, "scale": start[0], "x": start[1], "y": start[2]},
            {"t": 1.0, "scale": end[0], "x": end[1], "y": end[2]}]


def _transition(kind: str, duration: float) -> dict:
    kind = kind if kind in TRANSITION_SECONDS else "cut"
    return {"type": kind, "seconds": round(min(TRANSITION_SECONDS[kind], duration * MAX_TRANSITION_SHARE), 3)}


def plan_motion(scene: dict, previous_scene: Optional[dict], width: int, height: int) -> dict:
    duration = float(scene["estimated_duration_seconds"])
    amplitude, period = _IDLE.get(scene.get("emotion", "neutral"), _IDLE["neutral"])
    return {
        "duration_seconds": duration,
        "camera": {"move": scene.get("camera", "static"), "easing": "ease_in_out",
                   "keyframes": _keyframes(scene.get("camera", "static"), width, height)},
        "parallax": dict(PARALLAX),
        "idle": {"amplitude": amplitude, "period_seconds": period},
        # A scene's `transition` says how it changes into the next one.
        "transition_in": _transition(previous_scene["transition"] if previous_scene else "cut", duration),
        "transition_out": _transition(scene.get("transition", "cut"), duration),
    }


def ease(progress: float) -> float:
    progress = max(0.0, min(1.0, progress))
    return progress * progress * (3 - 2 * progress)


def camera_at(motion: dict, progress: float) -> Tuple[float, float, float]:
    """(scale, x, y) of the camera at scene progress 0..1, with ease-in-out."""
    first, last = motion["camera"]["keyframes"][0], motion["camera"]["keyframes"][-1]
    k = ease(progress)
    return tuple(first[key] + (last[key] - first[key]) * k for key in ("scale", "x", "y"))  # type: ignore[return-value]
