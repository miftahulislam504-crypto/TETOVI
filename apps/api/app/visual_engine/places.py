"""Backgrounds added in Phase 11 (update plan v2, 11.5): rooms and the places of a town or campus.

Same contract as backgrounds.py: each function takes a `Ctx` and returns up to five layers, drawn
from the id alone so a place looks the same in every scene. The ids here are drawer ids; which story
place uses which drawer is decided in registry.py, never here.

A room is lit by a lamp after dark, not by the sky, so its colours are toned at half strength
(`room`) and a warm glow is laid over it when the scene is at night.
"""
import random
from typing import Callable, Dict

from app.visual_engine.backgrounds import (
    Ctx, _windows, circle, ellipse, ground, grass_tufts, poly, rect, ridge, round_tree, sky, vgradient,
)
from app.visual_engine.canvas import num
from app.visual_engine.colors import darken

BOOK_COLORS = ("#b5483a", "#3f6ea3", "#d8a63a", "#4c8a5a", "#7a4f9a", "#d9d2c0", "#c27a3c", "#2f5d62")


def is_lit(ctx: Ctx) -> bool:
    return ctx.light.stars or ctx.light.dark > 0.08


def room(ctx: Ctx) -> Callable[..., str]:
    return lambda color, strength=0.55: ctx.c(color, strength)


def glow(ctx: Ctx, cx: float, cy: float, rx: float, ry: float, gid: str = "g-lamp", opacity: float = 0.45) -> str:
    if not is_lit(ctx):
        return ""
    return (f'<defs><radialGradient id="{gid}"><stop offset="0" stop-color="#ffd28a" stop-opacity="{opacity}"/>'
            f'<stop offset="1" stop-color="#ffd28a" stop-opacity="0"/></radialGradient></defs>'
            + ellipse(cx, cy, rx, ry, f"url(#{gid})"))


def shelf_svg(x: float, y: float, w: float, h: float, rows: int, seed: str, c: Callable[..., str],
              wood: str = "#7a5535") -> str:
    """A bookcase with its top-left corner at (x, y): a frame, planks and rows of books."""
    rng = random.Random(f"shelf:{seed}")
    frame, plank = c(wood), c(darken(wood, 0.18))
    parts = [rect(x, y, w, h, c(darken(wood, 0.35)))]
    row_h = (h - 16) / rows
    for row in range(rows):
        top = y + 8 + row * row_h
        bx = x + 10
        while bx < x + w - 22:
            bw, bh = rng.uniform(9, 20), row_h * rng.uniform(0.62, 0.9)
            parts.append(rect(bx, top + row_h - 8 - bh, bw, bh, c(rng.choice(BOOK_COLORS), 0.8)))
            bx += bw + rng.uniform(0, 3)
        parts.append(rect(x + 4, top + row_h - 8, w - 8, 8, plank))
    parts.append(rect(x, y, 8, h, frame) + rect(x + w - 8, y, 8, h, frame) + rect(x - 4, y - 8, w + 8, 10, frame))
    return "".join(parts)


def window_view(ctx: Ctx, x: float, y: float, w: float, h: float, *, frame: str = "#7a5a3a", skyline: bool = False,
                gid: str = "g-view", mullions: bool = True) -> str:
    """A window that shows the real sky of the scene: the sun or the moon, stars, and optionally a skyline."""
    light = ctx.light
    r = room(ctx)
    parts = ["<defs>" + vgradient(gid, light.sky_top, light.sky_bottom) + "</defs>",
             rect(x - 14, y - 14, w + 28, h + 28, r(frame)), rect(x, y, w, h, f"url(#{gid})")]
    rng = random.Random(f"{ctx.seed}:window:{int(x)}")
    if light.stars:
        for _ in range(9):
            parts.append(circle(x + rng.uniform(8, w - 8), y + rng.uniform(8, h * 0.55), rng.choice((1.3, 1.8, 2.3)),
                                "#ffffff", 'opacity="0.85"'))
    if light.sun:
        radius = min(w, h) * (0.11 if light.moon else 0.13)
        parts.append(circle(x + w * 0.7, y + h * (0.28 if light.moon else 0.3), radius, light.sun))
    if skyline:
        bx = x
        while bx < x + w:
            bw = min(rng.uniform(w * 0.14, w * 0.26), x + w - bx)
            bh = rng.uniform(h * 0.18, h * 0.5)
            parts.append(rect(bx, y + h - bh, bw, bh, r("#56627a", 0.6)))
            if is_lit(ctx):
                for wy in range(int(y + h - bh + 8), int(y + h - 8), 16):
                    if rng.random() < 0.55:
                        parts.append(rect(bx + 5, wy, max(bw - 10, 4), 6, "#ffd98a", 'opacity="0.85"'))
            bx += bw + 3
    if mullions:
        parts.append(rect(x + w / 2 - 4, y, 8, h, r(frame)) + rect(x, y + h / 2 - 4, w, 8, r(frame)))
    parts.append(rect(x - 24, y + h + 12, w + 48, 14, r(darken(frame, 0.12))))
    return "".join(parts)


def curtains(ctx: Ctx, x: float, y: float, w: float, h: float, color: str = "#b5655a") -> str:
    r = room(ctx)
    fold = r(darken(color, 0.18))
    parts = []
    for side, cx in ((0, x - w * 0.16), (1, x + w * 1.0)):
        cw = w * 0.2
        parts.append(rect(cx, y - 24, cw, h + 40, r(color)))
        parts.append("".join(rect(cx + cw * k / 3 + 4, y - 20, 5, h + 34, fold, 'opacity="0.55"') for k in range(3)))
    parts.append(rect(x - w * 0.22, y - 34, w * 1.44, 12, r("#5a3e29")))
    return "".join(parts)


def shell(ctx: Ctx, wall_top: str, wall_bottom: str, floor_top: str, floor_bottom: str, *, trim: str = "#8a6f4d",
          floor_y: float = None, tile: bool = False) -> tuple:
    """Back wall, skirting and floor. Returns (wall, floor, floor_y)."""
    r = room(ctx)
    floor_y = ctx.horizon + ctx.h * 0.05 if floor_y is None else floor_y
    wall = ("<defs>" + vgradient("g-wall", r(wall_top), r(wall_bottom)) + "</defs>"
            + rect(ctx.x0, ctx.y0, ctx.span, floor_y - ctx.y0, "url(#g-wall)")
            + rect(ctx.x0, floor_y - 40, ctx.span, 40, r(darken(wall_bottom, 0.08)))
            + rect(ctx.x0, floor_y - 44, ctx.span, 6, r(trim)))
    floor = "<defs>" + vgradient("g-floor", r(floor_top), r(floor_bottom)) + "</defs>" + rect(
        ctx.x0, floor_y, ctx.span, ctx.y1 - floor_y, "url(#g-floor)")
    if tile:
        step = 110
        floor += "".join(rect(ctx.x0, floor_y + i * (ctx.y1 - floor_y) / 6 * (0.5 + i * 0.12), ctx.span, 2, r(darken(floor_bottom, 0.2)))
                         for i in range(1, 7))
        floor += "".join(rect(x, floor_y, 2, ctx.y1 - floor_y, r(darken(floor_bottom, 0.2)), 'opacity="0.5"')
                         for x in range(int(ctx.x0), int(ctx.x1), step))
    else:
        floor += "".join(rect(ctx.x0, floor_y + i * (ctx.y1 - floor_y) / 7 * (0.6 + i * 0.12), ctx.span, 3, r(darken(floor_bottom, 0.25)))
                         for i in range(7))
    return wall, floor, floor_y


def rug(ctx: Ctx, color: str = "#a84f45", scale: float = 0.3) -> str:
    return ellipse(ctx.w * 0.5, ctx.feet + 16, ctx.w * scale, ctx.h * 0.06, room(ctx)(color), 'opacity="0.85"')


# ---- rooms ------------------------------------------------------------------------------------


def bedroom(ctx: Ctx) -> Dict[str, str]:
    r = room(ctx)
    wall, floor, floor_y = shell(ctx, "#d9e0ea", "#bcc7d6", "#c9a06a", "#a07a4a", trim="#8a7f70")
    bw, bx = ctx.w * 0.36, ctx.w * 0.03
    bed = (rect(bx, floor_y - ctx.h * 0.30, bw, ctx.h * 0.30, r("#7a5535"))
           + rect(bx + 10, floor_y - ctx.h * 0.14, bw - 20, ctx.h * 0.11, r("#f2efe6"))
           + rect(bx + 10, floor_y - ctx.h * 0.095, bw - 20, ctx.h * 0.075, r("#4f78b5"))
           + rect(bx + 10, floor_y - ctx.h * 0.105, bw - 20, 12, r("#3d6296"))
           + ellipse(bx + bw * 0.2, floor_y - ctx.h * 0.15, bw * 0.16, ctx.h * 0.022, r("#ffffff"))
           + rect(bx, floor_y - ctx.h * 0.04, 14, ctx.h * 0.05, r("#5e4128")) + rect(bx + bw - 14, floor_y - ctx.h * 0.04, 14, ctx.h * 0.05, r("#5e4128")))
    wx, wy, ww, wh = ctx.w * 0.56, floor_y - ctx.h * 0.56, ctx.w * 0.22, ctx.h * 0.30
    window = window_view(ctx, wx, wy, ww, wh) + curtains(ctx, wx, wy, ww, wh, "#8aa5c9")
    picture = (rect(ctx.w * 0.43, floor_y - ctx.h * 0.50, 90, 70, r("#6a4c30")) + rect(ctx.w * 0.43 + 8, floor_y - ctx.h * 0.50 + 8, 74, 54, r("#a9c7b4")))
    lamp_x = bx + bw + 34
    lamp = (rect(lamp_x - 30, floor_y - ctx.h * 0.07, 60, ctx.h * 0.07, r("#6a4c30"))
            + rect(lamp_x - 3, floor_y - ctx.h * 0.13, 6, ctx.h * 0.06, r("#4a4d55"))
            + poly([(lamp_x - 26, floor_y - ctx.h * 0.13), (lamp_x + 26, floor_y - ctx.h * 0.13), (lamp_x + 14, floor_y - ctx.h * 0.18), (lamp_x - 14, floor_y - ctx.h * 0.18)],
                   "#ffe9b0" if is_lit(ctx) else r("#efe3c2", 0.3)))
    return {"sky": wall, "far": window + picture + bed + lamp, "mid": "", "ground": floor + rug(ctx, "#6f8fb5"),
            "fore": glow(ctx, lamp_x, floor_y - ctx.h * 0.14, ctx.w * 0.34, ctx.h * 0.4)}


def bedroom_window(ctx: Ctx) -> Dict[str, str]:
    r = room(ctx)
    wall, floor, floor_y = shell(ctx, "#cfd8e6", "#aebbd0", "#c9a06a", "#a07a4a", trim="#8a7f70")
    ww, wh = ctx.w * 0.4, ctx.h * 0.34
    wx, wy = ctx.w * 0.42, floor_y - ctx.h * 0.58
    window = window_view(ctx, wx, wy, ww, wh, skyline=True, mullions=False) + curtains(ctx, wx, wy, ww, wh, "#8aa5c9")
    bed = (rect(ctx.w * 0.02, floor_y - ctx.h * 0.16, ctx.w * 0.2, ctx.h * 0.16, r("#7a5535"))
           + rect(ctx.w * 0.02 + 8, floor_y - ctx.h * 0.11, ctx.w * 0.2 - 16, ctx.h * 0.07, r("#4f78b5")))
    lamp = glow(ctx, wx + ww * 0.5, floor_y - ctx.h * 0.2, ctx.w * 0.4, ctx.h * 0.42, "g-lamp2", 0.28)
    return {"sky": wall, "far": window + bed, "mid": "", "ground": floor + rug(ctx, "#6f8fb5"), "fore": lamp}


def study_room(ctx: Ctx) -> Dict[str, str]:
    r = room(ctx)
    wall, floor, floor_y = shell(ctx, "#e6d9bd", "#cbb48e", "#b8864f", "#8f6439")
    shelf = shelf_svg(ctx.w * 0.03, floor_y - ctx.h * 0.56, ctx.w * 0.30, ctx.h * 0.56, 4, "study", r)
    window = window_view(ctx, ctx.w * 0.40, floor_y - ctx.h * 0.52, ctx.w * 0.17, ctx.h * 0.26)
    dx = ctx.w * 0.62
    desk = (rect(dx, floor_y - ctx.h * 0.16, ctx.w * 0.34, 16, r("#a9774a")) + rect(dx + 12, floor_y - ctx.h * 0.16 + 16, 14, ctx.h * 0.16 - 12, r("#8a5f36"))
            + rect(dx + ctx.w * 0.34 - 26, floor_y - ctx.h * 0.16 + 16, 14, ctx.h * 0.16 - 12, r("#8a5f36")))
    on_desk = (rect(dx + ctx.w * 0.17, floor_y - ctx.h * 0.16 - 70, 8, 70, r("#4a4d55"))
               + poly([(dx + ctx.w * 0.17 - 34, floor_y - ctx.h * 0.16 - 70), (dx + ctx.w * 0.17 + 42, floor_y - ctx.h * 0.16 - 70),
                       (dx + ctx.w * 0.17 + 24, floor_y - ctx.h * 0.16 - 112), (dx + ctx.w * 0.17 - 16, floor_y - ctx.h * 0.16 - 112)],
                      "#ffe9b0" if is_lit(ctx) else r("#efe3c2", 0.3))
               + rect(dx + 30, floor_y - ctx.h * 0.16 - 14, 70, 14, r("#d9d2c0")) + rect(dx + 40, floor_y - ctx.h * 0.16 - 26, 60, 12, r("#3f6ea3")))
    return {"sky": wall, "far": shelf + window, "mid": desk + on_desk, "ground": floor + rug(ctx, "#5f7a68"),
            "fore": glow(ctx, dx + ctx.w * 0.17, floor_y - ctx.h * 0.22, ctx.w * 0.3, ctx.h * 0.36)}


def living_room(ctx: Ctx) -> Dict[str, str]:
    r = room(ctx)
    wall, floor, floor_y = shell(ctx, "#eadfca", "#d3c3a2", "#b8864f", "#8f6439")
    sofa_x, sofa_w = ctx.w * 0.30, ctx.w * 0.42
    sofa = (rect(sofa_x, floor_y - ctx.h * 0.22, sofa_w, ctx.h * 0.2, r("#8a5a4a"))
            + rect(sofa_x - 26, floor_y - ctx.h * 0.15, 48, ctx.h * 0.15, r("#7a4c3e")) + rect(sofa_x + sofa_w - 22, floor_y - ctx.h * 0.15, 48, ctx.h * 0.15, r("#7a4c3e"))
            + rect(sofa_x + 18, floor_y - ctx.h * 0.13, sofa_w - 36, ctx.h * 0.1, r("#a06a57")))
    window = window_view(ctx, ctx.w * 0.05, floor_y - ctx.h * 0.52, ctx.w * 0.17, ctx.h * 0.28) + curtains(ctx, ctx.w * 0.05, floor_y - ctx.h * 0.52, ctx.w * 0.17, ctx.h * 0.28, "#c9a066")
    pictures = (rect(ctx.w * 0.42, floor_y - ctx.h * 0.50, 150, 100, r("#6a4c30")) + rect(ctx.w * 0.42 + 10, floor_y - ctx.h * 0.50 + 10, 130, 80, r("#9cc0a2"))
                + rect(ctx.w * 0.62, floor_y - ctx.h * 0.46, 80, 100, r("#6a4c30")) + rect(ctx.w * 0.62 + 8, floor_y - ctx.h * 0.46 + 8, 64, 84, r("#d8b27a")))
    lamp_x = ctx.w * 0.86
    lamp = (rect(lamp_x - 4, floor_y - ctx.h * 0.36, 8, ctx.h * 0.36, r("#4a4d55")) + poly([(lamp_x - 42, floor_y - ctx.h * 0.36), (lamp_x + 42, floor_y - ctx.h * 0.36), (lamp_x + 24, floor_y - ctx.h * 0.42), (lamp_x - 24, floor_y - ctx.h * 0.42)],
                                                                                            "#ffe9b0" if is_lit(ctx) else r("#efe3c2", 0.3)))
    return {"sky": wall, "far": window + pictures, "mid": sofa + lamp, "ground": floor + rug(ctx, "#6a8a9a", 0.34),
            "fore": glow(ctx, lamp_x, floor_y - ctx.h * 0.3, ctx.w * 0.3, ctx.h * 0.4)}


def classroom(ctx: Ctx) -> Dict[str, str]:
    r = room(ctx)
    wall, floor, floor_y = shell(ctx, "#e8e2cf", "#d2c9ad", "#c7b48a", "#a68f64", tile=True)
    bx, by, bw, bh = ctx.w * 0.18, floor_y - ctx.h * 0.55, ctx.w * 0.5, ctx.h * 0.26
    board = (rect(bx - 12, by - 12, bw + 24, bh + 24, r("#7a5535")) + rect(bx, by, bw, bh, r("#2f5a4a", 0.8))
             + rect(bx - 12, by + bh + 12, bw + 24, 12, r("#5e4128"))
             + "".join(f'<path d="M{num(bx + 30 + i * bw * 0.28)},{num(by + 40 + (i % 2) * 60)} q40,-26 90,0 t80,10" fill="none" stroke="#f2efe6" stroke-width="5" stroke-linecap="round" opacity="0.7"/>'
                       for i in range(3)))
    window = window_view(ctx, ctx.w * 0.76, floor_y - ctx.h * 0.52, ctx.w * 0.16, ctx.h * 0.26)
    clock = circle(ctx.w * 0.1, floor_y - ctx.h * 0.46, 34, r("#f2efe6")) + f'<path d="M{num(ctx.w * 0.1)},{num(floor_y - ctx.h * 0.46)} l0,-22 M{num(ctx.w * 0.1)},{num(floor_y - ctx.h * 0.46)} l16,8" stroke="#2a2220" stroke-width="4" stroke-linecap="round"/>'
    desks = ""
    for row, (scale, y) in enumerate(((0.8, floor_y + ctx.h * 0.02), (1.0, floor_y + ctx.h * 0.07))):
        for col in range(4 if ctx.w > ctx.h else 2):
            x = ctx.w * (0.12 + col * (0.22 if ctx.w > ctx.h else 0.42))
            dw, dh = 170 * scale, 64 * scale
            desks += (rect(x, y - dh, dw, 12 * scale, r("#b98a58")) + rect(x + 10 * scale, y - dh + 12 * scale, 8 * scale, dh - 12 * scale, r("#4a4d55"))
                      + rect(x + dw - 18 * scale, y - dh + 12 * scale, 8 * scale, dh - 12 * scale, r("#4a4d55")))
    return {"sky": wall, "far": board + window + clock, "mid": "", "ground": floor + desks, "fore": ""}


def library(ctx: Ctx) -> Dict[str, str]:
    r = room(ctx)
    wall, floor, floor_y = shell(ctx, "#d8c7a4", "#b9a37a", "#9c7448", "#7a5535")
    cols = 3 if ctx.w > ctx.h else 2
    gap = ctx.w * 0.02
    sw = (ctx.w - gap * (cols + 1)) / cols
    shelves = "".join(shelf_svg(gap + i * (sw + gap), floor_y - ctx.h * 0.62, sw, ctx.h * 0.62, 5, f"lib{i}", r, "#6a4a2c") for i in range(cols))
    tx = ctx.w * 0.56
    table = (rect(tx, floor_y - ctx.h * 0.08, ctx.w * 0.3, 14, r("#a9774a")) + rect(tx + 16, floor_y - ctx.h * 0.08 + 14, 12, ctx.h * 0.08, r("#7a5535"))
             + rect(tx + ctx.w * 0.3 - 28, floor_y - ctx.h * 0.08 + 14, 12, ctx.h * 0.08, r("#7a5535"))
             + rect(tx + 50, floor_y - ctx.h * 0.08 - 12, 64, 12, r("#b5483a")) + rect(tx + 58, floor_y - ctx.h * 0.08 - 22, 56, 10, r("#d9d2c0"))
             + rect(tx + ctx.w * 0.15, floor_y - ctx.h * 0.08 - 54, 6, 54, r("#2f5d62")) + ellipse(tx + ctx.w * 0.15 + 3, floor_y - ctx.h * 0.08 - 58, 34, 14, "#ffe9b0" if is_lit(ctx) else r("#3f7a6a")))
    return {"sky": wall, "far": shelves, "mid": table, "ground": floor + rug(ctx, "#7a3f3a", 0.36),
            "fore": glow(ctx, tx + ctx.w * 0.15, floor_y - ctx.h * 0.16, ctx.w * 0.28, ctx.h * 0.3)}


def office(ctx: Ctx) -> Dict[str, str]:
    r = room(ctx)
    wall, floor, floor_y = shell(ctx, "#e4e7ea", "#cdd2d8", "#9aa0a8", "#7c828b", trim="#9aa0a8", tile=True)
    window = window_view(ctx, ctx.w * 0.08, floor_y - ctx.h * 0.60, ctx.w * 0.84, ctx.h * 0.34, skyline=True, mullions=False)
    desks, n = "", 3 if ctx.w > ctx.h else 2
    for i in range(n):
        x = ctx.w * (0.1 + i * (0.3 if n == 3 else 0.42))
        dy = floor_y - ctx.h * 0.02
        desks += (rect(x, dy - ctx.h * 0.1, ctx.w * 0.22 if n == 3 else ctx.w * 0.36, 14, r("#c9b08a")) + rect(x + 10, dy - ctx.h * 0.1 + 14, 10, ctx.h * 0.1, r("#6a6e74"))
                  + rect(x + 36, dy - ctx.h * 0.1 - 62, 78, 54, r("#2a3140")) + rect(x + 70, dy - ctx.h * 0.1 - 10, 10, 10, r("#6a6e74")))
    plant = rect(ctx.w * 0.94 - 14, floor_y - ctx.h * 0.06, 28, ctx.h * 0.06, r("#b5483a")) + circle(ctx.w * 0.94, floor_y - ctx.h * 0.1, 40, r("#4f8f46"))
    return {"sky": wall, "far": window, "mid": desks + plant, "ground": floor, "fore": ""}


def stage(ctx: Ctx) -> Dict[str, str]:
    floor_y = ctx.horizon + ctx.h * 0.06
    back = ("<defs>" + vgradient("g-stage-back", "#2a2540", "#3d3358") + "</defs>" + rect(ctx.x0, ctx.y0, ctx.span, floor_y - ctx.y0, "url(#g-stage-back)"))
    cone = poly([(ctx.w * 0.5 - 40, ctx.y0), (ctx.w * 0.5 + 40, ctx.y0), (ctx.w * 0.5 + ctx.w * 0.3, floor_y + 40), (ctx.w * 0.5 - ctx.w * 0.3, floor_y + 40)],
                "#fff3c4", 'opacity="0.20"')
    curtain_color = "#8f2f3a"
    drapes = ""
    for side in (0, 1):
        x0 = ctx.x0 if side == 0 else ctx.w * 0.82
        width = ctx.w * 0.18 + ctx.mx
        drapes += rect(x0, ctx.y0, width, floor_y - ctx.y0 + 10, curtain_color)
        drapes += "".join(rect(x0 + width * k / 5 + 6, ctx.y0, 8, floor_y - ctx.y0 + 10, darken(curtain_color, 0.25), 'opacity="0.6"') for k in range(5))
    valance = rect(ctx.x0, ctx.y0, ctx.span, ctx.h * 0.08, darken(curtain_color, 0.15))
    floor = ("<defs>" + vgradient("g-stage-floor", "#8f6a43", "#5e4128") + "</defs>" + rect(ctx.x0, floor_y, ctx.span, ctx.y1 - floor_y, "url(#g-stage-floor)")
             + "".join(rect(ctx.x0, floor_y + i * (ctx.y1 - floor_y) / 6 * (0.5 + i * 0.12), ctx.span, 3, "#4a3322") for i in range(1, 7))
             + ellipse(ctx.w * 0.5, ctx.feet + 18, ctx.w * 0.26, ctx.h * 0.045, "#fff3c4", 'opacity="0.25"'))
    return {"sky": back, "far": cone, "mid": drapes + valance, "ground": floor, "fore": ""}


# ---- places in a town or on a campus ----------------------------------------------------------


def tea_stall(ctx: Ctx) -> Dict[str, str]:
    lit = is_lit(ctx)
    street, x = [], ctx.x0
    rng = ctx.rand("tea-shops")
    while x < ctx.x1:
        width, height = rng.uniform(170, 260), rng.uniform(220, 360)
        street.append(rect(x, ctx.horizon + 60 - height, width, height, ctx.c(rng.choice(("#a9866a", "#8d9db3", "#b58a6a", "#7d8aa0")))) + _windows(ctx, x, ctx.horizon + 60 - height, width, height, f"t{int(x)}"))
        x += width + rng.uniform(4, 22)
    sx, sw = ctx.w * 0.18, ctx.w * 0.5
    base = ctx.horizon + ctx.h * 0.08
    stall = (rect(sx, base - ctx.h * 0.2, sw, ctx.h * 0.2, ctx.c("#b98a58")) + rect(sx, base - ctx.h * 0.21, sw, 14, ctx.c("#7a5535"))
             + poly([(sx - 40, base - ctx.h * 0.3), (sx + sw + 40, base - ctx.h * 0.3), (sx + sw + 10, base - ctx.h * 0.38), (sx + 30, base - ctx.h * 0.38)], ctx.c("#7d8a8f"))
             + rect(sx - 8, base - ctx.h * 0.3, 10, ctx.h * 0.3, ctx.c("#5e4128")) + rect(sx + sw - 2, base - ctx.h * 0.3, 10, ctx.h * 0.3, ctx.c("#5e4128"))
             + rect(sx + sw * 0.1, base - ctx.h * 0.27, sw * 0.8, ctx.h * 0.07, ctx.c("#d8a63a"))
             + circle(sx + sw * 0.3, base - ctx.h * 0.245, 12, ctx.c("#b5483a"))
             + rect(sx + sw * 0.62, base - ctx.h * 0.25, 40, 52, ctx.c("#8a8f95")) + rect(sx + sw * 0.62 + 36, base - ctx.h * 0.25 + 12, 22, 8, ctx.c("#8a8f95"))
             + "".join(rect(sx + 30 + k * 36, base - ctx.h * 0.215, 16, 12, ctx.c("#f2efe6")) for k in range(4)))
    bulb = (circle(sx + sw * 0.5, base - ctx.h * 0.29, 12, "#ffe9b0") + circle(sx + sw * 0.5, base - ctx.h * 0.29, 90, "#ffe9b0", 'opacity="0.2"')) if lit else ""
    road = ground(ctx, "g-tea-road", "#8d8a84", "#6c6a65", ctx.horizon + 60) + rect(ctx.x0, ctx.feet + ctx.h * 0.06, ctx.span, 8, ctx.c("#b9b6ae"))
    bench = rect(sx + sw * 0.1, ctx.feet - 6, 170, 12, ctx.c("#8a6240")) + rect(sx + sw * 0.1 + 12, ctx.feet + 6, 10, 44, ctx.c("#5e4128")) + rect(sx + sw * 0.1 + 148, ctx.feet + 6, 10, 44, ctx.c("#5e4128"))
    return {"sky": sky(ctx, clouds=False), "far": "".join(street), "mid": stall + bulb, "ground": road, "fore": bench}


def rooftop(ctx: Ctx) -> Dict[str, str]:
    rng = ctx.rand("roof-skyline")
    far, x = [], ctx.x0
    while x < ctx.x1:
        width, height = rng.uniform(80, 170), rng.uniform(120, 360)
        far.append(rect(x, ctx.horizon + 30 - height, width, height, ctx.c("#7d8aa0", 0.9)) + _windows(ctx, x, ctx.horizon + 30 - height, width, height, f"r{int(x)}"))
        x += width + rng.uniform(0, 12)
    tank = (rect(ctx.w * 0.74, ctx.horizon - 120, 130, 110, ctx.c("#4a6a8a")) + ellipse(ctx.w * 0.74 + 65, ctx.horizon - 120, 65, 16, ctx.c("#6a8aaa"))
            + rect(ctx.w * 0.74 + 20, ctx.horizon - 10, 10, 50, ctx.c("#4a4d55")) + rect(ctx.w * 0.74 + 100, ctx.horizon - 10, 10, 50, ctx.c("#4a4d55")))
    antenna = f'<path d="M{num(ctx.w * 0.18)},{num(ctx.horizon + 20)} v-180 m-30,50 h60 m-50,-30 h40" stroke="{ctx.c("#2b2d33")}" stroke-width="5" fill="none"/>'
    floor = ground(ctx, "g-roof", "#b0aca4", "#8d8982", ctx.horizon + 40) + "".join(
        rect(ctx.x0, ctx.horizon + 40 + i * 70, ctx.span, 3, ctx.c("#7a766f")) for i in range(1, 12))
    # a low wall along the far edge of the roof, behind the people
    parapet = rect(ctx.x0, ctx.horizon + 8, ctx.span, 46, ctx.c("#a9a59c")) + rect(ctx.x0, ctx.horizon, ctx.span, 14, ctx.c("#c9c5bc"))
    return {"sky": sky(ctx), "far": "".join(far), "mid": tank + antenna, "ground": floor + parapet, "fore": ""}


def campus_gate(ctx: Ctx) -> Dict[str, str]:
    brick, cap = ctx.c("#a9604a"), ctx.c("#d8cfbf")
    rng = ctx.rand("gate-trees")
    trees = "".join(round_tree(ctx, rng.uniform(ctx.x0, ctx.x1), ctx.horizon + 40, rng.uniform(150, 220)) for _ in range(8))
    building = rect(ctx.w * 0.2, ctx.horizon - 150, ctx.w * 0.6, 190, ctx.c("#c9b79a")) + "".join(rect(ctx.w * 0.23 + k * ctx.w * 0.08, ctx.horizon - 120, 36, 70, ctx.c("#6c7a8a")) for k in range(6))
    gate_left, gate_right = ctx.w * 0.2, ctx.w * 0.8
    pillars = "".join(rect(x - 44, ctx.horizon - 210, 88, 250 + ctx.h * 0.1, brick) + rect(x - 54, ctx.horizon - 226, 108, 18, cap) for x in (gate_left, gate_right))
    arch = rect(gate_left, ctx.horizon - 196, gate_right - gate_left, 24, brick) + rect(ctx.w * 0.42, ctx.horizon - 250, ctx.w * 0.16, 54, ctx.c("#d8cfbf"))
    bars = "".join(rect(gate_left + 50 + k * ((gate_right - gate_left - 100) / 14), ctx.horizon - 172, 6, 200, ctx.c("#2b2d33")) for k in range(15))
    path = poly([(ctx.w * 0.42, ctx.horizon + 40), (ctx.w * 0.58, ctx.horizon + 40), (ctx.w * 0.86, ctx.y1), (ctx.w * 0.14, ctx.y1)], ctx.c("#c7b79a"))
    return {"sky": sky(ctx), "far": building + trees, "mid": pillars + arch + bars, "ground": ground(ctx, "g-campus", "#86b85f", "#4f8a3c", ctx.horizon + 40) + path,
            "fore": grass_tufts(ctx, "gate-fore", "#3d7230", 22, 60, ctx.h + 6)}


def university_campus(ctx: Ctx) -> Dict[str, str]:
    stone = ctx.c("#d6c6a6")
    bx, bw = ctx.w * 0.12, ctx.w * 0.76
    columns = "".join(rect(bx + 40 + k * (bw - 80) / 7, ctx.horizon - 210, 26, 230, ctx.c("#efe6d2")) for k in range(8))
    building = (rect(bx, ctx.horizon - 250, bw, 40, stone) + poly([(bx - 20, ctx.horizon - 250), (bx + bw / 2, ctx.horizon - 350), (bx + bw + 20, ctx.horizon - 250)], ctx.c("#b8a889"))
                + rect(bx, ctx.horizon - 210, bw, 250, stone) + columns
                + rect(bx + bw / 2 - 50, ctx.horizon - 120, 100, 160, ctx.c("#6b4a2f"))
                + "".join(rect(bx - 30 - k * 16, ctx.horizon + 40 + k * 14, bw + 60 + k * 32, 14, ctx.c("#cfc7b6")) for k in range(3)))
    rng = ctx.rand("campus-trees")
    trees = "".join(round_tree(ctx, x, ctx.horizon + 60, rng.uniform(170, 250)) for x in (ctx.w * 0.04, ctx.w * 0.96, ctx.w * 0.1, ctx.w * 0.9))
    path = poly([(ctx.w * 0.44, ctx.horizon + 90), (ctx.w * 0.56, ctx.horizon + 90), (ctx.w * 0.8, ctx.y1), (ctx.w * 0.2, ctx.y1)], ctx.c("#d0c3a6"))
    return {"sky": sky(ctx), "far": building, "mid": trees, "ground": ground(ctx, "g-lawn", "#86b85f", "#4f8a3c", ctx.horizon + 70) + path,
            "fore": grass_tufts(ctx, "campus-fore", "#3d7230", 20, 56, ctx.h + 6)}


def city_skyline_night(ctx: Ctx) -> Dict[str, str]:
    rng = ctx.rand("skyline-far")
    far, x = [], ctx.x0
    while x < ctx.x1:
        width, height = rng.uniform(70, 150), rng.uniform(180, 520)
        top = ctx.horizon + 20 - height
        far.append(rect(x, top, width, height, ctx.c("#6a768e", 0.9)) + _windows(ctx, x, top, width, height, f"s{int(x)}"))
        x += width + rng.uniform(0, 10)
    rng = ctx.rand("skyline-mid")
    mid, x = [], ctx.x0 - 30
    while x < ctx.x1:
        width, height = rng.uniform(150, 250), rng.uniform(240, 440)
        top = ctx.horizon + 80 - height
        mid.append(rect(x, top, width, height, ctx.c(rng.choice(("#4f5a73", "#5a6580", "#46506a")))) + _windows(ctx, x, top, width, height, f"m{int(x)}"))
        x += width + rng.uniform(6, 26)
    road = ground(ctx, "g-skyroad", "#3d424d", "#2b2f38", ctx.horizon + 80) + "".join(rect(ctx.x0 + i * 250, ctx.horizon + 150, 130, 8, ctx.c("#e8e4d0")) for i in range(int(ctx.span // 250) + 1))
    return {"sky": sky(ctx, clouds=False), "far": "".join(far), "mid": "".join(mid), "ground": road, "fore": ""}


def park(ctx: Ctx) -> Dict[str, str]:
    hills, _ = ridge(ctx, "park-far", ctx.c("#98bfa6"), ctx.horizon + 10, 90, bottom=ctx.horizon + 40)
    rng = ctx.rand("park-trees")
    trees = "".join(round_tree(ctx, rng.uniform(ctx.x0, ctx.x1), ctx.horizon + 40, rng.uniform(150, 230)) for _ in range(9))
    path = poly([(ctx.w * 0.46, ctx.horizon + 40), (ctx.w * 0.54, ctx.horizon + 40), (ctx.w * 0.9, ctx.y1), (ctx.w * 0.1, ctx.y1)], ctx.c("#d0c3a6"))
    bench = (rect(ctx.w * 0.1, ctx.horizon + 70, 190, 14, ctx.c("#8a6240")) + rect(ctx.w * 0.1, ctx.horizon + 30, 190, 12, ctx.c("#8a6240"))
             + rect(ctx.w * 0.1 + 14, ctx.horizon + 84, 10, 46, ctx.c("#5e4128")) + rect(ctx.w * 0.1 + 166, ctx.horizon + 84, 10, 46, ctx.c("#5e4128")))
    post, glow_on = ctx.c("#2b2d33"), is_lit(ctx)
    lamp = rect(ctx.w * 0.88 - 7, ctx.horizon - 200, 14, 290, post) + circle(ctx.w * 0.88, ctx.horizon - 210, 18, "#ffe9b0" if glow_on else ctx.c("#d9d4c0"))
    lamp += circle(ctx.w * 0.88, ctx.horizon - 210, 100, "#ffe9b0", 'opacity="0.18"') if glow_on else ""
    return {"sky": sky(ctx), "far": hills, "mid": trees + bench + lamp, "ground": ground(ctx, "g-park", "#86b85f", "#4f8a3c", ctx.horizon + 40) + path,
            "fore": grass_tufts(ctx, "park-fore", "#3d7230", 30, 64, ctx.h + 6)}


def unresolved(ctx: Ctx) -> Dict[str, str]:
    """Shown when the story's place has no picture yet: plainly empty, so nobody mistakes it for a decision."""
    floor_y = ctx.horizon + ctx.h * 0.05
    hatch = "".join(poly([(x, ctx.y0), (x + 40, ctx.y0), (x + 40 - (floor_y - ctx.y0) * 0.6, floor_y), (x - (floor_y - ctx.y0) * 0.6, floor_y)], "#ffffff", 'opacity="0.18"')
                    for x in range(int(ctx.x0), int(ctx.x1 + (floor_y - ctx.y0) * 0.6), 110))
    wall = ("<defs>" + vgradient("g-unres", "#b7bcc6", "#98a0ad") + "</defs>" + rect(ctx.x0, ctx.y0, ctx.span, floor_y - ctx.y0, "url(#g-unres)") + hatch)
    floor = rect(ctx.x0, floor_y, ctx.span, ctx.y1 - floor_y, "#868e9b") + rect(ctx.x0, floor_y, ctx.span, 6, "#6f7785")
    return {"sky": wall, "far": "", "mid": "", "ground": floor, "fore": ""}


PLACE_DRAWERS: Dict[str, Callable[[Ctx], Dict[str, str]]] = {
    "unresolved": unresolved,
    "bedroom": bedroom, "bedroom_window": bedroom_window, "study_room": study_room, "living_room": living_room,
    "classroom": classroom, "library": library, "office": office, "stage": stage, "tea_stall": tea_stall,
    "rooftop": rooftop, "campus_gate": campus_gate, "university_campus": university_campus,
    "city_skyline_night": city_skyline_night, "park": park,
}
