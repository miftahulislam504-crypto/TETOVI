"""Small props, each drawn with its base centred on (0, 0) and its height pointing up.

`draw_prop` returns (svg, width, height) in the prop's own units; the composer scales and
places it. `c` re-colours a daylight colour for the time of day; `lit` is true after dark.
"""
from typing import Callable, Optional, Tuple

from app.visual_engine.canvas import num
from app.visual_engine.colors import darken

Tone = Callable[..., str]


def _rect(x, y, w, h, fill, extra=""):
    return f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" fill="{fill}" {extra}/>'


def _circle(cx, cy, r, fill, extra=""):
    return f'<circle cx="{num(cx)}" cy="{num(cy)}" r="{num(r)}" fill="{fill}" {extra}/>'


def _poly(points, fill, extra=""):
    return f'<polygon points="{" ".join(f"{num(x)},{num(y)}" for x, y in points)}" fill="{fill}" {extra}/>'


def tree(c: Tone, lit: bool) -> Tuple[str, float, float]:
    leaf, shade = c("#4f8f46"), c("#3d7236")
    svg = (_rect(-11, -150, 22, 150, c("#6b4a2f"))
           + _circle(0, -215, 78, shade) + _circle(-50, -178, 56, leaf) + _circle(50, -178, 56, leaf)
           + _circle(0, -240, 56, leaf))
    return svg, 190, 290


def hut(c: Tone, lit: bool) -> Tuple[str, float, float]:
    window = "#ffd98a" if lit else c("#4a3322")
    svg = (_rect(-95, -110, 190, 110, c("#cfa86e")) + _poly([(-125, -105), (0, -215), (125, -105)], c("#8a6a3a"))
           + _rect(-22, -76, 44, 76, c("#4a3322")) + _rect(48, -84, 34, 32, window))
    return svg, 250, 215


def lantern(c: Tone, lit: bool) -> Tuple[str, float, float]:
    glass = "#ffd98a" if lit else c("#e8d9a8")
    glow = _circle(0, -36, 70, "#ffd98a", 'opacity="0.28"') if lit else ""
    svg = (glow + _rect(-16, -6, 32, 6, c("#3a3a3a")) + _rect(-14, -64, 28, 58, glass, f'stroke="{c("#3a3a3a")}" stroke-width="4"')
           + _rect(-18, -72, 36, 8, c("#3a3a3a")) + f'<path d="M-9,-72 Q0,-92 9,-72" fill="none" stroke="{c("#3a3a3a")}" stroke-width="4"/>')
    return svg, 70, 92


def lamp_post(c: Tone, lit: bool) -> Tuple[str, float, float]:
    pole = c("#2b2d33")
    glow = _circle(34, -292, 80, "#ffe9b0", 'opacity="0.25"') if lit else ""
    svg = (_rect(-8, -290, 16, 290, pole) + _rect(-14, -12, 28, 12, pole) + _rect(-8, -296, 56, 10, pole) + glow
           + _circle(34, -280, 14, "#ffe9b0" if lit else c("#d9d4c0")))
    return svg, 80, 310


def boat(c: Tone, lit: bool) -> Tuple[str, float, float]:
    hull = f'<path d="M-130,-34 Q0,12 130,-34 L108,-4 Q0,20 -108,-4 Z" fill="{c("#7a4f2e")}"/>'
    inner = f'<path d="M-124,-38 Q0,6 124,-38 L124,-34 Q0,12 -124,-34 Z" fill="{c("#a9774a")}"/>'
    return hull + inner + _rect(-4, -120, 8, 90, c("#6b4a2f")) + _poly([(4, -116), (4, -50), (62, -50)], c("#efe6d2")), 270, 125


def rock(c: Tone, lit: bool) -> Tuple[str, float, float]:
    svg = (_poly([(-70, 0), (-52, -44), (-10, -64), (38, -50), (72, 0)], c("#7a7e84"))
           + _poly([(-10, -64), (38, -50), (72, 0), (10, 0)], c("#6a6e74")))
    return svg, 150, 66


def fence(c: Tone, lit: bool) -> Tuple[str, float, float]:
    wood = c("#8a6240")
    posts = "".join(_rect(x - 8, -96, 16, 96, wood) for x in (-120, -60, 0, 60, 120))
    return posts + _rect(-130, -78, 260, 10, c("#a07a52")) + _rect(-130, -42, 260, 10, c("#a07a52")), 270, 96


def table(c: Tone, lit: bool) -> Tuple[str, float, float]:
    wood = c("#8a5f36")
    svg = (_rect(-100, -112, 200, 14, c("#a9774a")) + _rect(-90, -98, 12, 98, wood) + _rect(78, -98, 12, 98, wood)
           + _rect(-72, -96, 144, 8, darken(wood, 0.15)))
    return svg, 205, 112


def campfire(c: Tone, lit: bool) -> Tuple[str, float, float]:
    log = c("#5a3e29")
    flame = (_poly([(-26, -10), (-4, -78), (6, -40), (20, -64), (30, -10)], "#e8702a")
             + _poly([(-12, -10), (2, -52), (10, -30), (18, -10)], "#ffd24a"))
    glow = _circle(0, -36, 110, "#ffb347", 'opacity="0.22"')
    logs = (f'<rect x="-50" y="-14" width="100" height="14" rx="7" fill="{log}" transform="rotate(8)"/>'
            f'<rect x="-50" y="-14" width="100" height="14" rx="7" fill="{log}" transform="rotate(-8)"/>')
    return glow + flame + logs, 110, 80


def flowers(c: Tone, lit: bool) -> Tuple[str, float, float]:
    parts = []
    for x, h, color in ((-40, 52, "#e86f8e"), (-14, 66, "#f2c94c"), (14, 48, "#ffffff"), (42, 60, "#9b6fd6")):
        parts.append(f'<line x1="{x}" y1="0" x2="{x}" y2="{-h}" stroke="{c("#3d7a3a")}" stroke-width="4"/>')
        parts.append(_circle(x, -h, 11, c(color, 0.6)) + _circle(x, -h, 4, c("#f2c94c", 0.6)))
    return "".join(parts), 110, 78


PROP_DRAWERS = {
    "tree": tree, "hut": hut, "lantern": lantern, "lamp_post": lamp_post, "boat": boat,
    "rock": rock, "fence": fence, "table": table, "campfire": campfire, "flowers": flowers,
}

# Props drawn in front of the characters; the rest stand behind them.
FRONT_PROPS = {"flowers", "rock"}


def draw_prop(prop_id: str, c: Tone, lit: bool, state: Optional[str] = None) -> Tuple[str, float, float]:
    """One prop. `state` is read by the props that have one (the wall clock's time, as "H:MM")."""
    drawer = PROP_DRAWERS.get(prop_id)
    if drawer is None:  # the props of Phase 11 live in props_more.py, which imports this module
        from app.visual_engine.props_more import MORE_DRAWERS
        drawer = MORE_DRAWERS[prop_id]
    return drawer(c, lit, state) if prop_id == "wall_clock" else drawer(c, lit)
