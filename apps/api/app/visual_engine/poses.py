"""The poses a character can take (update plan v2, 11.5).

Three poses were drawn before Phase 11 (stand, walk, raised) and keep their own code in
characters.py. The poses added here are described by joint values only, in the terms of rig.py
(`arm_l`, `arm_r`, `elbow_l`, `elbow_r`), so the still picture, the animated preview and the video
frame all start from the same numbers. A seated pose also changes the legs (see `SEATED`), and
characters.py draws those.

The vocabulary (`assets/vocab/poses.json`) has its own ids; `registry.POSE_ART` says which drawn pose
stands for each of them.
"""
from typing import Dict, Set, Tuple

BASE_POSES: Tuple[str, ...] = ("stand", "walk", "raised")

# Joint values at rest. Positive arm swings the arm out from the body; positive elbow bends the
# forearm in towards the body (rig.py explains the signs).
POSE_JOINTS: Dict[str, Dict[str, float]] = {
    "run": {"arm_l": 40.0, "arm_r": 40.0, "elbow_l": 85.0, "elbow_r": 85.0},
    "sit_chair": {"arm_l": 10.0, "arm_r": 10.0, "elbow_l": 55.0, "elbow_r": 55.0},
    "sit_window": {"arm_l": 12.0, "arm_r": 26.0, "elbow_l": 40.0, "elbow_r": 112.0},
    "sit_floor": {"arm_l": 14.0, "arm_r": 14.0, "elbow_l": 62.0, "elbow_r": 62.0},
    "write_type": {"arm_l": 18.0, "arm_r": 18.0, "elbow_l": 92.0, "elbow_r": 92.0},
    "think_chin": {"arm_l": 8.0, "arm_r": -10.0, "elbow_l": 12.0, "elbow_r": 160.0},
    "talk_gesture": {"arm_l": 8.0, "arm_r": 44.0, "elbow_l": 14.0, "elbow_r": 70.0},
    "point_finger": {"arm_l": 8.0, "arm_r": 118.0, "elbow_l": 12.0, "elbow_r": 18.0},
    "fold_arms": {"arm_l": 24.0, "arm_r": 24.0, "elbow_l": 128.0, "elbow_r": 128.0},
    "shrug": {"arm_l": 36.0, "arm_r": 36.0, "elbow_l": 74.0, "elbow_r": 74.0},
    "hold_phone": {"arm_l": 8.0, "arm_r": 30.0, "elbow_l": 12.0, "elbow_r": 125.0},
}

POSES: Tuple[str, ...] = BASE_POSES + tuple(POSE_JOINTS)

# Poses with the person sitting: the hips are at seat height and a seat is drawn under them.
SEATED: Set[str] = {"sit_chair", "sit_window", "write_type"}
ON_FLOOR: Set[str] = {"sit_floor"}
SEAT_SHARE = 0.52  # seat height as a share of the standing leg length

# Which arm is held in the pose and so makes no talking gestures. "l" and "r" are the viewer's sides.
HELD_ARMS: Dict[str, Set[str]] = {
    "think_chin": {"r"}, "hold_phone": {"r"}, "fold_arms": {"l", "r"}, "write_type": {"l", "r"},
    "point_finger": {"r"}, "shrug": {"l", "r"},
}

# Hip swing of the legs when the pose moves them: (left, right), in degrees.
STRIDE: Dict[str, Tuple[float, float]] = {"run": (18.0, -3.0)}

# What the figure holds in a hand, drawn by characters.py.
HOLDS: Dict[str, str] = {"hold_phone": "phone"}
