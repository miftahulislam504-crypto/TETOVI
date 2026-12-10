"""Which closed-vocabulary ids have a picture, and which picture (update plan v2, 11.2-11.3, 11.5).

The vocabulary (`assets/vocab/*.json`) is what the story may ask for. The drawers (backgrounds.py,
places.py, props.py, props_more.py, characters.py, metaphors.py) are what can be drawn. This module
is the only place that connects the two, so "does this id have art?" has one answer. Nothing here
guesses: an id with no entry is reported as having no picture.

Three kinds of answer, by confidence:
  exact   the id has its own picture                              1.0
  close   a hand-picked nearby picture stands in (with a reason)   the number written next to it
  none    nothing fits; the nearest pictures are offered as choices, never used on their own
"""
from typing import Dict, FrozenSet, List, Optional, Tuple

from app.visual_engine.metaphors import METAPHOR_DRAWERS
from app.visual_engine.props import PROP_DRAWERS
from app.visual_engine.props_more import MORE_DRAWERS

# ---- places -----------------------------------------------------------------------------------

# vocabulary location id -> background drawer id, for the places that have their own picture.
LOCATION_ART: Dict[str, str] = {
    "bedroom": "bedroom", "bedroom_window": "bedroom_window", "study_room": "study_room", "living_room": "living_room",
    "classroom": "classroom", "library": "library", "office": "office", "stage": "stage", "tea_stall": "tea_stall",
    "rooftop": "rooftop", "campus_gate": "campus_gate", "university_campus": "university_campus",
    "city_skyline_night": "city_skyline_night", "park": "park",
    "street_day": "city_street", "street_night": "city_street",
    "forest": "forest", "village": "village", "river": "river", "field": "field", "road": "road", "sea": "sea", "mountain": "mountain",
}

# Places with no picture of their own where another one is a fair stand-in: (drawer, confidence, what is different).
LOCATION_CLOSE: Dict[str, Tuple[str, float, str]] = {
    "bedroom_desk": ("study_room", 0.80, "a study room with a desk, not a bedroom"),
    "village_yard": ("village", 0.75, "a village, not a yard"),
    "paddy_field": ("field", 0.75, "an open field, not a paddy field"),
    "river_ghat": ("river", 0.75, "a river bank, without the steps of a ghat"),
    "bus_stop": ("city_street", 0.70, "a city street, without a bus stop"),
    "school_ground": ("field", 0.62, "an open field, without school buildings"),
    "bazaar": ("city_street", 0.62, "a city street, without market stalls"),
}

# Props a place already draws into its background: asking for them needs no second copy.
BUILTIN_PROPS: Dict[str, FrozenSet[str]] = {
    "bedroom": frozenset({"bed", "window_frame", "lamp", "curtain"}),
    "bedroom_window": frozenset({"window_frame", "curtain", "bed"}),
    "study_room": frozenset({"bookshelf", "desk", "lamp", "window_frame", "book"}),
    "living_room": frozenset({"sofa", "window_frame", "curtain", "lamp"}),
    "classroom": frozenset({"chalkboard", "desk", "window_frame", "wall_clock"}),
    "library": frozenset({"bookshelf", "table", "lamp", "book"}),
    "office": frozenset({"desk", "window_frame"}),
    "stage": frozenset({"curtain"}),
    "tea_stall": frozenset({"tea_cup", "bench"}),
    "park": frozenset({"tree", "bench", "lamp_post"}),
    "campus_gate": frozenset({"tree"}),
    "university_campus": frozenset({"tree"}),
    "city_street": frozenset({"lamp_post"}),
    "village": frozenset({"hut", "tree"}),
    "forest": frozenset({"tree"}),
    "field": frozenset({"tree"}),
}

# A place whose background has a desk or table: small things are put on it. (x from, x to, top height above the floor line; shares)
BUILTIN_SURFACE: Dict[str, Tuple[float, float, float]] = {
    "study_room": (0.64, 0.94, 0.16),
    "library": (0.58, 0.84, 0.08),
}

# ---- props ------------------------------------------------------------------------------------

DRAWN_PROPS: FrozenSet[str] = frozenset(PROP_DRAWERS) | frozenset(MORE_DRAWERS)
SKY_PROPS: FrozenSet[str] = frozenset({"moon", "sun", "clouds", "stars"})  # the sky draws these, by the time of day

# Where a prop of Phase 11 stands and how big it is, as a share of the frame height.
#   floor    stands on the ground, at one of the slots beside the people
#   wall     hangs on the back wall; `lift` is its base height above the floor line (share of the frame height)
#   surface  sits on a desk or table, or at the front of the floor when there is none
PROP_LAYOUT: Dict[str, dict] = {
    "desk": {"kind": "floor", "height": 0.18}, "chair": {"kind": "floor", "height": 0.16}, "bench": {"kind": "floor", "height": 0.11},
    "sofa": {"kind": "floor", "height": 0.14}, "bed": {"kind": "floor", "height": 0.17}, "bookshelf": {"kind": "floor", "height": 0.30},
    "lamp": {"kind": "floor", "height": 0.26}, "door": {"kind": "floor", "height": 0.27}, "mirror": {"kind": "floor", "height": 0.22},
    "suitcase": {"kind": "floor", "height": 0.09}, "backpack": {"kind": "floor", "height": 0.08}, "bus": {"kind": "floor", "height": 0.20},
    "rickshaw": {"kind": "floor", "height": 0.19}, "cng": {"kind": "floor", "height": 0.17}, "signboard": {"kind": "floor", "height": 0.21},
    "window_frame": {"kind": "wall", "height": 0.22, "lift": 0.28}, "wall_clock": {"kind": "wall", "height": 0.10, "lift": 0.40},
    "chalkboard": {"kind": "wall", "height": 0.20, "lift": 0.26}, "curtain": {"kind": "wall", "height": 0.30, "lift": 0.02},
    "laptop": {"kind": "surface", "height": 0.07}, "book": {"kind": "surface", "height": 0.03}, "notebook": {"kind": "surface", "height": 0.02},
    "pen": {"kind": "surface", "height": 0.012}, "phone": {"kind": "surface", "height": 0.045}, "tea_cup": {"kind": "surface", "height": 0.05},
    "certificate": {"kind": "surface", "height": 0.07},
}
# Props that stand in front of the people (the others stand behind them).
FRONT_NEW_PROPS: FrozenSet[str] = frozenset({"desk"})


def _unit_sizes() -> Dict[str, Tuple[float, float]]:
    plain = lambda color, strength=1.0: color
    return {name: (drawer(plain, False)[1], drawer(plain, False)[2]) for name, drawer in MORE_DRAWERS.items()}


UNIT_SIZE: Dict[str, Tuple[float, float]] = _unit_sizes()  # width and height of each new prop at scale 1

# ---- poses ------------------------------------------------------------------------------------

# vocabulary pose id -> (drawn pose, confidence, face to use with it, what is different). A pose
# that is drawn as itself has confidence 1.0 and no face.
POSE_ART: Dict[str, Tuple[str, float, Optional[str], str]] = {
    "stand": ("stand", 1.0, None, ""), "raised": ("raised", 1.0, None, ""), "run": ("run", 1.0, None, ""),
    "sit_chair": ("sit_chair", 1.0, None, ""), "sit_floor": ("sit_floor", 1.0, None, ""), "sit_window": ("sit_window", 1.0, None, ""),
    "talk_gesture": ("talk_gesture", 1.0, None, ""), "point_finger": ("point_finger", 1.0, None, ""),
    "think_chin": ("think_chin", 1.0, None, ""), "fold_arms": ("fold_arms", 1.0, None, ""), "shrug": ("shrug", 1.0, None, ""),
    "write_type": ("write_type", 1.0, None, ""), "hold_phone": ("hold_phone", 1.0, None, ""),
    "walk_side": ("walk", 0.90, None, "walking seen from the front, not from the side"),
    "laugh": ("stand", 0.70, "happy", "standing with a happy face"),
    "cry": ("stand", 0.70, "sad", "standing with a sad face"),
}  # turn_back (back view) has no picture yet

FACES: Tuple[str, ...] = ("neutral", "happy", "sad", "angry", "fearful", "surprised", "tense", "calm", "hopeful",
                          "determined", "pensive", "tired", "worried", "proud", "smile")

# ---- metaphors --------------------------------------------------------------------------------

DRAWN_METAPHORS: FrozenSet[str] = frozenset(METAPHOR_DRAWERS)

# ---- helpers ----------------------------------------------------------------------------------


def location_art(vocab_id: str) -> Optional[Tuple[str, float, str]]:
    """(drawer, confidence, what is different) for a vocabulary place, or None when it has no picture."""
    if vocab_id in LOCATION_ART:
        return LOCATION_ART[vocab_id], 1.0, ""
    if vocab_id in LOCATION_CLOSE:
        return LOCATION_CLOSE[vocab_id]
    return None


def art_level(kind: str, vocab_id: str) -> str:
    """'exact', 'close' or 'none' for one id of the vocabulary (what the editor shows next to it)."""
    if kind == "locations":
        if vocab_id in LOCATION_ART:
            return "exact"
        return "close" if vocab_id in LOCATION_CLOSE else "none"
    if kind == "props":
        return "exact" if vocab_id in DRAWN_PROPS or vocab_id in SKY_PROPS else "none"
    if kind == "poses":
        entry = POSE_ART.get(vocab_id)
        return "none" if entry is None else ("exact" if entry[1] >= 1.0 else "close")
    if kind == "expressions":
        return "exact" if vocab_id in FACES else "none"
    if kind == "metaphors":
        return "exact" if vocab_id in DRAWN_METAPHORS else "none"
    return "exact"


def similar_places(vocab, wanted: str, limit: int = 3) -> List[Tuple[str, float]]:
    """Drawn places that share tags with `wanted`, best first, each with a confidence of at most 0.5.

    These are only offered as choices: a number under 0.6 never draws on its own.
    """
    entry = vocab.get("locations", wanted)
    if entry is None or not entry.tags:
        return []
    mine, scored = set(entry.tags), []
    for other in vocab.entries("locations"):
        if other.id == wanted or other.id not in LOCATION_ART:
            continue
        theirs = set(other.tags)
        overlap = len(mine & theirs) / max(len(mine | theirs), 1)
        if overlap > 0:
            scored.append((other.id, round(0.2 + 0.3 * overlap, 2)))
    scored.sort(key=lambda item: (-item[1], item[0]))
    return scored[:limit]


def kit_summary(vocab) -> Dict[str, Dict[str, int]]:
    """For each kind: how many vocabulary ids have their own picture, a close one, or none."""
    summary: Dict[str, Dict[str, int]] = {}
    for kind in ("locations", "props", "poses", "expressions", "metaphors"):
        counts = {"exact": 0, "close": 0, "none": 0}
        for entry in vocab.entries(kind):
            counts[art_level(kind, entry.id)] += 1
        counts["total"] = sum(counts.values())
        summary[kind] = counts
    return summary
