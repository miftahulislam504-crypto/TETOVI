"""Symbolic pictures (update plan v2, 11.5): a crowd that talks, a queue on one path, puppet strings, a blank notebook.

A metaphor is added to the scene's place; it never replaces it. Each drawer takes the same `Ctx` as a
background and returns SVG for one layer: `layer_of(id)` says which. These are shapes only, with no
writing, so they are the same in every language. The vocabulary (`assets/vocab/metaphors.json`) has
twelve ids; the ones drawn so far are in `METAPHOR_DRAWERS`, and registry.py reports the rest as
"no picture yet" instead of leaving them out silently.
"""
from typing import Callable, Dict

from app.visual_engine.backgrounds import Ctx, circle, ellipse, poly, rect
from app.visual_engine.canvas import num
from app.visual_engine.colors import darken
from app.visual_engine.places import is_lit

_QUESTION = '<path d="M-9,-8 q0,-12 9,-12 q9,0 9,10 q0,7 -9,10 v6" fill="none" stroke="{ink}" stroke-width="5" stroke-linecap="round"/><circle cx="0" cy="14" r="3.2" fill="{ink}"/>'


def _person(x: float, base: float, size: float, color: str) -> str:
    """A silhouette: head, body and two legs, `size` tall, standing with its feet at (x, base)."""
    head = size * 0.12
    return (circle(x, base - size + head, head, color)
            + f'<path d="M{num(x - size * 0.2)},{num(base - size * 0.36)} q0,{num(-size * 0.5)} {num(size * 0.2)},{num(-size * 0.5)} '
              f'q{num(size * 0.2)},0 {num(size * 0.2)},{num(size * 0.5)} z" fill="{color}"/>'
            + rect(x - size * 0.15, base - size * 0.38, size * 0.12, size * 0.38, color) + rect(x + size * 0.03, base - size * 0.38, size * 0.12, size * 0.38, color))


def crowd_silhouettes_speech(ctx: Ctx) -> str:
    """Rows of dark figures along the horizon, each with a bubble that holds a question mark."""
    rng = ctx.rand("metaphor-crowd")
    ink = ctx.c("#2b3144", 0.8)
    parts, x = [], ctx.x0 + 30
    base = ctx.horizon + ctx.h * 0.12
    index = 0
    while x < ctx.x1 - 30:
        size = rng.uniform(0.17, 0.22) * ctx.h
        parts.append(_person(x, base + rng.uniform(-14, 14), size, ink))
        if index % 3 == 1:  # a speech bubble above every third person
            bx, by = x + size * 0.1, base - size - 62
            parts.append(f'<g transform="translate({num(bx)} {num(by)})"><ellipse cx="0" cy="0" rx="46" ry="38" fill="#fffaf0" stroke="{ink}" stroke-width="4"/>'
                         f'<polygon points="-10,34 -26,62 8,38" fill="#fffaf0" stroke="{ink}" stroke-width="4" stroke-linejoin="round"/>'
                         f'<ellipse cx="0" cy="0" rx="42" ry="34" fill="#fffaf0"/>{_QUESTION.format(ink=ink)}</g>')
        x += size * rng.uniform(0.42, 0.6)
        index += 1
    return "".join(parts)


def queue_same_path(ctx: Ctx) -> str:
    """The same figure again and again, all walking the same way along one line."""
    ink = ctx.c("#34405c", 0.8)
    count = 9 if ctx.w > ctx.h else 6
    parts = []
    for i in range(count):
        t = i / (count - 1)
        x = ctx.x0 + ctx.span * (0.04 + 0.92 * t)
        size = ctx.h * (0.12 + 0.10 * t)
        parts.append(_person(x, ctx.horizon + ctx.h * (0.07 + 0.06 * t), size, ink))
    parts.append(f'<path d="M{num(ctx.x0)},{num(ctx.horizon + ctx.h * 0.14)} L{num(ctx.x1)},{num(ctx.horizon + ctx.h * 0.2)}" stroke="{ink}" stroke-width="4" stroke-dasharray="26 16" opacity="0.5" fill="none"/>')
    return "".join(parts)


def puppet_strings(ctx: Ctx) -> str:
    """A cross-bar high up and strings that come down to where a character's head and hands will be."""
    ink = "#f2efe6" if is_lit(ctx) else ctx.c("#2a2220", 0.8)  # pale strings against a dark sky
    cx, top = ctx.w / 2, ctx.y0 + ctx.h * 0.06
    head = (cx, ctx.feet - 0.57 * ctx.h)
    hands = [(cx - 0.085 * ctx.h, ctx.feet - 0.27 * ctx.h), (cx + 0.085 * ctx.h, ctx.feet - 0.27 * ctx.h)]
    knees = [(cx - 0.04 * ctx.h, ctx.feet - 0.13 * ctx.h), (cx + 0.04 * ctx.h, ctx.feet - 0.13 * ctx.h)]
    bar = rect(cx - 120, top, 240, 14, ctx.c("#7a5535")) + rect(cx - 8, top - 60, 16, 62, ctx.c("#7a5535"))
    lines = "".join(f'<line x1="{num(sx)}" y1="{num(top + 14)}" x2="{num(ex)}" y2="{num(ey)}" stroke="{ink}" stroke-width="2.5"/>'
                    for (sx, ex, ey) in ((cx, head[0], head[1]), (cx - 100, hands[0][0], hands[0][1]), (cx + 100, hands[1][0], hands[1][1]),
                                         (cx - 50, knees[0][0], knees[0][1]), (cx + 50, knees[1][0], knees[1][1])))
    return bar + lines


def blank_notebook(ctx: Ctx) -> str:
    """A large open notebook with empty pages, hanging in the air above the horizon like a symbol."""
    w, cx, cy = min(ctx.w * 0.3, ctx.h * 0.5), ctx.w * 0.5, ctx.horizon - ctx.h * 0.2
    h = w * 0.62
    left, right = ctx.c("#f4f0e4", 0.3), ctx.c("#e8e2d0", 0.3)
    return (ellipse(cx, cy + h * 0.62, w * 0.55, h * 0.08, "#000000", 'opacity="0.15"')
            + poly([(cx - w / 2, cy - h / 2), (cx, cy - h / 2 + 14), (cx, cy + h / 2 + 14), (cx - w / 2, cy + h / 2)], left, f'stroke="{darken(left, 0.3)}" stroke-width="3"')
            + poly([(cx + w / 2, cy - h / 2), (cx, cy - h / 2 + 14), (cx, cy + h / 2 + 14), (cx + w / 2, cy + h / 2)], right, f'stroke="{darken(right, 0.3)}" stroke-width="3"')
            + rect(cx - 3, cy - h / 2 + 14, 6, h, ctx.c("#8a8478", 0.3))
            + f'<g transform="translate({num(cx + w * 0.62)} {num(cy + h * 0.1)}) rotate(-35)">'
            + rect(-60, -5, 120, 10, ctx.c("#2f5380", 0.4)) + poly([(60, -5), (80, 0), (60, 5)], ctx.c("#d9b45a", 0.4)) + "</g>")


METAPHOR_DRAWERS: Dict[str, Callable[[Ctx], str]] = {
    "crowd_silhouettes_speech": crowd_silhouettes_speech, "queue_same_path": queue_same_path,
    "puppet_strings": puppet_strings, "blank_notebook": blank_notebook,
}
# Behind the characters ("mid") or in front of them ("fore", for strings that run over the body).
METAPHOR_LAYER: Dict[str, str] = {"crowd_silhouettes_speech": "mid", "queue_same_path": "mid", "puppet_strings": "fore", "blank_notebook": "far"}


def draw_metaphor(metaphor_id: str, ctx: Ctx) -> str:
    return METAPHOR_DRAWERS[metaphor_id](ctx)
