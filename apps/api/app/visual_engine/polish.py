"""Phase 13 polish: how characters arrive and leave, how a mood changes over a scene, bubbles, the opening punch-in.

Everything here is a pure function of time and plain data, like the rig: a frame can be drawn on its own, in any
order, on any machine. The renderer reads the scene's `polish` plan (made by `plan_polish`, stored in the package)
and passes the moment it is drawing; nothing is carried from one frame to the next.

What the plan holds (all of it derived from the story, never invented):

    enter   characters that are in this scene but not in the one before: they come in from the nearest side
    exit    characters that are in this scene but not in the next one: they leave towards the nearest side
    bubbles [{type, icon, character_id, start, end}] on the video's clock, from the question and exclamation
            marks of the lines the voice speaks
    hook    true for the first scene: the picture starts a little closer and settles (the opening punch-in)

A bubble holds a symbol (? ! ...) and never words: any text in the picture is the person's own writing and goes
through the subtitle font (see cards in captions.py).
"""
import math
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from app.visual_engine.motion import ease

ARRIVAL_SECONDS = 0.9      # time a new character takes to walk in
DEPARTURE_SECONDS = 0.9    # and to walk out, ending when the scene's picture ends
TRAVEL_SHARE = 0.20        # of the frame width, the distance walked
SETTLE_SECONDS = 0.55      # a character who sits down dips a little and settles
SETTLE_DEPTH = 7.0         # drawing units
GLANCE_SECONDS = 0.9
HOOK_SECONDS = 1.2         # the opening punch-in
HOOK_EXTRA_SCALE = 0.20    # the first picture starts this much closer than it ends
BUBBLE_POP_SECONDS = 0.28
BUBBLE_SHOW_SECONDS = 1.9
SITTING_POSES = frozenset({"sit_chair", "sit_floor", "sit_window", "write_type"})
MARKS = {"?": "question", "!": "exclaim"}


# ---- the plan ----------------------------------------------------------------------------------------------------

def plan_staging(present: Sequence[str], previous: Optional[Sequence[str]], following: Optional[Sequence[str]]) -> dict:
    """Who arrives and who leaves. The first scene has nobody arriving and the last nobody leaving: a story does not
    open with a walk-in nor end with everyone walking out."""
    enter = [c for c in present if previous is not None and c not in previous]
    leave = [c for c in present if following is not None and c not in following]
    return {"enter": enter, "exit": leave}


def bubbles_from_lines(lines: Iterable[dict], on_screen: Sequence[str], *, main_character: Optional[str]) -> List[dict]:
    """A symbol bubble for each spoken line that ends with a question or exclamation mark.

    `lines` are the voice track of the scene (`kind`, `speaker_id`, `text`, `start`, `end`, absolute seconds).
    Dialogue: a speech bubble over the speaker, as the line begins. Narration: a thought bubble over the main
    character, as the last words are spoken. Nothing is drawn for a character who is not in the picture."""
    out: List[dict] = []
    for line in lines:
        text = (line.get("text") or "").rstrip()
        icon = MARKS.get(text[-1:]) if text else None
        if icon is None:
            continue
        if line.get("kind") == "dialogue":
            who, kind = line.get("speaker_id"), "speech"
            start = float(line["start"])
        else:
            who, kind = main_character, "thought"
            start = max(float(line["start"]), float(line["end"]) - BUBBLE_SHOW_SECONDS)
        if who not in on_screen:
            continue
        out.append({"type": kind, "icon": icon, "character_id": who, "start": round(start, 3),
                    "end": round(min(float(line["end"]) + 0.6, start + BUBBLE_SHOW_SECONDS), 3)})
    return out


def plan_polish(present: Sequence[str], previous: Optional[Sequence[str]], following: Optional[Sequence[str]], *,
                first: bool, lines: Iterable[dict], on_screen: Sequence[str], main_character: Optional[str]) -> dict:
    staging = plan_staging(present, previous, following)
    return {"enter": staging["enter"], "exit": staging["exit"], "hook": bool(first),
            "bubbles": bubbles_from_lines(lines, on_screen, main_character=main_character)}


# ---- characters --------------------------------------------------------------------------------------------------

def _nearest_side(x: float, width: float) -> float:
    """-1 for the left edge, +1 for the right."""
    return -1.0 if x < width / 2 else 1.0


def stage_state(person: dict, polish: Optional[dict], scene_time: float, scene_seconds: float, width: float) -> dict:
    """`{dx, dy, walking}` for one character at one moment: how far they are from their place (dy is down), and
    whether they are walking to get there. `scene_time` is seconds since the scene came on screen."""
    state = {"dx": 0.0, "dy": 0.0, "walking": False}
    if not polish:
        return state
    cid, pose = person["id"], person.get("pose", "stand")
    sitting = pose in SITTING_POSES
    side = _nearest_side(person["x"], width)
    if cid in polish.get("enter", []):
        if sitting:
            if scene_time < SETTLE_SECONDS:
                state["dy"] = SETTLE_DEPTH * math.sin(math.pi * ease(scene_time / SETTLE_SECONDS))
        elif scene_time < ARRIVAL_SECONDS:
            state["dx"] = side * TRAVEL_SHARE * width * (1.0 - ease(scene_time / ARRIVAL_SECONDS))
            state["walking"] = True
    if cid in polish.get("exit", []) and not sitting:
        into = scene_time - (scene_seconds - DEPARTURE_SECONDS)
        if into > 0:
            state["dx"] = side * TRAVEL_SHARE * width * ease(into / DEPARTURE_SECONDS)
            state["walking"] = True
    return state


def glance(seed_phase: float, t: float) -> float:
    """Head turn in degrees: now and then the head swings a few degrees to one side and back. Quiet moments only
    matter, so the caller adds it only when the character is not speaking. `seed_phase` is 0..1, per character."""
    period = 5.0 + 3.0 * seed_phase
    into = (t + period * seed_phase) % period
    if into > GLANCE_SECONDS:
        return 0.0
    direction = 1.0 if int((t + period * seed_phase) // period) % 2 == 0 else -1.0
    return direction * 7.0 * math.sin(math.pi * into / GLANCE_SECONDS)


# ---- camera and mood ---------------------------------------------------------------------------------------------

def hook_scale(polish: Optional[dict], scene_time: float) -> float:
    """Extra camera scale for the opening punch-in: the first picture of the video starts closer, then settles."""
    if not polish or not polish.get("hook") or scene_time >= HOOK_SECONDS:
        return 1.0
    return 1.0 + HOOK_EXTRA_SCALE * (1.0 - ease(scene_time / HOOK_SECONDS))


def shake(emotion: str, t: float) -> Tuple[float, float]:
    """A small camera tremble for fear: a few pixels, not a blur."""
    if emotion != "fearful":
        return 0.0, 0.0
    return (3.2 * math.sin(2 * math.pi * 9.0 * t) + 1.4 * math.sin(2 * math.pi * 14.3 * t + 1.0),
            2.4 * math.sin(2 * math.pi * 11.0 * t + 2.0))


def mood_layers(emotion: str, progress: float, t: float, width: int, height: int) -> Dict[str, object]:
    """What changes during the scene, on top of the fixed tint and vignette of the emotion:

        wash      (color, opacity) laid over the picture: sadness drains the colour as the scene goes on
        glow      opacity of a warm light rising from the top: hope brightens
        vignette  extra darkening at the edges (tense: a slow pulse)
    """
    progress = max(0.0, min(1.0, progress))
    out: Dict[str, object] = {"wash": None, "glow": 0.0, "vignette": 0.0}
    if emotion == "sad":
        out["wash"] = ("#7f8794", round(0.14 * ease(progress), 4))
    elif emotion == "hopeful":
        out["glow"] = round(0.26 * ease(progress), 4)
    elif emotion == "tense":
        out["vignette"] = round(0.05 * (0.5 + 0.5 * math.sin(2 * math.pi * 0.8 * t)), 4)
    return out


def mood_svg(emotion: str, progress: float, t: float, width: int, height: int, vignette_base: float) -> Tuple[str, float]:
    """(svg for the mood layers, the vignette strength to use). The svg goes just above the weather."""
    layers = mood_layers(emotion, progress, t, width, height)
    parts = []
    wash = layers["wash"]
    if wash and wash[1] > 0:
        parts.append(f'<rect width="{width}" height="{height}" fill="{wash[0]}" opacity="{wash[1]}"/>')
    glow = float(layers["glow"])
    if glow > 0:
        parts.append(f'<defs><radialGradient id="g-glow" cx="0.5" cy="0.0" r="0.9"><stop offset="0" stop-color="#ffe9a8" stop-opacity="1"/>'
                     f'<stop offset="1" stop-color="#ffe9a8" stop-opacity="0"/></radialGradient></defs>'
                     f'<rect width="{width}" height="{height}" fill="url(#g-glow)" opacity="{glow}"/>')
    return "".join(parts), round(min(0.9, vignette_base + float(layers["vignette"])), 4)


# ---- bubbles -----------------------------------------------------------------------------------------------------

def bubble_pop(start: float, end: float, t: float) -> float:
    """Scale of a bubble at video time `t`: 0 before it, a quick pop with a little overshoot, then 1, and a short
    shrink at the end."""
    if t < start or t >= end:
        return 0.0
    into = t - start
    if into < BUBBLE_POP_SECONDS:
        k = into / BUBBLE_POP_SECONDS
        return round(1.0 + 0.18 * math.sin(math.pi * k) - (1.0 - ease(k)), 4)
    left = end - t
    if left < 0.18:
        return round(max(0.0, left / 0.18), 4)
    return 1.0


def _icon(kind: str) -> str:
    """The symbol inside a bubble, drawn as shapes so that it needs no font. Centred on (0, 0), about 60 units tall."""
    if kind == "question":
        return ('<path d="M-17 -12 C-17 -34 17 -34 17 -14 C17 -2 3 -2 3 12" fill="none" stroke="#2b2b3a" stroke-width="9" '
                'stroke-linecap="round"/><circle cx="3" cy="29" r="6" fill="#2b2b3a"/>')
    if kind == "exclaim":
        return ('<path d="M0 -30 L0 8" stroke="#2b2b3a" stroke-width="11" stroke-linecap="round"/>'
                '<circle cx="0" cy="28" r="6.5" fill="#2b2b3a"/>')
    return '<circle cx="-18" cy="0" r="6" fill="#2b2b3a"/><circle cx="0" cy="0" r="6" fill="#2b2b3a"/><circle cx="18" cy="0" r="6" fill="#2b2b3a"/>'


def bubble_svg(bubble: dict, x: float, y: float, scale: float) -> str:
    """One bubble whose tail tip is at (x, y); `scale` is the pop (0 draws nothing). A thought bubble has a cloud and
    two small circles for a tail; a speech bubble has a rounded box and a pointed tail."""
    if scale <= 0:
        return ""
    body = _icon("question" if bubble["icon"] == "question" else "exclaim" if bubble["icon"] == "exclaim" else "dots")
    if bubble["type"] == "thought":
        shape = ('<g fill="#ffffff" stroke="#2b2b3a" stroke-width="5"><ellipse cx="0" cy="-92" rx="62" ry="50"/>'
                 '<circle cx="-30" cy="-34" r="11"/><circle cx="-14" cy="-14" r="6"/></g>'
)
    else:
        shape = ('<path d="M-60 -130 H60 Q74 -130 74 -116 V-62 Q74 -48 60 -48 H12 L-6 -14 L-12 -48 H-60 Q-74 -48 -74 -62 V-116 '
                 'Q-74 -130 -60 -130 Z" fill="#ffffff" stroke="#2b2b3a" stroke-width="5" stroke-linejoin="round"/>')
    return (f'<g data-bubble="{bubble["type"]}" transform="translate({x:.1f} {y:.1f}) scale({scale:.4f})">'
            f'{shape}<g transform="translate(0 -89) scale(0.95)">{body}</g></g>')


def active_bubbles(polish: Optional[dict], t: float) -> List[Tuple[dict, float]]:
    """(bubble, pop scale) for every bubble that is showing at video time `t`."""
    if not polish:
        return []
    out = []
    for item in polish.get("bubbles", []):
        scale = bubble_pop(float(item["start"]), float(item["end"]), t)
        if scale > 0:
            out.append((item, scale))
    return out
