"""Props added in Phase 11 (update plan v2, 11.5).

Same contract as props.py: each drawer is `(c, lit) -> (svg, width, height)` with its base centred on
(0, 0) and its height pointing up, so the composer can scale and place it. `c` re-colours a daylight
colour for the time of day and `lit` is true after dark. `wall_clock` also takes `state`, the time it
shows, as "H:MM".

Where each prop stands (floor, wall, on a surface), how big it is and which places already draw it
into their background is not decided here: see registry.py.
"""
import math
from typing import Callable, Dict, Optional, Tuple

from app.visual_engine.canvas import num
from app.visual_engine.colors import darken
from app.visual_engine.places import shelf_svg
from app.visual_engine.props import Tone, _circle, _poly, _rect

Drawn = Tuple[str, float, float]


def desk(c: Tone, lit: bool) -> Drawn:
    top, leg = c("#a9774a"), c("#7a5535")
    svg = (_rect(-130, -120, 260, 14, top) + _rect(-118, -106, 12, 106, leg) + _rect(106, -106, 12, 106, leg)
           + _rect(-100, -104, 120, 44, c("#8a5f36")) + _rect(-92, -96, 104, 14, c("#a07a52")) + _rect(-92, -78, 104, 14, c("#a07a52"))
           + _circle(-40, -89, 4, c("#d9b45a")) + _circle(-40, -71, 4, c("#d9b45a")))
    return svg, 260, 120


def chair(c: Tone, lit: bool) -> Drawn:
    wood, dark = c("#8a6240"), c("#6b4a2f")
    svg = (_rect(-34, -150, 68, 76, dark) + _rect(-42, -78, 84, 12, wood) + _rect(-38, -66, 9, 66, dark) + _rect(29, -66, 9, 66, dark))
    return svg, 84, 150


def laptop(c: Tone, lit: bool) -> Drawn:
    screen = "#9fd4ff" if lit else c("#8fc4ee")
    svg = (_poly([(-56, 0), (56, 0), (62, -8), (-62, -8)], c("#9aa0a8")) + _rect(-50, -78, 100, 72, c("#2b2f38"))
           + _rect(-44, -72, 88, 60, screen, 'opacity="0.95"') + _rect(-44, -72, 88, 8, "#ffffff", 'opacity="0.18"'))
    return svg, 124, 80


def book(c: Tone, lit: bool) -> Drawn:
    svg = (_rect(-36, -18, 72, 18, c("#3f6ea3")) + _rect(-33, -15, 68, 12, c("#efe6d2")) + _rect(-36, -18, 6, 18, c("#2f5380"))
           + _rect(-26, -13, 30, 3, c("#d8a63a")))
    return svg, 72, 18


def notebook(c: Tone, lit: bool) -> Drawn:
    page = c("#f4f0e4")
    svg = (_poly([(-44, 0), (0, -5), (0, -15), (-40, -12)], page) + _poly([(44, 0), (0, -5), (0, -15), (40, -12)], c("#e8e2d0"))
           + _rect(-1.5, -15, 3, 10, c("#8a8478"))
           + "".join(f'<line x1="{num(-34 + k * 4)}" y1="{num(-4 - k * 1.8)}" x2="{num(-6)}" y2="{num(-7 - k * 1.2)}" stroke="#9aa0a8" stroke-width="1.4"/>' for k in range(3)))
    return svg, 90, 15


def pen(c: Tone, lit: bool) -> Drawn:
    svg = _rect(-36, -7, 72, 7, c("#2f5380")) + _poly([(36, -7), (50, -3.5), (36, 0)], c("#d9b45a")) + _rect(-36, -7, 12, 7, c("#c23b32"))
    return svg, 86, 7


def phone(c: Tone, lit: bool) -> Drawn:
    svg = _rect(-14, -50, 28, 50, "#23262d") + _rect(-11, -46, 22, 40, "#8fd0ff" if lit else "#9fb8d4") + _rect(-4, -49, 8, 2, "#4a4d55")
    return svg, 28, 50


def tea_cup(c: Tone, lit: bool) -> Drawn:
    cup = c("#f2efe6")
    steam = "".join(f'<path d="M{x},-38 q-6,-9 0,-17 t0,-17" fill="none" stroke="#ffffff" stroke-width="3" stroke-linecap="round" opacity="0.6"/>' for x in (-8, 6))
    svg = (f'<ellipse cx="0" cy="-2" rx="30" ry="6" fill="{c("#d9d2c0")}"/>'
           + f'<path d="M-20,-34 h40 l-5,30 h-30 z" fill="{cup}"/>' + f'<ellipse cx="0" cy="-34" rx="20" ry="5" fill="{c("#a9774a")}"/>'
           + f'<path d="M20,-30 q16,2 10,16 q-3,6 -12,4" fill="none" stroke="{cup}" stroke-width="5"/>' + steam)
    return svg, 62, 56


def bench(c: Tone, lit: bool) -> Drawn:
    wood, dark = c("#8a6240"), c("#5e4128")
    svg = (_rect(-110, -62, 220, 12, wood) + _rect(-110, -96, 220, 12, wood) + _rect(-100, -84, 8, 24, dark) + _rect(92, -84, 8, 24, dark)
           + _rect(-96, -50, 10, 50, dark) + _rect(86, -50, 10, 50, dark))
    return svg, 220, 96


def backpack(c: Tone, lit: bool) -> Drawn:
    svg = (f'<rect x="-34" y="-86" width="68" height="86" rx="22" fill="{c("#c23b32")}"/>'
           + f'<rect x="-24" y="-46" width="48" height="30" rx="8" fill="{c("#9c2d26")}"/>' + _rect(-26, -60, 52, 5, c("#e8c53d"))
           + f'<path d="M-34,-70 q-14,30 0,56" fill="none" stroke="{c("#7a1f1a")}" stroke-width="7"/>')
    return svg, 82, 86


def suitcase(c: Tone, lit: bool) -> Drawn:
    svg = (f'<rect x="-46" y="-80" width="92" height="76" rx="10" fill="{c("#7a4f32")}"/>' + _rect(-46, -48, 92, 5, c("#4a3322"))
           + f'<path d="M-16,-80 v-14 h32 v14" fill="none" stroke="{c("#2b2320")}" stroke-width="6"/>' + _rect(-6, -52, 12, 10, c("#d9b45a"))
           + _rect(-38, -4, 10, 4, c("#2b2320")) + _rect(28, -4, 10, 4, c("#2b2320")))
    return svg, 92, 98


def sofa(c: Tone, lit: bool) -> Drawn:
    body, dark = c("#8a5a4a"), c("#7a4c3e")
    svg = (_rect(-140, -118, 280, 76, body) + _rect(-160, -78, 36, 78, dark) + _rect(124, -78, 36, 78, dark) + _rect(-124, -76, 248, 54, c("#a06a57"))
           + _rect(-140, -22, 8, 22, c("#3a2a20")) + _rect(132, -22, 8, 22, c("#3a2a20")))
    return svg, 320, 118


def certificate(c: Tone, lit: bool) -> Drawn:
    svg = (_rect(-44, -62, 88, 62, c("#6a4c30")) + _rect(-38, -56, 76, 50, c("#f4f0e4"))
           + "".join(_rect(-28, -46 + k * 8, 56 - (k % 2) * 16, 3, "#9aa0a8") for k in range(4)) + _circle(24, -14, 8, c("#c23b32")))
    return svg, 88, 62


def bus(c: Tone, lit: bool) -> Drawn:
    body = c("#d8a63a")
    windows = "".join(_rect(-170 + k * 70, -128, 56, 44, "#9fd4ff" if lit else c("#a9c4dd")) for k in range(5))
    svg = (f'<rect x="-210" y="-150" width="420" height="120" rx="16" fill="{body}"/>' + _rect(-210, -62, 420, 10, c("#b5483a")) + windows
           + _rect(150, -128, 48, 70, "#9fd4ff" if lit else c("#a9c4dd")) + _circle(-130, -24, 28, c("#23262d")) + _circle(130, -24, 28, c("#23262d"))
           + _circle(-130, -24, 12, c("#9aa0a8")) + _circle(130, -24, 12, c("#9aa0a8")) + _rect(192, -46, 14, 12, "#ffe9b0" if lit else c("#efe3c2")))
    return svg, 420, 170


def rickshaw(c: Tone, lit: bool) -> Drawn:
    hood, frame = c("#c23b32"), c("#2b2d33")
    svg = (_circle(-62, -34, 34, "none", f'stroke="{frame}" stroke-width="7"') + _circle(62, -34, 34, "none", f'stroke="{frame}" stroke-width="7"')
           + _rect(-72, -92, 120, 40, c("#e8c53d")) + f'<path d="M-76,-92 q10,-70 90,-74 l16,0 l0,70 z" fill="{hood}"/>'
           + _rect(-80, -56, 8, 24, frame) + _poly([(48, -56), (96, -92), (104, -86), (56, -50)], frame) + _circle(98, -92, 8, frame))
    return svg, 190, 170


def cng(c: Tone, lit: bool) -> Drawn:
    body = c("#3f8f5a")
    svg = (f'<rect x="-100" y="-120" width="200" height="82" rx="26" fill="{body}"/>' + _rect(-60, -146, 130, 30, c("#2f6f45"))
           + _rect(10, -112, 70, 36, "#9fd4ff" if lit else c("#a9c4dd")) + _rect(-96, -62, 192, 8, c("#e8c53d"))
           + _circle(-62, -24, 24, c("#23262d")) + _circle(66, -24, 24, c("#23262d")) + _circle(-62, -24, 9, c("#9aa0a8")) + _circle(66, -24, 9, c("#9aa0a8"))
           + _rect(92, -86, 12, 10, "#ffe9b0" if lit else c("#efe3c2")))
    return svg, 210, 146


def signboard(c: Tone, lit: bool) -> Drawn:
    svg = (_rect(-6, -170, 12, 170, c("#4a4d55")) + _rect(-62, -178, 124, 66, c("#e8c53d"), f'stroke="{c("#7a5535")}" stroke-width="6"')
           + _rect(-44, -160, 88, 8, c("#3a3a3a"), 'opacity="0.7"') + _rect(-34, -142, 68, 8, c("#3a3a3a"), 'opacity="0.5"'))
    return svg, 124, 180


def mirror(c: Tone, lit: bool) -> Drawn:
    svg = (f'<rect x="-42" y="-190" width="84" height="170" rx="40" fill="{c("#7a5535")}"/>'
           + f'<rect x="-34" y="-182" width="68" height="154" rx="34" fill="{c("#cfe3ee")}"/>' + _poly([(-20, -170), (-6, -170), (14, -110), (0, -110)], "#ffffff", 'opacity="0.35"')
           + _rect(-30, -22, 8, 22, c("#5e4128")) + _rect(22, -22, 8, 22, c("#5e4128")))
    return svg, 84, 190


def wall_clock(c: Tone, lit: bool, state: Optional[str] = None) -> Drawn:
    hour, minute = 10, 10
    if state and ":" in state:
        try:
            hour, minute = int(state.split(":")[0]) % 12, int(state.split(":")[1])
        except ValueError:
            pass
    hour_angle = math.radians((hour + minute / 60) * 30 - 90)
    minute_angle = math.radians(minute * 6 - 90)
    ink = "#2a2220"
    ticks = "".join(f'<line x1="{num(36 * math.cos(math.radians(k * 30)))}" y1="{num(-45 + 36 * math.sin(math.radians(k * 30)))}" '
                    f'x2="{num(40 * math.cos(math.radians(k * 30)))}" y2="{num(-45 + 40 * math.sin(math.radians(k * 30)))}" stroke="{ink}" stroke-width="3"/>' for k in range(12))
    svg = (_circle(0, -45, 44, c("#5e4128")) + _circle(0, -45, 38, c("#f4f0e4")) + ticks
           + f'<line x1="0" y1="-45" x2="{num(20 * math.cos(hour_angle))}" y2="{num(-45 + 20 * math.sin(hour_angle))}" stroke="{ink}" stroke-width="5" stroke-linecap="round"/>'
           + f'<line x1="0" y1="-45" x2="{num(30 * math.cos(minute_angle))}" y2="{num(-45 + 30 * math.sin(minute_angle))}" stroke="{ink}" stroke-width="3.5" stroke-linecap="round"/>'
           + _circle(0, -45, 4, ink))
    return svg, 90, 90


def lamp(c: Tone, lit: bool) -> Drawn:
    shade = "#ffe9b0" if lit else c("#efe3c2")
    glow = _circle(0, -200, 110, "#ffd28a", 'opacity="0.25"') if lit else ""
    svg = (glow + _rect(-4, -190, 8, 190, c("#4a4d55")) + _rect(-26, -10, 52, 10, c("#4a4d55"))
           + _poly([(-40, -190), (40, -190), (24, -236), (-24, -236)], shade))
    return svg, 80, 236


def bed(c: Tone, lit: bool) -> Drawn:
    svg = (_rect(-160, -150, 320, 150, c("#7a5535")) + _rect(-150, -70, 300, 50, c("#f2efe6")) + _rect(-150, -58, 300, 42, c("#4f78b5"))
           + _rect(-150, -64, 300, 10, c("#3d6296")) + f'<ellipse cx="-96" cy="-76" rx="52" ry="12" fill="{c("#ffffff")}"/>'
           + _rect(-160, -24, 14, 24, c("#5e4128")) + _rect(146, -24, 14, 24, c("#5e4128")))
    return svg, 320, 150


def window_frame(c: Tone, lit: bool) -> Drawn:
    view = "#16204a" if lit else "#8fc4ee"
    svg = (_rect(-80, -190, 160, 190, c("#7a5a3a")) + _rect(-68, -178, 136, 166, view)
           + (_circle(36, -140, 14, "#e8eefc") if lit else "") + _rect(-4, -178, 8, 166, c("#7a5a3a")) + _rect(-68, -98, 136, 8, c("#7a5a3a"))
           + _rect(-92, -12, 184, 12, c("#6a4c30")))
    return svg, 184, 190


def bookshelf(c: Tone, lit: bool) -> Drawn:
    return shelf_svg(-110, -300, 220, 300, 4, "prop", c), 220, 300


def chalkboard(c: Tone, lit: bool) -> Drawn:
    svg = (_rect(-150, -190, 300, 180, c("#7a5535")) + _rect(-140, -180, 280, 160, c("#2f5a4a")) + _rect(-150, -10, 300, 10, c("#5e4128"))
           + '<path d="M-110,-130 q40,-26 90,0 t80,10" fill="none" stroke="#f2efe6" stroke-width="5" stroke-linecap="round" opacity="0.7"/>'
           + '<path d="M-100,-80 h120" fill="none" stroke="#f2efe6" stroke-width="5" stroke-linecap="round" opacity="0.6"/>')
    return svg, 300, 190


def curtain(c: Tone, lit: bool) -> Drawn:
    color = c("#b5655a")
    svg = (_rect(-45, -250, 90, 250, color) + "".join(_rect(-45 + k * 22 + 6, -250, 5, 250, darken(color, 0.2), 'opacity="0.55"') for k in range(4))
           + _rect(-56, -262, 112, 12, c("#5a3e29")))
    return svg, 112, 262


def door(c: Tone, lit: bool) -> Drawn:
    svg = (_rect(-58, -236, 116, 236, c("#5e4128")) + _rect(-50, -228, 100, 224, c("#7a5535")) + _rect(-38, -212, 76, 84, c("#6a4a2c")) + _rect(-38, -112, 76, 96, c("#6a4a2c"))
           + _circle(36, -112, 7, c("#d9b45a")))
    return svg, 116, 236


MORE_DRAWERS: Dict[str, Callable[..., Drawn]] = {
    "desk": desk, "chair": chair, "laptop": laptop, "book": book, "notebook": notebook, "pen": pen, "phone": phone,
    "tea_cup": tea_cup, "bench": bench, "backpack": backpack, "suitcase": suitcase, "sofa": sofa, "certificate": certificate,
    "bus": bus, "rickshaw": rickshaw, "cng": cng, "signboard": signboard, "mirror": mirror, "wall_clock": wall_clock,
    "lamp": lamp, "bed": bed, "window_frame": window_frame, "bookshelf": bookshelf, "chalkboard": chalkboard,
    "curtain": curtain, "door": door,
}
