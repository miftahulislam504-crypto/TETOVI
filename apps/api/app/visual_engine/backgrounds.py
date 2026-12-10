"""Layered background drawings.

Each background is a function `ctx -> {layer: svg}` that returns up to five layers, back to
front: sky, far, mid, ground, fore. `fore` is drawn in front of the characters. Everything
is drawn over the frame plus its margin, so the camera can move without exposing an edge.
Shapes depend only on the background id (the random generator is seeded with it), so a
place looks the same in every scene that uses it; only the lighting and framing change.
"""
import random
from dataclasses import dataclass
from typing import Callable, Dict, List, Tuple

from app.visual_engine.canvas import num
from app.visual_engine.colors import darken
from app.visual_engine.palette import Lighting, tone

LAYERS = ("sky", "far", "mid", "ground", "fore")


@dataclass
class Ctx:
    seed: str
    w: int
    h: int
    mx: float
    my: float
    horizon: float
    feet: float
    light: Lighting

    @property
    def x0(self) -> float:
        return -self.mx

    @property
    def x1(self) -> float:
        return self.w + self.mx

    @property
    def y0(self) -> float:
        return -self.my

    @property
    def y1(self) -> float:
        return self.h + self.my

    @property
    def span(self) -> float:
        return self.w + 2 * self.mx

    def rand(self, name: str) -> random.Random:
        return random.Random(f"{self.seed}:{name}")

    def c(self, color: str, strength: float = 1.0) -> str:
        """A daylight colour, re-coloured for the time of day."""
        return tone(color, self.light, strength)


# ---- small drawing helpers --------------------------------------------------------------


def rect(x, y, w, h, fill, extra: str = "") -> str:
    return f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" fill="{fill}" {extra}/>'


def circle(cx, cy, r, fill, extra: str = "") -> str:
    return f'<circle cx="{num(cx)}" cy="{num(cy)}" r="{num(r)}" fill="{fill}" {extra}/>'


def ellipse(cx, cy, rx, ry, fill, extra: str = "") -> str:
    return f'<ellipse cx="{num(cx)}" cy="{num(cy)}" rx="{num(rx)}" ry="{num(ry)}" fill="{fill}" {extra}/>'


def poly(points: List[Tuple[float, float]], fill, extra: str = "") -> str:
    data = " ".join(f"{num(x)},{num(y)}" for x, y in points)
    return f'<polygon points="{data}" fill="{fill}" {extra}/>'


def vgradient(gid: str, top: str, bottom: str) -> str:
    return (f'<linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient>')


def ridge(ctx: Ctx, name: str, color: str, base: float, amp: float, step: float = 240,
          jagged: bool = False, bottom: float = None) -> Tuple[str, List[Tuple[float, float]]]:
    """A band of hills (smooth) or mountains (jagged) whose lowest edge is `bottom`."""
    rng = ctx.rand(name)
    bottom = ctx.y1 if bottom is None else bottom
    points, x = [], ctx.x0
    while x <= ctx.x1 + step:
        points.append((x, base - amp * (0.25 + 0.75 * rng.random())))
        x += step * (0.7 + 0.6 * rng.random())
    if jagged:
        outline = [(ctx.x0, bottom)] + points + [(points[-1][0], bottom)]
        return poly(outline, color), points
    parts = [f"M{num(ctx.x0)},{num(bottom)} L{num(points[0][0])},{num(points[0][1])}"]
    for (x_a, y_a), (x_b, y_b) in zip(points, points[1:]):
        parts.append(f"Q{num(x_a)},{num(y_a)} {num((x_a + x_b) / 2)},{num((y_a + y_b) / 2)}")
    parts.append(f"L{num(points[-1][0])},{num(points[-1][1])} L{num(points[-1][0])},{num(bottom)} Z")
    return f'<path d="{" ".join(parts)}" fill="{color}"/>', points


def round_tree(ctx: Ctx, x: float, base: float, size: float, leaf: str = "#4f8f46") -> str:
    trunk = ctx.c("#6b4a2f")
    crown, shade = ctx.c(leaf), ctx.c(darken(leaf, 0.22))
    return (
        rect(x - size * 0.06, base - size * 0.55, size * 0.12, size * 0.55, trunk)
        + circle(x, base - size * 0.78, size * 0.34, shade)
        + circle(x - size * 0.2, base - size * 0.66, size * 0.26, crown)
        + circle(x + size * 0.2, base - size * 0.66, size * 0.26, crown)
        + circle(x, base - size * 0.86, size * 0.26, crown)
    )


def pine_tree(ctx: Ctx, x: float, base: float, size: float, leaf: str = "#2f6a45") -> str:
    trunk, crown, shade = ctx.c("#5a3e29"), ctx.c(leaf), ctx.c(darken(leaf, 0.25))
    parts = [rect(x - size * 0.035, base - size * 0.16, size * 0.07, size * 0.16, trunk)]
    for i in range(4):
        top = base - size * (0.28 + i * 0.2)
        spread = size * (0.30 - i * 0.05)
        parts.append(poly([(x, top - size * 0.3), (x - spread, top + size * 0.1), (x + spread, top + size * 0.1)],
                          crown if i % 2 == 0 else shade))
    return "".join(parts)


def hut(ctx: Ctx, x: float, base: float, size: float) -> str:
    wall, roof, dark = ctx.c("#cfa86e"), ctx.c("#8a6a3a"), ctx.c("#4a3322")
    return (
        rect(x - size * 0.5, base - size * 0.5, size, size * 0.5, wall)
        + poly([(x - size * 0.66, base - size * 0.48), (x, base - size * 1.05), (x + size * 0.66, base - size * 0.48)], roof)
        + rect(x - size * 0.11, base - size * 0.34, size * 0.22, size * 0.34, dark)
        + rect(x + size * 0.22, base - size * 0.36, size * 0.18, size * 0.16, dark)
    )


def sky(ctx: Ctx, clouds: bool = True) -> str:
    """Gradient, sun or moon, stars and clouds."""
    light = ctx.light
    parts = [
        "<defs>" + vgradient("g-sky", light.sky_top, light.sky_bottom) + "</defs>",
        rect(ctx.x0, ctx.y0, ctx.span, ctx.horizon - ctx.y0 + ctx.h * 0.12, "url(#g-sky)"),
    ]
    rng = ctx.rand("sky")
    if light.stars:
        for _ in range(46):
            parts.append(circle(rng.uniform(ctx.x0, ctx.x1), rng.uniform(ctx.y0, ctx.horizon * 0.8),
                                rng.choice((1.4, 1.8, 2.4)), "#ffffff", f'opacity="{rng.choice((0.5, 0.7, 0.9))}"'))
    if light.sun:
        cx, cy = ctx.w * light.sun_x, ctx.horizon * light.sun_y
        parts.append(
            '<defs><radialGradient id="g-glow"><stop offset="0" stop-color="' + light.sun + '" stop-opacity="0.55"/>'
            '<stop offset="1" stop-color="' + light.sun + '" stop-opacity="0"/></radialGradient></defs>'
        )
        parts.append(circle(cx, cy, 230 if not light.moon else 150, "url(#g-glow)"))
        parts.append(circle(cx, cy, 46 if light.moon else 66, light.sun))
        if light.moon:
            parts.append(circle(cx + 14, cy - 8, 8, "#cfd8ee", 'opacity="0.7"'))
            parts.append(circle(cx - 12, cy + 12, 5, "#cfd8ee", 'opacity="0.7"'))
    if clouds:
        cloud_color = tone("#ffffff", light, 0.9)
        for _ in range(5):
            cx, cy = rng.uniform(ctx.x0, ctx.x1), rng.uniform(ctx.y0 + ctx.h * 0.12, ctx.horizon * 0.62)
            size = rng.uniform(70, 130)
            parts.append(
                f'<g opacity="0.85">{ellipse(cx, cy, size * 1.4, size * 0.34, cloud_color)}'
                f'{ellipse(cx - size * 0.5, cy - size * 0.18, size * 0.6, size * 0.32, cloud_color)}'
                f'{ellipse(cx + size * 0.35, cy - size * 0.24, size * 0.7, size * 0.36, cloud_color)}</g>'
            )
    return "".join(parts)


def ground(ctx: Ctx, gid: str, top: str, bottom: str, start: float = None) -> str:
    y = ctx.horizon if start is None else start
    return ("<defs>" + vgradient(gid, ctx.c(top), ctx.c(bottom)) + "</defs>"
            + rect(ctx.x0, y, ctx.span, ctx.y1 - y, f"url(#{gid})"))


def grass_tufts(ctx: Ctx, name: str, color: str, count: int, height: float, y: float) -> str:
    rng = ctx.rand(name)
    fill = ctx.c(color)
    parts = []
    for _ in range(count):
        x = rng.uniform(ctx.x0, ctx.x1)
        tall = rng.uniform(height * 0.5, height)
        parts.append(poly([(x - 9, y), (x + rng.uniform(-6, 6), y - tall), (x + 9, y)], fill))
    return "".join(parts)


# ---- the ten backgrounds ----------------------------------------------------------------


def field(ctx: Ctx) -> Dict[str, str]:
    hills_far, _ = ridge(ctx, "field-far", ctx.c("#98bfa6"), ctx.horizon + 10, 120, bottom=ctx.horizon + 40)
    hills_mid, _ = ridge(ctx, "field-mid", ctx.c("#79a86a"), ctx.horizon + 30, 60, step=300, bottom=ctx.horizon + 60)
    rng = ctx.rand("field-trees")
    trees = "".join(round_tree(ctx, rng.uniform(ctx.x0, ctx.x1), ctx.horizon + 28, rng.uniform(70, 110))
                    for _ in range(7))
    return {
        "sky": sky(ctx), "far": hills_far, "mid": hills_mid + trees,
        "ground": ground(ctx, "g-field", "#86b85f", "#4f8a3c"),
        "fore": grass_tufts(ctx, "field-fore", "#3d7230", 34, 64, ctx.h + 6),
    }


def village(ctx: Ctx) -> Dict[str, str]:
    hills, _ = ridge(ctx, "village-far", ctx.c("#9cc0a2"), ctx.horizon + 8, 100, bottom=ctx.horizon + 40)
    rng = ctx.rand("village-huts")
    scene, x = [], ctx.x0 + 140
    while x < ctx.x1:
        scene.append(hut(ctx, x, ctx.horizon + rng.uniform(34, 70), rng.uniform(120, 170)))
        scene.append(round_tree(ctx, x + rng.uniform(110, 170), ctx.horizon + 50, rng.uniform(90, 140)))
        x += rng.uniform(380, 520)
    path = (f'<path d="M{num(ctx.w * 0.42)},{num(ctx.horizon + 30)} L{num(ctx.w * 0.58)},{num(ctx.horizon + 30)} '
            f'L{num(ctx.x1)},{num(ctx.y1)} L{num(ctx.x0)},{num(ctx.y1)} Z" fill="{ctx.c("#c9a66b")}" opacity="0.85"/>')
    return {
        "sky": sky(ctx), "far": hills, "mid": "".join(scene),
        "ground": ground(ctx, "g-village", "#88b860", "#5b9143") + path,
        "fore": grass_tufts(ctx, "village-fore", "#3d7230", 30, 70, ctx.h + 6),
    }


def forest(ctx: Ctx) -> Dict[str, str]:
    rng = ctx.rand("forest-trees")
    far = "".join(pine_tree(ctx, rng.uniform(ctx.x0, ctx.x1), ctx.horizon + 20, rng.uniform(230, 330), "#285a3e")
                  for _ in range(22))
    mid = "".join(pine_tree(ctx, rng.uniform(ctx.x0, ctx.x1), ctx.horizon + 70, rng.uniform(340, 470), "#2f6a45")
                  for _ in range(11))
    rays = "".join(poly([(x, ctx.y0), (x + 90, ctx.y0), (x + 330, ctx.horizon + 60), (x + 150, ctx.horizon + 60)],
                        "#fff6c8", 'opacity="0.07"') for x in (ctx.w * 0.18, ctx.w * 0.52, ctx.w * 0.8))
    trunk = ctx.c("#4a3425")
    fore = (rect(-40, ctx.y0, 150, ctx.y1 - ctx.y0, trunk)
            + rect(ctx.w - 110, ctx.y0, 150, ctx.y1 - ctx.y0, trunk)
            + grass_tufts(ctx, "forest-fore", "#244d2c", 30, 90, ctx.h + 6))
    return {
        "sky": sky(ctx, clouds=False), "far": far, "mid": mid + rays,
        "ground": ground(ctx, "g-forest", "#456f3f", "#2d4f2c", ctx.horizon + 40), "fore": fore,
    }


def _wave_lines(ctx: Ctx, name: str, top: float, bottom: float, count: int, color: str) -> str:
    rng = ctx.rand(name)
    parts = []
    for _ in range(count):
        x, y = rng.uniform(ctx.x0, ctx.x1), rng.uniform(top, bottom)
        length = rng.uniform(50, 130) * (0.6 + 0.8 * (y - top) / max(bottom - top, 1))
        parts.append(f'<path d="M{num(x)},{num(y)} q{num(length / 4)},-8 {num(length / 2)},0 t{num(length / 2)},0" '
                     f'fill="none" stroke="{color}" stroke-width="3" stroke-linecap="round" opacity="0.4"/>')
    return "".join(parts)


def _bank_edge(ctx: Ctx, name: str, y: float, amp: float, color: str) -> str:
    """Ground below a wavy edge at `y`, down to the bottom of the frame."""
    rng = ctx.rand(name)
    xs = [ctx.x0 + i * ctx.span / 8 for i in range(9)]
    pts = [(x, y + rng.uniform(-amp, amp)) for x in xs]
    d = [f"M{num(pts[0][0])},{num(pts[0][1])}"]
    for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
        d.append(f"Q{num(xa)},{num(ya)} {num((xa + xb) / 2)},{num((ya + yb) / 2)}")
    d.append(f"L{num(ctx.x1)},{num(pts[-1][1])} L{num(ctx.x1)},{num(ctx.y1)} L{num(ctx.x0)},{num(ctx.y1)} Z")
    return f'<path d="{" ".join(d)}" fill="{color}"/>'


def river(ctx: Ctx) -> Dict[str, str]:
    hills, _ = ridge(ctx, "river-far", ctx.c("#9cc0a6"), ctx.horizon + 4, 100, bottom=ctx.horizon + 30)
    rng = ctx.rand("river-trees")
    trees = "".join(round_tree(ctx, rng.uniform(ctx.x0, ctx.x1), ctx.horizon + 26, rng.uniform(70, 120))
                    for _ in range(9))
    far_bank = rect(ctx.x0, ctx.horizon + 8, ctx.span, ctx.h * 0.05, ctx.c("#6f9a4f"))
    water_top, water_bottom = ctx.horizon + ctx.h * 0.05, ctx.feet - ctx.h * 0.09
    water = ("<defs>" + vgradient("g-water", ctx.c("#7fb0cc"), ctx.c("#3f6f8f")) + "</defs>"
             + rect(ctx.x0, water_top, ctx.span, ctx.y1 - water_top, "url(#g-water)")
             + _wave_lines(ctx, "river-waves", water_top + 10, water_bottom - 10, 22, ctx.c("#ffffff", 0.7)))
    near = _bank_edge(ctx, "river-bank", water_bottom, 14, ctx.c("#79a456"))
    return {
        "sky": sky(ctx), "far": hills, "mid": trees + far_bank,
        "ground": water + near,
        "fore": grass_tufts(ctx, "river-fore", "#3d7230", 26, 80, ctx.h + 6),
    }


def sea(ctx: Ctx) -> Dict[str, str]:
    water_bottom = ctx.feet - ctx.h * 0.10
    sea_layer = ("<defs>" + vgradient("g-sea", ctx.c("#6fb6d6"), ctx.c("#2f6f9a")) + "</defs>"
                 + rect(ctx.x0, ctx.horizon, ctx.span, ctx.y1 - ctx.horizon, "url(#g-sea)")
                 + _wave_lines(ctx, "sea-waves", ctx.horizon + 14, water_bottom - 8, 30, ctx.c("#ffffff", 0.8)))
    foam = _bank_edge(ctx, "sea-foam", water_bottom - 10, 12, ctx.c("#f4f1e6"))
    sand = _bank_edge(ctx, "sea-sand", water_bottom + 6, 10, ctx.c("#e8d3a2"))
    rng = ctx.rand("sea-palms")
    palms = ""
    for x in (ctx.w * 0.07, ctx.w * 0.93):
        trunk, frond = ctx.c("#7a5a3a"), ctx.c("#3f8a4a")
        top = ctx.horizon - 150
        palms += (f'<path d="M{num(x)},{num(water_bottom)} Q{num(x + 30)},{num((water_bottom + top) / 2)} {num(x + 10)},{num(top)}" '
                  f'fill="none" stroke="{trunk}" stroke-width="16" stroke-linecap="round"/>')
        for angle in (-70, -30, 10, 50, 90):
            palms += (f'<ellipse cx="{num(x + 10)}" cy="{num(top)}" rx="80" ry="14" fill="{frond}" '
                      f'transform="rotate({angle} {num(x + 10)} {num(top)}) translate(60 0)"/>')
    return {
        "sky": sky(ctx), "far": "", "mid": palms,
        "ground": sea_layer + foam + sand,
        "fore": "".join(ellipse(rng.uniform(ctx.x0, ctx.x1), ctx.h - rng.uniform(10, 60), rng.uniform(14, 26), 9,
                                ctx.c("#c9b88e")) for _ in range(9)),
    }


def mountain(ctx: Ctx) -> Dict[str, str]:
    layers = []
    for index, (color, base, amp, step) in enumerate((("#9fb3c8", 0, 330, 380), ("#7e95a8", 40, 250, 320),
                                                      ("#5f7a6a", 90, 170, 260))):
        shape, peaks = ridge(ctx, f"mountain-{index}", ctx.c(color), ctx.horizon + base, amp, step, jagged=True,
                             bottom=ctx.horizon + base + 120)
        snow = ""
        if index < 2:
            for x, y in peaks:
                depth = (ctx.horizon + base - y) * 0.22
                snow += poly([(x, y), (x - depth * 0.7, y + depth), (x - depth * 0.2, y + depth * 0.8),
                              (x + depth * 0.2, y + depth), (x + depth * 0.7, y + depth * 0.85)],
                             ctx.c("#f4f7fb"))
        layers.append(shape + snow)
    rng = ctx.rand("mountain-pines")
    pines = "".join(pine_tree(ctx, rng.uniform(ctx.x0, ctx.x1), ctx.horizon + 90, rng.uniform(150, 230)) for _ in range(14))
    rocks = "".join(ellipse(rng.uniform(ctx.x0, ctx.x1), ctx.h - rng.uniform(0, 60), rng.uniform(40, 90),
                            rng.uniform(22, 40), ctx.c("#6f7378")) for _ in range(6))
    return {
        "sky": sky(ctx), "far": layers[0] + layers[1], "mid": layers[2] + pines,
        "ground": ground(ctx, "g-mountain", "#6f8b5a", "#4d6642", ctx.horizon + 60), "fore": rocks,
    }


def _windows(ctx: Ctx, x: float, top: float, width: float, height: float, name: str) -> str:
    rng = ctx.rand(name)
    lit = ctx.light.stars or ctx.light.dark > 0.08
    parts = []
    cols, rows = max(2, int(width // 46)), max(2, int(height // 62))
    for row in range(rows):
        for col in range(cols):
            on = lit and rng.random() < 0.55
            color = ctx.c("#ffd98a", 0.0) if on else ctx.c("#a9c4dd", 0.8)
            parts.append(rect(x + 14 + col * (width - 28) / cols, top + 22 + row * (height - 40) / rows,
                              (width - 28) / cols - 12, (height - 40) / rows - 18, color))
    return "".join(parts)


def city_street(ctx: Ctx) -> Dict[str, str]:
    rng = ctx.rand("city-far")
    far, x = [], ctx.x0
    while x < ctx.x1:
        width, height = rng.uniform(90, 170), rng.uniform(160, 330)
        far.append(rect(x, ctx.horizon + 10 - height, width, height, ctx.c("#8d9db3")))
        x += width + rng.uniform(0, 14)
    rng = ctx.rand("city-mid")
    mid, x = [], ctx.x0 - 40
    palette = ("#6b7b93", "#a07a5e", "#7d8aa0", "#9b6b5a", "#7a8a78")
    while x < ctx.x1:
        width, height = rng.uniform(190, 280), rng.uniform(300, 480)
        top = ctx.horizon + 70 - height
        mid.append(rect(x, top, width, height, ctx.c(rng.choice(palette))) + _windows(ctx, x, top, width, height, f"w{int(x)}"))
        x += width + rng.uniform(6, 30)
    curb_y = ctx.feet - ctx.h * 0.08
    road_top = ctx.horizon + 70
    road = ("<defs>" + vgradient("g-road", ctx.c("#565963"), ctx.c("#3f424a")) + "</defs>"
            + rect(ctx.x0, road_top, ctx.span, curb_y - road_top, "url(#g-road)")
            + "".join(rect(ctx.x0 + i * 230, (road_top + curb_y) / 2, 120, 10, ctx.c("#e8e4d0")) for i in range(int(ctx.span // 230) + 1))
            + rect(ctx.x0, curb_y, ctx.span, 10, ctx.c("#c7c5bd"))
            + rect(ctx.x0, curb_y + 10, ctx.span, ctx.y1 - curb_y - 10, ctx.c("#a9a7a0")))
    post, glow = ctx.c("#2b2d33"), ctx.light.stars or ctx.light.dark > 0.08
    fore = ""
    for x in (ctx.w * 0.05, ctx.w * 0.9):
        fore += rect(x - 8, ctx.horizon - 260, 16, ctx.y1 - ctx.horizon + 260, post)
        fore += rect(x - 8, ctx.horizon - 266, 70, 12, post) + circle(x + 62, ctx.horizon - 250, 16, "#ffe9b0" if glow else ctx.c("#d9d4c0"))
        if glow:
            fore += circle(x + 62, ctx.horizon - 250, 90, "#ffe9b0", 'opacity="0.18"')
    return {"sky": sky(ctx), "far": "".join(far), "mid": "".join(mid), "ground": road, "fore": fore}


def interior_room(ctx: Ctx) -> Dict[str, str]:
    floor_y = ctx.horizon + ctx.h * 0.05
    wall = ("<defs>" + vgradient("g-wall", ctx.c("#e2cfae"), ctx.c("#c9b08a")) + "</defs>"
            + rect(ctx.x0, ctx.y0, ctx.span, floor_y - ctx.y0, "url(#g-wall)")
            + rect(ctx.x0, floor_y - 70, ctx.span, 70, ctx.c("#b69a72"))
            + rect(ctx.x0, floor_y - 74, ctx.span, 8, ctx.c("#8a6f4d")))
    wx, wy, ww, wh = ctx.w * 0.14, floor_y - ctx.h * 0.52, ctx.w * 0.16, ctx.h * 0.32
    window = ("<defs>" + vgradient("g-view", ctx.light.sky_top, ctx.light.sky_bottom) + "</defs>"
              + rect(wx - 14, wy - 14, ww + 28, wh + 28, ctx.c("#7a5a3a"))
              + rect(wx, wy, ww, wh, "url(#g-view)")
              + rect(wx + ww / 2 - 4, wy, 8, wh, ctx.c("#7a5a3a")) + rect(wx, wy + wh / 2 - 4, ww, 8, ctx.c("#7a5a3a"))
              + rect(wx - 24, wy + wh + 14, ww + 48, 14, ctx.c("#6a4c30")))
    frame = (rect(ctx.w * 0.5 - 70, floor_y - ctx.h * 0.46, 140, 100, ctx.c("#6a4c30"))
             + rect(ctx.w * 0.5 - 60, floor_y - ctx.h * 0.46 + 10, 120, 80, ctx.c("#a9c7b4")))
    door = (rect(ctx.w * 0.76, floor_y - ctx.h * 0.50, ctx.w * 0.1, ctx.h * 0.50, ctx.c("#7a5535"))
            + circle(ctx.w * 0.76 + ctx.w * 0.1 - 18, floor_y - ctx.h * 0.25, 7, ctx.c("#d9b45a")))
    planks = "".join(rect(ctx.x0, floor_y + i * (ctx.y1 - floor_y) / 7 * (0.6 + i * 0.12), ctx.span, 3, ctx.c("#8a5f36"))
                     for i in range(7))
    floor = ("<defs>" + vgradient("g-floor", ctx.c("#b8864f"), ctx.c("#8f6439")) + "</defs>"
             + rect(ctx.x0, floor_y, ctx.span, ctx.y1 - floor_y, "url(#g-floor)") + planks
             + ellipse(ctx.w * 0.5, ctx.feet + 16, ctx.w * 0.3, ctx.h * 0.06, ctx.c("#a84f45"), 'opacity="0.85"'))
    warm = ""
    if ctx.light.stars or ctx.light.dark > 0.08:
        warm = ("<defs><radialGradient id=\"g-lamp\"><stop offset=\"0\" stop-color=\"#ffd28a\" stop-opacity=\"0.45\"/>"
                "<stop offset=\"1\" stop-color=\"#ffd28a\" stop-opacity=\"0\"/></radialGradient></defs>"
                + ellipse(ctx.w * 0.5, ctx.feet - ctx.h * 0.2, ctx.w * 0.42, ctx.h * 0.45, "url(#g-lamp)"))
    return {"sky": wall, "far": window + frame, "mid": door, "ground": floor, "fore": warm}


def desert(ctx: Ctx) -> Dict[str, str]:
    mesas = "".join(poly([(x, ctx.horizon + 20), (x + 40, ctx.horizon - 90), (x + 230, ctx.horizon - 90), (x + 290, ctx.horizon + 20)],
                         ctx.c("#c9946a")) for x in (ctx.w * 0.1, ctx.w * 0.68))
    dunes_far, _ = ridge(ctx, "desert-far", ctx.c("#e6cb93"), ctx.horizon + 30, 90, step=420, bottom=ctx.horizon + 80)
    dunes_mid, _ = ridge(ctx, "desert-mid", ctx.c("#dcb97a"), ctx.horizon + 70, 70, step=360, bottom=ctx.horizon + 120)
    rng = ctx.rand("desert-ripples")
    ripples = "".join(
        f'<path d="M{num(x)},{num(y)} q40,-10 80,0 t80,0" fill="none" stroke="{ctx.c("#b98f55")}" stroke-width="3" opacity="0.5"/>'
        for x, y in ((rng.uniform(ctx.x0, ctx.x1), rng.uniform(ctx.horizon + 130, ctx.y1)) for _ in range(18)))
    cactus_color = ctx.c("#4d7a4a")
    fore = ""
    for x, size in ((ctx.w * 0.07, 1.0), (ctx.w * 0.93, 0.8)):
        h = 190 * size
        fore += (rect(x - 14, (ctx.h + 10) - h, 28, h, cactus_color)
                 + rect(x - 54, (ctx.h + 10) - h * 0.65, 14, h * 0.32, cactus_color) + rect(x - 54, (ctx.h + 10) - h * 0.65, 40, 14, cactus_color)
                 + rect(x + 40, (ctx.h + 10) - h * 0.8, 14, h * 0.3, cactus_color) + rect(x + 14, (ctx.h + 10) - h * 0.8, 40, 14, cactus_color))
    return {
        "sky": sky(ctx, clouds=False), "far": mesas + dunes_far, "mid": dunes_mid,
        "ground": ground(ctx, "g-desert", "#e3c88e", "#c9a566", ctx.horizon + 90) + ripples, "fore": fore,
    }


def road(ctx: Ctx) -> Dict[str, str]:
    hills, _ = ridge(ctx, "road-far", ctx.c("#9cc0a6"), ctx.horizon + 6, 110, bottom=ctx.horizon + 30)
    vx, hy = ctx.w / 2, ctx.horizon + 8
    half = lambda t: 22 + (ctx.w * 0.6 - 22) * t
    pos = lambda t: hy + (ctx.y1 - hy) * t
    surface = poly([(vx - 22, hy), (vx + 22, hy), (vx + half(1.0), ctx.y1), (vx - half(1.0), ctx.y1)], ctx.c("#b8a07a"))
    edges = "".join(f'<line x1="{num(vx + s * 22)}" y1="{num(hy)}" x2="{num(vx + s * half(1.0))}" y2="{num(ctx.y1)}" '
                    f'stroke="{ctx.c("#8d7650")}" stroke-width="5"/>' for s in (-1, 1))
    dashes = "".join(rect(vx - (4 + 8 * t) / 2, pos(t), 4 + 8 * t, 8 + 60 * t, ctx.c("#efe6c8"))
                     for t in ((i / 7) ** 2 for i in range(1, 7)))
    trees = ""
    for i in range(9):
        t = (i / 9) ** 1.6 * 0.8 + 0.04
        for side in (-1, 1):
            trees += round_tree(ctx, vx + side * (half(t) + 90 + 260 * t), pos(t), 70 + 330 * t)
    posts = "".join(rect(x, ctx.h - 140, 14, 160, ctx.c("#6b4a2f")) + rect(x - 40, ctx.h - 110, 94, 10, ctx.c("#8a6240"))
                    for x in (ctx.w * 0.03, ctx.w * 0.94))
    return {
        "sky": sky(ctx), "far": hills, "mid": trees,
        "ground": ground(ctx, "g-roadside", "#86b85f", "#4f8a3c") + surface + edges + dashes,
        "fore": posts,
    }


BACKGROUND_DRAWERS: Dict[str, Callable[[Ctx], Dict[str, str]]] = {
    "field": field, "village": village, "forest": forest, "river": river, "sea": sea,
    "mountain": mountain, "city_street": city_street, "interior_room": interior_room,
    "desert": desert, "road": road,
}


def draw_background(background_id: str, ctx: Ctx) -> Dict[str, str]:
    drawer = BACKGROUND_DRAWERS.get(background_id)
    if drawer is None:  # the places of Phase 11 live in places.py, which imports this module
        from app.visual_engine.places import PLACE_DRAWERS
        drawer = PLACE_DRAWERS[background_id]
    layers = drawer(ctx)
    return {name: layers.get(name, "") for name in LAYERS}
