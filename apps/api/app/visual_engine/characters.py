"""Character look and figure drawing.

A `CharacterProfile` is derived from the Character Bible alone, never from a scene, so a
character has the same look in every scene. Only the expression, pose and facing change
from scene to scene. The profile reads a fixed set of things from the bible text (age,
skin, hair colour and style, beard, glasses, hat, outfit shape and colours); anything else
in the text is not drawn.
"""
import re
from dataclasses import asdict, dataclass
from typing import Callable, Dict, Optional, Tuple

from app.visual_engine.canvas import num
from app.visual_engine.colors import COLOR_WORDS, color_hex, darken, find_colors, stable_choice
from app.visual_engine.poses import HOLDS, ON_FLOOR, POSE_JOINTS, SEAT_SHARE, SEATED, STRIDE

Tone = Callable[..., str]

AGE_CLASSES = ("child", "teen", "adult", "elder")
HAIR_STYLES = ("short", "long", "braids", "bun", "curly", "bald")
OUTFITS = ("trousers", "shorts", "dress", "long")

# leg, torso, head radius, shoulder half-width, hip half-width, arm length, arm width, leg width, neck
_DIMS: Dict[str, Tuple[float, ...]] = {
    "child": (100, 95, 38, 30, 24, 85, 14, 19, 8),
    "teen": (140, 120, 35, 36, 28, 112, 16, 22, 10),
    "adult": (160, 140, 34, 42, 32, 130, 18, 26, 12),
    "elder": (150, 135, 33, 40, 32, 124, 18, 25, 12),
}

_SKIN_TONES = ("#e0ac84", "#d9a074", "#c58c5e", "#b97d4f", "#a76c43")
_TOP_TONES = ("#3a6fb0", "#c23b32", "#4d8a4f", "#e8c53d", "#76479b", "#e07b2f", "#2f8686")
_BOTTOM_TONES = ("#233a63", "#7a4f32", "#4a4d55", "#6f7a3d")
_HAIR = {
    "black": "#1f1d1c", "brown": "#5a3b25", "grey": "#b6b6b6", "gray": "#b6b6b6", "white": "#d8d8d8",
    "silver": "#b6b6b6", "blond": "#d9b04a", "blonde": "#d9b04a", "golden": "#d9b04a",
    "red": "#9c3b24", "ginger": "#9c3b24", "কালো": "#1f1d1c", "সাদা": "#d8d8d8",
}


def _has(text: str, *words: str) -> bool:
    return any(re.search(rf"(?<![A-Za-z]){re.escape(w)}", text) for w in words if w.isascii()) or any(
        w in text for w in words if not w.isascii())


@dataclass(frozen=True)
class CharacterProfile:
    id: str
    name: str
    age_class: str
    skin: str
    hair_color: str
    hair_style: str
    beard: bool
    glasses: bool
    hat: Optional[str]  # hat colour, or None
    outfit: str
    top_color: str
    bottom_color: str

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(data: dict) -> "CharacterProfile":
        return CharacterProfile(**data)


def _age_class(character: dict) -> str:
    age_text = (character.get("age_description") or "").lower()
    digits = re.search(r"\d+", age_text)
    if digits:
        age = int(digits.group())
        return "child" if age <= 12 else "teen" if age <= 19 else "elder" if age >= 60 else "adult"
    text = " ".join(str(character.get(k) or "") for k in ("age_description", "role", "appearance")).lower()
    if _has(text, "elderly", "old ", "aged", "grandfather", "grandmother", "grandpa", "grandma", "বৃদ্ধ", "বুড়ো", "দাদু", "দাদি", "নানি"):
        return "elder"
    if _has(text, "teen", "adolescent", "কিশোর"):
        return "teen"
    if _has(text, "child", "kid", "little", "boy", "girl", "toddler", "baby", "শিশু", "খুকি", "খোকা"):
        return "child"
    return "adult"


def _skin(character: dict) -> str:
    text = f"{character.get('appearance') or ''} {character.get('distinctive_features') or ''}".lower()
    if _has(text, "fair", "pale", "light skin", "ফর্সা"):
        return "#f1c9a5"
    if _has(text, "dark skin", "dark-skinned", "dark complexion", "deep brown skin", "ebony"):
        return "#6b4423"
    if _has(text, "olive", "tan", "wheatish", "brown skin", "শ্যামলা"):
        return "#b97d4f"
    return stable_choice(f"skin:{character['id']}", _SKIN_TONES)


def _hair(character: dict, age: str) -> Tuple[str, str]:
    hair_text = (character.get("hair") or "").lower()
    appearance = (character.get("appearance") or "").lower()
    text = f"{hair_text} {appearance}"
    color = None
    for word in re.findall(r"[a-z]+|[\u0980-\u09FF]+", hair_text):
        if word in _HAIR:
            color = _HAIR[word]
            break
    if color is None:
        color = "#b6b6b6" if age == "elder" else "#241f1d"
    if _has(text, "bald", "shaved head", "টাক"):
        style = "bald"
    elif _has(text, "braid", "pigtail", "plait", "বেণী", "বিনুনি"):
        style = "braids"
    elif _has(text, "bun", "খোঁপা"):
        style = "bun"
    elif _has(text, "curly", "curl", "কোঁকড়া"):
        style = "curly"
    elif _has(hair_text, "long", "লম্বা") or _has(appearance, "long hair"):
        style = "long"
    else:
        style = "short"
    return color, style


def profile_from_bible(character: dict) -> CharacterProfile:
    """The look of one character, from its Character Bible entry (a Character as a dict)."""
    cid = character["id"]
    age = _age_class(character)
    hair_color, hair_style = _hair(character, age)
    clothing = (character.get("clothing") or "").lower()
    everything = " ".join(str(character.get(k) or "") for k in ("appearance", "distinctive_features", "hair", "clothing")).lower()

    if _has(clothing, "saree", "sari", "gown", "lungi", "dhoti", "robe", "শাড়ি", "লুঙ্গি", "ধুতি"):
        outfit = "long"
    elif _has(clothing, "dress", "frock", "skirt", "lehenga", "ফ্রক", "স্কার্ট"):
        outfit = "dress"
    elif _has(clothing, "shorts", "half pant", "হাফপ্যান্ট"):
        outfit = "shorts"
    else:
        outfit = "trousers"

    hair_words = set(find_colors(character.get("hair") or ""))
    clothing_colors = [w for w in find_colors(character.get("clothing") or "")]
    listed = [w for w in (character.get("colors") or []) if w.lower() in COLOR_WORDS and w.lower() not in hair_words]
    top = clothing_colors[0] if clothing_colors else (listed[0] if listed else None)
    bottom = clothing_colors[1] if len(clothing_colors) > 1 else (
        next((w for w in listed if w.lower() != (top or "").lower()), None))
    top_hex = color_hex(top) if top else stable_choice(f"top:{cid}", _TOP_TONES)
    bottom_hex = color_hex(bottom) if bottom else stable_choice(f"bottom:{cid}", _BOTTOM_TONES)

    hat = None
    hat_match = re.search(r"(?:(\w+)\s+)?(hat|cap|turban|topi|টুপি|পাগড়ি)", f"{clothing} {everything}")
    if hat_match:
        word = (hat_match.group(1) or "").lower()
        hat = color_hex(word) if word in COLOR_WORDS else "#8a6a3a"

    return CharacterProfile(
        id=cid, name=character.get("name") or cid, age_class=age, skin=_skin(character),
        hair_color=hair_color, hair_style=hair_style,
        beard=_has(everything, "beard", "moustache", "mustache", "দাড়ি", "গোঁফ"),
        glasses=_has(everything, "glasses", "spectacles", "চশমা"),
        hat=hat, outfit=outfit, top_color=top_hex, bottom_color=bottom_hex,
    )


def figure_height(age_class: str) -> float:
    leg, torso, head, _sh, _hip, _arm, _aw, _lw, neck = _DIMS[age_class]
    return leg + torso + neck + 2 * head + 14  # 14: room for hair


def figure_half_width(age_class: str) -> float:
    return _DIMS[age_class][3] + _DIMS[age_class][5] * 0.35  # shoulders plus a little arm


# (brow lift, inner brow dy, outer brow dy, eye ry, mouth)
_FACES: Dict[str, Tuple[float, float, float, float, str]] = {
    "neutral": (0, 0, 0, 6, "line"), "happy": (3, -1, -3, 4.2, "open_smile"), "sad": (2, -6, 2, 5.5, "frown"),
    "angry": (-1, 5, -3, 5, "tight"), "fearful": (7, -5, 0, 8, "oval"), "surprised": (9, -2, -2, 8.5, "round"),
    "tense": (0, 3, -1, 6, "wavy"), "calm": (1, 0, 1, 3.2, "soft"), "hopeful": (3, -3, 0, 6, "smile"),
    "determined": (-2, 4, -2, 5, "firm"),
    # Phase 11: the five faces the vocabulary has beyond the ten emotions.
    "pensive": (1, -4, 1, 5, "line"), "tired": (-1, -2, 3, 2.6, "line"), "worried": (4, -7, 1, 6.8, "wavy"),
    "proud": (3, -1, -2, 3.8, "smile"), "smile": (1, 0, -1, 5.2, "smile"),
}
_BLUSH = {"happy", "hopeful", "calm", "proud", "smile"}

_MOUTHS = {
    "line": '<path d="M-8,0 L8,0" fill="none" stroke="{ink}" stroke-width="3.5" stroke-linecap="round"/>',
    "open_smile": '<path d="M-12,-2 Q0,19 12,-2 Z" fill="#7a2f2f" stroke="{ink}" stroke-width="3" stroke-linejoin="round"/>',
    "frown": '<path d="M-11,5 Q0,-7 11,5" fill="none" stroke="{ink}" stroke-width="3.5" stroke-linecap="round"/>',
    "tight": '<path d="M-11,3 Q0,-2 11,3" fill="none" stroke="{ink}" stroke-width="4.5" stroke-linecap="round"/>',
    "oval": '<ellipse cx="0" cy="3" rx="7" ry="9" fill="#5a1f1f"/>',
    "round": '<ellipse cx="0" cy="4" rx="8" ry="11" fill="#5a1f1f"/>',
    "wavy": '<path d="M-10,2 Q-5,-2 0,2 T10,2" fill="none" stroke="{ink}" stroke-width="3.5" stroke-linecap="round"/>',
    "soft": '<path d="M-9,0 Q0,7 9,0" fill="none" stroke="{ink}" stroke-width="3.5" stroke-linecap="round"/>',
    "smile": '<path d="M-11,-1 Q0,10 11,-1" fill="none" stroke="{ink}" stroke-width="3.5" stroke-linecap="round"/>',
    "firm": '<path d="M-10,1 L8,1 L11,-1" fill="none" stroke="{ink}" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/>',
}

# Mouth shapes of speech, in the same units as _MOUTHS. The rig picks one per video frame; "rest"
# keeps the expression's own mouth, so a happy character who stops talking is still smiling.
_VISEMES = {
    "small": '<ellipse cx="0" cy="2" rx="6.5" ry="3.8" fill="#5a1f1f" stroke="{ink}" stroke-width="2.4"/>',
    "mid": '<ellipse cx="0" cy="3.5" rx="8.5" ry="7" fill="#5a1f1f" stroke="{ink}" stroke-width="2.6"/>'
           '<ellipse cx="0" cy="8" rx="4.6" ry="2.4" fill="#b85a5a"/>',
    "wide": '<path d="M-11,-1 Q0,-3 11,-1 Q10,17 0,18 Q-10,17 -11,-1 Z" fill="#6a2626" stroke="{ink}" '
            'stroke-width="2.8" stroke-linejoin="round"/><ellipse cx="0" cy="13" rx="5.6" ry="3" fill="#b85a5a"/>',
}

_FACING_DIRECTION = {"front": 0, "left": -1, "right": 1}


def _limb(x: float, top: float, width: float, length: float, sleeve: str, skin: str, sleeve_share: float,
          angle: float, pivot_y: float, elbow: float = 0.0, held: str = "") -> str:
    """An arm hanging from (x, pivot_y), rotated about its top. `elbow` bends the forearm about
    the end of the sleeve; 0 draws the arm exactly as a straight one."""
    sleeve_len = length * sleeve_share
    forearm = (
        f'<rect x="{num(x - width / 2)}" y="{num(top + sleeve_len - 8)}" width="{num(width * 0.86)}" height="{num(length - sleeve_len + 8)}" '
        f'rx="{num(width * 0.43)}" fill="{skin}" transform="translate({num(width * 0.07)} 0)"/>'
        f'<circle cx="{num(x)}" cy="{num(top + length + width * 0.18)}" r="{num(width * 0.62)}" fill="{skin}"/>'
    )
    if held == "phone":  # a phone across the hand, turned with the forearm
        hand_y = top + length + width * 0.18
        forearm += (f'<rect x="{num(x - 13)}" y="{num(hand_y - 8)}" width="26" height="16" rx="3" fill="#23262d"/>'
                    f'<rect x="{num(x - 10.5)}" y="{num(hand_y - 5.5)}" width="21" height="11" rx="1.5" fill="#8fd0ff"/>')
    if elbow:
        forearm = f'<g transform="rotate({num(elbow)} {num(x)} {num(top + sleeve_len)})">{forearm}</g>'
    return (
        f'<g transform="rotate({num(angle)} {num(x)} {num(pivot_y)})">'
        f'{forearm}'
        f'<rect x="{num(x - width / 2)}" y="{num(top)}" width="{num(width)}" height="{num(sleeve_len)}" rx="{num(width * 0.42)}" fill="{sleeve}"/>'
        f'</g>'
    )


def draw_figure(profile: CharacterProfile, expression: str, pose: str, facing: str, c: Tone,
                rig: Optional[dict] = None) -> str:
    """The character as an SVG fragment: feet at (0, 0), facing the viewer, height `figure_height`.

    `rig` (see rig.py) moves the joints, blinks the eyes and opens the mouth. Without it the
    figure is drawn in the fixed pose named by `pose`, exactly as before the rig existed.
    """
    rig = rig or {}
    leg, torso, hr, sh, hip, alen, aw, lw, neck = _DIMS[profile.age_class]
    s = hr / 34.0  # facial features scale with the head
    skin = c(profile.skin, 0.5)
    skin_shade = darken(skin, 0.14)
    top, bottom = c(profile.top_color, 0.5), c(profile.bottom_color, 0.5)
    shoe, hair = c("#2b2320", 0.5), c(profile.hair_color, 0.5)
    ink = "#2a2220"
    seated, on_floor = pose in SEATED, pose in ON_FLOOR
    if seated:
        leg = leg * SEAT_SHARE  # the hips are at seat height; what is left of the leg is the shin
    elif on_floor:
        leg = hip * 0.55
    hip_y, sh_y = -leg, -leg - torso
    head_cy = sh_y - neck - hr * 0.95
    rx, ry = hr * 0.88, hr
    direction = _FACING_DIRECTION.get(facing, 0)
    brow_lift, brow_in, brow_out, eye_ry, mouth = _FACES.get(expression, _FACES["neutral"])
    parts = [f'<ellipse cx="0" cy="0" rx="{num(hip * 1.9)}" ry="{num(9 * s)}" fill="#000000" opacity="0.22"/>']

    if seated:  # a plain chair under and behind the person
        wood, wood_dark = c("#8a6240", 0.5), c("#6b4a2f", 0.5)
        parts.append(
            f'<rect x="{num(-hip * 1.45)}" y="{num(sh_y + torso * 0.35)}" width="{num(hip * 2.9)}" height="{num(torso * 0.62)}" rx="8" fill="{wood_dark}"/>'
            f'<rect x="{num(-hip * 1.55)}" y="{num(hip_y + 6)}" width="{num(hip * 3.1)}" height="14" rx="5" fill="{wood}"/>'
            + "".join(f'<rect x="{num(side * hip * 1.3 - 4)}" y="{num(hip_y + 18)}" width="8" height="{num(-hip_y - 18)}" fill="{wood_dark}"/>'
                      for side in (-1, 1)))

    # hair behind the head and shoulders
    if profile.hair_style == "long":
        parts.append(f'<rect x="{num(-rx * 1.12)}" y="{num(head_cy - ry * 0.6)}" width="{num(rx * 2.24)}" '
                     f'height="{num(sh_y + 46 - (head_cy - ry * 0.6))}" rx="{num(rx * 0.6)}" fill="{hair}"/>')

    # legs
    stride = STRIDE.get(pose) or {"stand": (0, 0), "walk": (10, -2), "raised": (0, 0)}.get(pose, (0, 0))
    legs = ((-1, stride[0]), (1, stride[1] if pose in ("walk", "run") else 0))
    if "leg_l" in rig or "leg_r" in rig:  # the rig swings both legs; positive moves a foot outward
        legs = ((-1, rig.get("leg_l", 0.0)), (1, -rig.get("leg_r", 0.0)))
    leg_color = skin if profile.outfit in ("dress", "long") else bottom
    if seated:
        legs = ((-1, 0.0), (1, 0.0))  # sitting: the legs do not swing
    elif on_floor:  # cross-legged: two shins lying across the floor
        legs = ()
        for side in (-1, 1):
            shin_color = bottom if profile.outfit in ("trousers", "shorts") else skin
            parts.append(f'<rect x="{num(side * hip * 0.2 - hip * 1.25)}" y="{num(-lw * 0.95)}" width="{num(hip * 2.5)}" height="{num(lw * 0.95)}" '
                         f'rx="{num(lw * 0.45)}" fill="{shin_color}" transform="rotate({num(side * -5)} 0 {num(-lw * 0.5)})"/>'
                         f'<ellipse cx="{num(-side * hip * 1.0)}" cy="{num(-lw * 0.45)}" rx="{num(lw * 0.7)}" ry="{num(lw * 0.5)}" fill="{shoe}"/>')
    for side, rot in legs:
        cx = side * hip * 0.52
        covered = {"trousers": 1.0, "shorts": 0.42, "dress": 0.0, "long": 0.0}[profile.outfit]
        if seated:  # the thigh comes towards the viewer, so only its rounded end shows above the shin
            parts.append(f'<rect x="{num(cx - lw * 0.62)}" y="{num(hip_y - 6)}" width="{num(lw * 1.24)}" height="30" rx="{num(lw * 0.45)}" fill="{leg_color}"/>')
        parts.append(
            f'<g transform="rotate({num(rot)} {num(cx)} {num(hip_y)})">'
            f'<rect x="{num(cx - lw / 2)}" y="{num(hip_y)}" width="{num(lw)}" height="{num(leg - 4)}" rx="{num(lw * 0.3)}" fill="{skin}"/>'
            + (f'<rect x="{num(cx - lw / 2)}" y="{num(hip_y)}" width="{num(lw)}" height="{num((leg - 4) * covered)}" rx="{num(lw * 0.3)}" fill="{leg_color}"/>' if covered else "")
            + f'<ellipse cx="{num(cx)}" cy="-5" rx="{num(lw * 0.78)}" ry="7" fill="{shoe}"/></g>'
        )

    # torso, skirt
    body = [(-sh, sh_y), (sh, sh_y), (hip, hip_y), (-hip, hip_y)]
    poly = lambda pts, fill: (f'<polygon points="{" ".join(f"{num(x)},{num(y)}" for x, y in pts)}" fill="{fill}" '
                              f'stroke="{fill}" stroke-width="8" stroke-linejoin="round"/>')
    parts.append(poly(body, top))
    if profile.outfit in ("dress", "long"):
        hem_y = -leg * (0.5 if profile.outfit == "dress" else 0.1)
        flare = hip * (1.9 if profile.outfit == "dress" else 1.7)
        waist_y = sh_y + torso * 0.6
        parts.append(poly([(-hip * 0.95, waist_y), (hip * 0.95, waist_y), (flare, hem_y), (-flare, hem_y)], top))
    else:
        parts.append(f'<rect x="{num(-hip)}" y="{num(hip_y - 10)}" width="{num(hip * 2)}" height="10" fill="{darken(bottom, 0.3)}"/>')
    parts.append(f'<rect x="{num(-8 * s)}" y="{num(sh_y - neck - 3)}" width="{num(16 * s)}" height="{num(neck + 8)}" fill="{skin_shade}"/>')
    parts.append(f'<polygon points="{num(-12 * s)},{num(sh_y)} {num(12 * s)},{num(sh_y)} 0,{num(sh_y + 20 * s)}" fill="{skin_shade}"/>')

    # arms
    angles = {"stand": (5, -5), "walk": (22, -4), "raised": (5, -152)}.get(pose, (5, -5))
    arms = ((-1, angles[0], 0.0), (1, angles[1], 0.0))
    if pose in POSE_JOINTS and not rig:  # a pose of Phase 11, drawn at rest, through the same path as the rig
        rig = dict(POSE_JOINTS[pose])
    if any(key in rig for key in ("arm_l", "arm_r", "elbow_l", "elbow_r")):
        # Positive swings an arm outward and bends a forearm inward, on either side of the body.
        arms = ((-1, rig.get("arm_l", 5.0), -rig.get("elbow_l", 0.0)), (1, -rig.get("arm_r", 5.0), rig.get("elbow_r", 0.0)))
    for side, angle, bend in arms:
        parts.append(_limb(side * sh, sh_y + 2, aw, alen, top, skin, 0.5, angle, sh_y + 6, bend,
                           HOLDS.get(pose, "") if side == 1 else ""))

    # head: it, and everything drawn on it, turns about the neck when the rig tilts it
    figure, parts = parts, []
    shift = direction * 3
    parts.append(f'<circle cx="{num(-rx * 1.0 + shift)}" cy="{num(head_cy + 3)}" r="{num(hr * 0.2)}" fill="{skin_shade}"/>'
                 f'<circle cx="{num(rx * 1.0 + shift)}" cy="{num(head_cy + 3)}" r="{num(hr * 0.2)}" fill="{skin_shade}"/>')
    parts.append(f'<ellipse cx="{num(shift)}" cy="{num(head_cy)}" rx="{num(rx)}" ry="{num(ry)}" fill="{skin}"/>')
    cap = (f'<path d="M{num(-rx * 1.04 + shift)},{num(head_cy - ry * 0.12)} C{num(-rx * 1.14 + shift)},{num(head_cy - ry * 1.42)} '
           f'{num(rx * 1.14 + shift)},{num(head_cy - ry * 1.42)} {num(rx * 1.04 + shift)},{num(head_cy - ry * 0.12)} '
           f'C{num(rx * 0.7 + shift)},{num(head_cy - ry * 0.58)} {num(-rx * 0.7 + shift)},{num(head_cy - ry * 0.58)} '
           f'{num(-rx * 1.04 + shift)},{num(head_cy - ry * 0.12)} Z" fill="{hair}"/>')
    style = profile.hair_style
    if style != "bald":
        parts.append(cap)
    if style == "bun":
        parts.append(f'<circle cx="{num(shift)}" cy="{num(head_cy - ry * 1.12)}" r="{num(hr * 0.38)}" fill="{hair}"/>')
    elif style == "curly":
        for i in range(5):
            parts.append(f'<circle cx="{num(shift + (i - 2) * rx * 0.45)}" cy="{num(head_cy - ry * (0.98 - abs(i - 2) * 0.1))}" r="{num(hr * 0.26)}" fill="{hair}"/>')
    elif style == "braids":
        for side in (-1, 1):
            for j in range(4):
                parts.append(f'<ellipse cx="{num(shift + side * (rx + 6))}" cy="{num(head_cy + ry * 0.45 + j * 17 * s)}" '
                             f'rx="{num(8 * s)}" ry="{num(11 * s)}" fill="{hair}"/>')
            parts.append(f'<circle cx="{num(shift + side * (rx + 6))}" cy="{num(head_cy + ry * 0.45 + 4 * 17 * s)}" r="{num(5 * s)}" fill="{c("#c23b32", 0.5)}"/>')

    # face
    fx = shift + direction * hr * 0.18
    ey = head_cy - hr * 0.05
    face = [f'<g transform="translate({num(fx)} 0)">']
    for side in (-1, 1):
        ex = side * hr * 0.38
        blink = rig.get("blink", 0.0)
        face.append(f'<ellipse cx="{num(ex)}" cy="{num(ey)}" rx="{num(4.6 * s)}" ry="{num(eye_ry * s * (1 - 0.88 * blink))}" fill="{ink}"/>')
        if blink < 0.5:
            face.append(f'<circle cx="{num(ex + 1.5 * s)}" cy="{num(ey - 2 * s)}" r="{num(1.6 * s)}" fill="#ffffff"/>')
        inner_x, outer_x = side * hr * 0.14, side * hr * 0.62
        base = ey - 15 * s - brow_lift * s
        # `brow_in` and `brow_out` are written for the right-hand brow; negative is up.
        face.append(f'<path d="M{num(outer_x)},{num(base + brow_out * s)} L{num(inner_x)},{num(base + brow_in * s)}" '
                    f'fill="none" stroke="{hair if profile.hair_style != "bald" else darken(skin, 0.45)}" stroke-width="{num(4 * s)}" stroke-linecap="round"/>')
        if expression in _BLUSH:
            face.append(f'<circle cx="{num(side * hr * 0.62)}" cy="{num(ey + hr * 0.36)}" r="{num(7 * s)}" fill="#e57373" opacity="0.35"/>')
    face.append(f'<path d="M0,{num(ey + hr * 0.16)} q{num(4 * s)},{num(8 * s)} {num(-2 * s)},{num(10 * s)}" fill="none" '
                f'stroke="{skin_shade}" stroke-width="{num(3 * s)}" stroke-linecap="round"/>')
    mouth_svg = _VISEMES.get(rig.get("mouth", "rest"), _MOUTHS[mouth])
    face.append(f'<g transform="translate(0 {num(head_cy + hr * 0.52)}) scale({num(s)})">{mouth_svg.format(ink=ink)}</g>')
    if profile.glasses:
        face.append(f'<g fill="none" stroke="{ink}" stroke-width="{num(3 * s)}">'
                    f'<circle cx="{num(-hr * 0.38)}" cy="{num(ey)}" r="{num(11 * s)}"/><circle cx="{num(hr * 0.38)}" cy="{num(ey)}" r="{num(11 * s)}"/>'
                    f'<line x1="{num(-hr * 0.38 + 11 * s)}" y1="{num(ey)}" x2="{num(hr * 0.38 - 11 * s)}" y2="{num(ey)}"/></g>')
    face.append("</g>")
    parts.append("".join(face))
    if profile.beard:
        parts.append(f'<path d="M{num(-rx * 0.82 + fx)},{num(head_cy + ry * 0.3)} Q{num(-rx * 0.7 + fx)},{num(head_cy + ry * 1.32)} {num(fx)},{num(head_cy + ry * 1.3)} '
                     f'Q{num(rx * 0.7 + fx)},{num(head_cy + ry * 1.32)} {num(rx * 0.82 + fx)},{num(head_cy + ry * 0.3)} '
                     f'Q{num(rx * 0.5 + fx)},{num(head_cy + ry * 0.7)} {num(fx)},{num(head_cy + ry * 0.72)} '
                     f'Q{num(-rx * 0.5 + fx)},{num(head_cy + ry * 0.7)} {num(-rx * 0.82 + fx)},{num(head_cy + ry * 0.3)} Z" fill="{hair}"/>')
    if profile.hat:
        hat = c(profile.hat, 0.5)
        # The brim sits above the eyebrows, so the brows still show the expression.
        base = head_cy - ry * 0.58
        parts.append(f'<path d="M{num(-rx * 1.08 + shift)},{num(base)} Q{num(shift)},{num(head_cy - ry * 1.95)} {num(rx * 1.08 + shift)},{num(base)} Z" fill="{hat}"/>'
                     f'<rect x="{num(-rx * 1.28 + shift)}" y="{num(base - 3 * s)}" width="{num(rx * 2.56)}" height="{num(7 * s)}" rx="{num(3.5 * s)}" fill="{darken(hat, 0.2)}"/>')
    head = "".join(parts)
    tilt = rig.get("head", 0.0)
    if tilt:
        head = f'<g transform="rotate({num(tilt)} 0 {num(sh_y - neck * 0.4)})">{head}</g>'
    figure.append(head)
    lift = rig.get("lift", 0.0)
    if lift:  # the shadow (the first piece) stays on the ground
        return figure[0] + f'<g transform="translate(0 {num(-lift)})">' + "".join(figure[1:]) + "</g>"
    return "".join(figure)
