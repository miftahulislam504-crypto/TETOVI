"""Character rig: the joints of a drawn figure and the animation that moves them.

A rig pose is a plain dict of joint values. `draw_figure` draws the figure in that pose, so a
still frame and a video frame go through the same code. Everything here is a pure function of
time, the character and the scene's emotion, so a frame can be drawn on its own, in any order,
on any machine: no state is carried from one frame to the next.

Angles are in degrees. The arms are named from the viewer's side: `arm_l` is the arm on the
left of the picture.

    arm_l, arm_r        how far the arm swings out from the body (0 hangs straight down)
    elbow_l, elbow_r    how far the forearm bends in towards the body (0 is straight)
    leg_l, leg_r        hip swing, positive moves the foot out
    head                head tilt about the neck, positive leans to the viewer's right
    lift                the whole body rises by this many drawing units (steps, bounce)
    blink               0 open to 1 closed
    mouth               "rest", "small", "mid" or "wide"; "rest" keeps the expression's own mouth

Only the standard library is used: the render runner on GitHub installs nothing.
"""
import hashlib
import math
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from app.visual_engine.polish import glance, stage_state
from app.visual_engine.poses import HELD_ARMS, POSE_JOINTS

JOINT_LIMITS: Dict[str, Tuple[float, float]] = {
    "arm_l": (-20.0, 175.0), "arm_r": (-20.0, 175.0),
    "elbow_l": (0.0, 165.0), "elbow_r": (0.0, 165.0),
    "leg_l": (-25.0, 25.0), "leg_r": (-25.0, 25.0),
    "head": (-20.0, 20.0), "lift": (0.0, 24.0), "blink": (0.0, 1.0),
}
MOUTHS = ("rest", "small", "mid", "wide")
# The poses of the library; each is also an animation clip. Phase 11 added the poses of poses.py:
# a pose with no clip of its own holds its joint values at rest, with the same breathing and blinking.
CLIPS = ("stand", "walk", "raised") + tuple(POSE_JOINTS)

# How a body carries each emotion when it is not doing anything else:
# (arms out, elbows bent, head tilt, energy). Energy scales sway, gestures and steps.
POSTURE: Dict[str, Tuple[float, float, float, float]] = {
    "neutral": (5.0, 4.0, 0.0, 1.0), "happy": (12.0, 12.0, 2.0, 1.5), "sad": (2.0, 3.0, 5.0, 0.6),
    "angry": (11.0, 28.0, -1.0, 1.5), "fearful": (9.0, 46.0, 3.0, 1.2), "surprised": (24.0, 16.0, -3.0, 1.4),
    "tense": (7.0, 24.0, 0.0, 1.1), "calm": (4.0, 3.0, 1.0, 0.7), "hopeful": (10.0, 10.0, 2.0, 1.1),
    "determined": (6.0, 30.0, -1.0, 1.2),
}
DEFAULT_EMOTION = "neutral"

TALK_RAMP_IN = 0.25    # seconds the gestures take to build up before the first word
TALK_RAMP_OUT = 0.45   # and to settle after the last one
WALK_STEPS_PER_SECOND = 1.7
BLINK_SECONDS = 0.16


def _smooth(value: float) -> float:
    value = max(0.0, min(1.0, value))
    return value * value * (3 - 2 * value)


def _phase(seed: str, salt: str = "") -> float:
    """A stable 0..1 number per character, so two characters never move in step."""
    digest = hashlib.sha256(f"{seed}:{salt}".encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") / 2 ** 32


def clean_joints(joints: dict) -> dict:
    """The joints, with every value inside its limits and unknown keys dropped."""
    clean: dict = {}
    for name, (low, high) in JOINT_LIMITS.items():
        if name in joints:
            clean[name] = round(max(low, min(high, float(joints[name]))), 2)
    mouth = joints.get("mouth")
    if mouth in MOUTHS:
        clean["mouth"] = mouth
    return clean


def blink_at(t: float, seed: str) -> float:
    """0 open to 1 closed. A blink every three to six seconds, at a different time for each character."""
    period = 3.0 + 3.0 * _phase(seed, "blink-period")
    shifted = t + period * _phase(seed, "blink-offset")
    into = shifted % period
    if into > BLINK_SECONDS:
        return 0.0
    half = BLINK_SECONDS / 2
    return round(1.0 - abs(into - half) / half, 3)


def speech_level(t: float, intervals: Iterable[Tuple[float, float]]) -> float:
    """0 when the character is quiet, 1 while they talk, with a ramp either side so the
    gestures build up and settle instead of switching."""
    level = 0.0
    for start, end in intervals:
        if start - TALK_RAMP_IN <= t <= end + TALK_RAMP_OUT:
            if t < start:
                value = _smooth((t - (start - TALK_RAMP_IN)) / TALK_RAMP_IN)
            elif t <= end:
                value = 1.0
            else:
                value = 1.0 - _smooth((t - end) / TALK_RAMP_OUT)
            level = max(level, value)
    return level


def _clip_walk(t: float, seed: str, energy: float) -> dict:
    cycle = 2 * math.pi * WALK_STEPS_PER_SECOND * t + 2 * math.pi * _phase(seed, "walk")
    swing = math.sin(cycle)
    reach = 9.0 * min(energy, 1.3)
    # Seen from the front a step is a foot reaching out and coming back, one leg then the other.
    return {"leg_l": 3.0 + reach * max(0.0, swing), "leg_r": 3.0 + reach * max(0.0, -swing),
            "arm_l": 15.0 + 8.0 * swing, "arm_r": 15.0 - 8.0 * swing,
            "lift": 3.2 * abs(math.sin(cycle)), "head": 1.4 * math.sin(cycle)}


def _clip_raised(t: float, seed: str, energy: float) -> dict:
    wave = math.sin(2 * math.pi * 1.9 * t + 2 * math.pi * _phase(seed, "wave"))
    return {"arm_r": 148.0 + 7.0 * wave, "elbow_r": 18.0 + 30.0 * (0.5 + 0.5 * wave) * min(energy, 1.2)}


def joints_at(person: dict, emotion: str, t: float, *, speaking: float = 0.0,
              mouth: Optional[str] = None, head_turn: float = 0.0) -> dict:
    """The rig pose of one character `t` seconds into the scene.

    `person` is a character of the composition (id, pose). `speaking` is `speech_level` at this
    moment and `mouth` the mouth shape of the voice at this moment, or None. `head_turn` (Phase 13) is extra head
    tilt in degrees, for a glance.
    """
    seed = person["id"]
    arm_out, elbow, head_base, energy = POSTURE.get(emotion, POSTURE[DEFAULT_EMOTION])
    clip = person.get("pose", "stand")
    idle = 2 * math.pi * t / 3.6 + 2 * math.pi * _phase(seed, "idle")
    sway = math.sin(idle) * 1.8 * energy

    joints = {
        "arm_l": arm_out + sway, "arm_r": arm_out - sway,
        "elbow_l": elbow, "elbow_r": elbow,
        "leg_l": 0.0, "leg_r": 0.0,
        "head": head_base + 1.2 * math.sin(idle * 0.7 + 1.0), "lift": 0.0,
        "blink": blink_at(t, seed),
    }
    if emotion == "fearful":  # a small tremble
        tremble = math.sin(2 * math.pi * 8.5 * t + 2 * math.pi * _phase(seed, "tremble"))
        joints["arm_l"] += 0.9 * tremble
        joints["arm_r"] -= 0.9 * tremble
    if emotion == "happy":  # a gentle bounce
        joints["lift"] = 2.4 * abs(math.sin(2 * math.pi * 1.1 * t + 2 * math.pi * _phase(seed, "bounce")))

    if clip == "walk":
        joints.update(_clip_walk(t, seed, energy))
    elif clip == "run":
        joints.update(_clip_walk(t, seed, energy * 1.5))
        joints["arm_l"], joints["arm_r"] = 40.0 + 10.0 * math.sin(idle * 9), 40.0 - 10.0 * math.sin(idle * 9)
        joints["elbow_l"] = joints["elbow_r"] = 85.0
    elif clip == "raised":
        joints.update(_clip_raised(t, seed, energy))
    elif clip in POSE_JOINTS:  # a held pose: its joints, with the breathing sway on top
        base = POSE_JOINTS[clip]
        joints.update({"arm_l": base["arm_l"] + 0.5 * sway, "arm_r": base["arm_r"] - 0.5 * sway,
                       "elbow_l": base["elbow_l"], "elbow_r": base["elbow_r"]})

    if speaking > 0.0:
        # Talking: the head nods and the free hand makes small gestures, more with more energy.
        beat = 2 * math.pi * 1.55 * t + 2 * math.pi * _phase(seed, "talk")
        gesture = 0.5 + 0.5 * math.sin(beat * 0.5 + 0.6)
        joints["head"] += speaking * 2.6 * energy * math.sin(beat)
        held = HELD_ARMS.get(clip, set())
        if clip != "raised" and "r" not in held:
            joints["elbow_r"] += speaking * (30.0 + 55.0 * gesture) * min(energy, 1.4)
            joints["arm_r"] += speaking * (14.0 + 22.0 * gesture) * min(energy, 1.4)
        if clip == "stand":
            joints["elbow_l"] += speaking * 8.0 * energy * (1.0 - gesture)
    joints["head"] += head_turn
    if mouth in MOUTHS:
        joints["mouth"] = mouth
    return clean_joints(joints)


# ---- lip-sync lookup -------------------------------------------------------------------
# A lip-sync entry (made by voice_engine/lipsync.py) is
#   {"segment_id", "speaker_id", "start", "end", "fps", "frames": "xxsmmwwms..."}
# with times in seconds on the video's clock and one letter per 1/fps seconds.

FRAME_MOUTH = {"x": "rest", "s": "small", "m": "mid", "w": "wide"}


def mouth_at(entries: Sequence[dict], t: float) -> Optional[str]:
    """The mouth shape at video time `t` for one speaker, or None when nobody is speaking."""
    for entry in entries:
        if entry["start"] <= t < entry["end"]:
            index = int((t - entry["start"]) * entry["fps"])
            frames = entry["frames"]
            if 0 <= index < len(frames):
                return FRAME_MOUTH.get(frames[index], "rest")
            return "rest"
    return None


def poses_for(composition: dict, emotion: str, lipsync: Sequence[dict], *, video_time: float,
              scene_time: float, polish: Optional[dict] = None, scene_seconds: float = 0.0) -> Dict[str, dict]:
    """The rig pose of every drawn character at one moment of a scene.

    `video_time` is the clock the lip-sync entries use; `scene_time` is seconds since the scene
    came on screen, which drives the movement. With the scene's `polish` plan (Phase 13) a character who is walking
    in or out takes the walking clip, and one who is quiet glances aside now and then.
    """
    poses: Dict[str, dict] = {}
    for person in composition["characters"]:
        mine: List[dict] = [e for e in lipsync if e["speaker_id"] == person["id"]]
        level = speech_level(video_time, [(e["start"], e["end"]) for e in mine])
        drawn, turn = person, 0.0
        if polish:
            walking = stage_state(person, polish, scene_time, scene_seconds, composition["canvas"]["width"])["walking"]
            if walking:
                drawn = {**person, "pose": "walk"}
            if level == 0.0 and not walking:
                turn = glance(_phase(person["id"], "glance"), max(scene_time, 0.0))
        poses[person["id"]] = joints_at(drawn, emotion, max(scene_time, 0.0), speaking=level,
                                        mouth=mouth_at(mine, video_time), head_turn=turn)
    return poses
