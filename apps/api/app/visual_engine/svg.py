"""Composition and motion plan to one self-contained SVG.

A still frame at any progress 0..1 uses only SVG attributes, so every renderer (browser,
FFmpeg's librsvg) draws it the same way. The animated preview adds CSS keyframes taken from
the same motion plan; it is for browsers and loops through a short fade. No scripts are ever
written, and uploaded images are embedded as data URIs, so the file stands alone.
"""
import base64
import math
import random
from typing import Dict, Optional, Tuple
from xml.sax.saxutils import escape

from app.visual_engine.backgrounds import Ctx, LAYERS, draw_background
from app.visual_engine.canvas import num
from app.visual_engine.characters import CharacterProfile, draw_figure, figure_height
from app.visual_engine.library import DEFAULT_BACKGROUND
from app.visual_engine.metaphors import METAPHOR_DRAWERS, METAPHOR_LAYER, draw_metaphor
from app.visual_engine.motion import camera_at
from app.visual_engine.palette import lighting_for, tone
from app.visual_engine.polish import active_bubbles, bubble_svg, hook_scale, mood_svg, shake, stage_state
from app.visual_engine.props import draw_prop

Assets = Dict[str, Tuple[str, bytes]]  # asset id -> (mime type, bytes)
EASE_CSS = "cubic-bezier(.42,0,.58,1)"


def _data_uri(asset: Tuple[str, bytes]) -> str:
    return f"data:{asset[0]};base64,{base64.b64encode(asset[1]).decode('ascii')}"


def _group(layer_id: str, body: str, extra: str = "") -> str:
    return f'<g id="{layer_id}" {extra}>{body}</g>' if body else f'<g id="{layer_id}" {extra}/>'


def _weather(kind: str, width: int, height: int, horizon: float) -> str:
    if kind == "rain":
        rng = random.Random("rain")
        streaks = "".join(
            f'<line x1="{num(x)}" y1="{num(y)}" x2="{num(x - 18)}" y2="{num(y + 54)}"/>'
            for x, y in ((rng.uniform(0, width + 100), rng.uniform(-40, height)) for _ in range(90)))
        return (f'<rect width="{width}" height="{height}" fill="#2a3550" opacity="0.18"/>'
                f'<g stroke="#d7e4ff" stroke-width="2.2" stroke-linecap="round" opacity="0.55">{streaks}</g>')
    if kind == "fog":
        return ('<defs><linearGradient id="g-fog" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff" stop-opacity="0"/>'
                '<stop offset="0.5" stop-color="#ffffff" stop-opacity="0.55"/><stop offset="1" stop-color="#ffffff" stop-opacity="0"/></linearGradient></defs>'
                f'<rect width="{width}" height="{height}" fill="#ffffff" opacity="0.10"/>'
                f'<rect y="{num(horizon - 260)}" width="{width}" height="{num(520)}" fill="url(#g-fog)"/>')
    return ""


def render_frame(composition: dict, motion: dict, assets: Optional[Assets] = None, *, progress: float = 0.0,
                 animated: bool = False, loop_seconds: Optional[float] = None,
                 idle_seconds: Optional[float] = None, pixel_size: Optional[Tuple[int, int]] = None,
                 rig: Optional[Dict[str, dict]] = None, polish: Optional[dict] = None,
                 video_time: Optional[float] = None, scene_seconds: Optional[float] = None) -> str:
    """One frame as SVG.

    `idle_seconds` (Phase 5, still frames only) lifts each standing character by the breathing
    movement it has at that time, so a rendered video moves like the animated preview.
    `pixel_size` sets the width and height attributes, so a renderer can draw a smaller or
    larger picture; the drawing itself is unchanged.
    `polish` (Phase 13, still frames only) is the scene's plan from polish.py: characters walk in and out, the mood
    changes over the scene, bubbles pop up, the first picture punches in. `video_time` is the clock the bubbles use
    and `scene_seconds` how long the picture is on screen. Without `polish` the frame is drawn exactly as before.
    `rig` (Phase 7, still frames only) maps a character id to a rig pose (see rig.py): the joints
    move, the eyes blink and the mouth speaks. A character without an entry is drawn as before.
    """
    assets = assets or {}
    canvas = composition["canvas"]
    width, height = canvas["width"], canvas["height"]
    light = lighting_for(composition["time_of_day"])
    lit = light.stars or light.dark > 0.08
    c = lambda color, strength=1.0: tone(color, light, strength)
    parallax = motion["parallax"]
    cx, cy = width / 2, height / 2

    # background layers
    background = composition["background"]
    if background["id"] == "custom" and background["asset_id"] in assets:
        mx, my = canvas["margin_x"], canvas["margin_y"]
        image = (f'<image xlink:href="{_data_uri(assets[background["asset_id"]])}" x="{num(-mx)}" y="{num(-my)}" '
                 f'width="{num(width + 2 * mx)}" height="{num(height + 2 * my)}" preserveAspectRatio="xMidYMid slice"/>')
        layers = {name: "" for name in LAYERS}
        layers["sky"] = image
    else:
        bg_id = background.get("fallback_id") if background["id"] == "custom" else background["id"]
        ctx = Ctx(seed=bg_id or DEFAULT_BACKGROUND, w=width, h=height, mx=canvas["margin_x"], my=canvas["margin_y"],
                  horizon=canvas["horizon"], feet=canvas["feet"], light=light)
        layers = draw_background(bg_id or DEFAULT_BACKGROUND, ctx)

    # a symbolic picture (Phase 11) goes into one of the layers, whatever the background is
    symbol = composition.get("metaphor")
    if symbol and symbol.get("id") in METAPHOR_DRAWERS:
        symbol_ctx = Ctx(seed=symbol["id"], w=width, h=height, mx=canvas["margin_x"], my=canvas["margin_y"],
                         horizon=canvas["horizon"], feet=canvas["feet"], light=light)
        layer = METAPHOR_LAYER[symbol["id"]]
        layers[layer] = layers[layer] + draw_metaphor(symbol["id"], symbol_ctx)

    # props and characters
    def prop_svg(prop: dict) -> str:
        body, _w, _h = draw_prop(prop["id"], c, lit, prop.get("state"))
        return f'<g transform="translate({num(prop["x"])} {num(prop["y"])}) scale({prop["scale"]})">{body}</g>'

    back_props = "".join(prop_svg(p) for p in composition["props"] if p["layer"] == "back")
    front_props = "".join(prop_svg(p) for p in composition["props"] if p["layer"] == "front")
    css = []
    people = []
    positions: Dict[str, Tuple[float, float, float, str]] = {}
    staged = polish if (polish and not animated and idle_seconds is not None) else None
    ordered_people = sorted(composition["characters"], key=lambda ch: ch["y"])
    for index, person in enumerate(ordered_people):
        profile = CharacterProfile.from_dict(person["profile"])
        if person.get("asset_id") in assets:
            h = figure_height(profile.age_class)
            body = (f'<ellipse cx="0" cy="0" rx="{num(h * 0.2)}" ry="9" fill="#000000" opacity="0.22"/>'
                    f'<image xlink:href="{_data_uri(assets[person["asset_id"]])}" x="{num(-h * 0.4)}" y="{num(-h)}" '
                    f'width="{num(h * 0.8)}" height="{num(h)}" preserveAspectRatio="xMidYMax meet"/>')
        else:
            body = draw_figure(profile, person["expression"], person["pose"], person["facing"], c,
                               (rig or {}).get(person["id"]))
        idle = ""
        if animated:
            amplitude = motion["idle"]["amplitude"] / person["scale"]
            css.append(f"@keyframes bob{index}{{0%,100%{{transform:translateY(0)}}50%{{transform:translateY({num(-amplitude)}px)}}}}")
            delay = -(index * 0.7) % motion["idle"]["period_seconds"]
            idle = (f'style="animation:bob{index} {motion["idle"]["period_seconds"]}s ease-in-out infinite;'
                    f'animation-delay:{num(delay)}s"')
        elif idle_seconds is not None:
            period = motion["idle"]["period_seconds"]
            phase = 0.5 - 0.5 * math.cos(2 * math.pi * (idle_seconds + index * 0.7) / period)
            idle = f'transform="translate(0 {num(-phase * motion["idle"]["amplitude"] / person["scale"])})"'
        place = stage_state(person, staged, idle_seconds or 0.0, scene_seconds or 0.0, width)
        people.append(f'<g id="character-{person["id"]}" data-character="{escape(person["id"])}" '
                      f'transform="translate({num(person["x"] + place["dx"])} {num(person["y"] + place["dy"])}) scale({person["scale"]})">'
                      f'<g {idle}>{body}</g></g>')
        positions[person["id"]] = (person["x"] + place["dx"], person["y"] + place["dy"], person["scale"], profile.age_class)
    if staged:  # bubbles stand above the heads, inside the picture, so the camera carries them along
        for item, pop in active_bubbles(staged, video_time if video_time is not None else 0.0):
            where = positions.get(item["character_id"])
            if where is not None:
                bx, by, bscale, age = where
                people.append(bubble_svg(item, bx + 0.22 * figure_height(age) * bscale, by - figure_height(age) * bscale - 14, pop * max(0.6, bscale)))

    stacked = {
        "sky": layers["sky"], "far": layers["far"], "mid": layers["mid"],
        "ground": layers["ground"] + back_props, "characters": "".join(people),
        "fore": layers["fore"] + front_props,
    }

    # camera
    first, last = motion["camera"]["keyframes"][0], motion["camera"]["keyframes"][-1]
    scale, x, y = camera_at(motion, progress)
    shake_x = shake_y = 0.0
    if staged:
        scale *= hook_scale(staged, idle_seconds or 0.0)
        shake_x, shake_y = shake(composition["emotion"], idle_seconds or 0.0)
    seconds = loop_seconds or motion["duration_seconds"]
    if animated:
        css.append(f"#camera{{transform-origin:{num(cx)}px {num(cy)}px;animation:cam {num(seconds)}s {EASE_CSS} infinite both}}"
                   f"@keyframes cam{{from{{transform:scale({first['scale']:.4f})}}to{{transform:scale({last['scale']:.4f})}}}}")
        for name in stacked:
            p = parallax[name]
            css.append(f"#layer-{name}{{animation:pan-{name} {num(seconds)}s {EASE_CSS} infinite both}}"
                       f"@keyframes pan-{name}{{from{{transform:translate({num(first['x'] * p)}px,{num(first['y'] * p)}px)}}"
                       f"to{{transform:translate({num(last['x'] * p)}px,{num(last['y'] * p)}px)}}}}")
        css.append(f"#fade{{animation:fade {num(seconds)}s linear infinite}}"
                   "@keyframes fade{0%{opacity:1}5%{opacity:0}95%{opacity:0}100%{opacity:1}}")
        camera_attr = ""
        layer_attr = {name: "" for name in stacked}
    else:
        camera_attr = (f'transform="translate({num(shake_x)} {num(shake_y)}) translate({num(cx)} {num(cy)}) scale({scale:.4f}) '
                       f'translate({num(-cx)} {num(-cy)})"') if (shake_x or shake_y) else \
            f'transform="translate({num(cx)} {num(cy)}) scale({scale:.4f}) translate({num(-cx)} {num(-cy)})"'
        layer_attr = {name: f'transform="translate({num(x * parallax[name])} {num(y * parallax[name])})"' for name in stacked}

    layer_svg = "".join(_group(f"layer-{name}", stacked[name], f'data-parallax="{parallax[name]}" {layer_attr[name]}')
                        for name in ("sky", "far", "mid", "ground", "characters", "fore"))

    tint = composition["overlay"]["tint"]
    vignette = composition["overlay"]["vignette"]
    mood = ""
    if staged:
        mood, vignette = mood_svg(composition["emotion"], progress, idle_seconds or 0.0, width, height, vignette)
    overlay = (
        f'<defs><radialGradient id="g-vignette" cx="0.5" cy="0.5" r="0.78"><stop offset="0.55" stop-color="#000000" stop-opacity="0"/>'
        f'<stop offset="1" stop-color="#000000" stop-opacity="{vignette}"/></radialGradient></defs>'
        + (f'<rect width="{width}" height="{height}" fill="{tint["color"]}" opacity="{tint["opacity"]}"/>' if tint["opacity"] else "")
        + _weather(composition["weather"], width, height, canvas["horizon"])
        + mood
        + f'<rect width="{width}" height="{height}" fill="url(#g-vignette)"/>'
    )
    fade = f'<rect id="fade" width="{width}" height="{height}" fill="#000000" opacity="0"/>' if animated else ""
    style = f"<style>{''.join(css)}</style>" if css else ""
    out_width, out_height = pixel_size if pixel_size else (width, height)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{out_width}" height="{out_height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(composition["title"], {chr(34): "&quot;"})}">'
        f'<title>{escape(composition["title"])}</title>{style}'
        f'<defs><clipPath id="frame"><rect width="{width}" height="{height}"/></clipPath></defs>'
        f'<g clip-path="url(#frame)"><g id="camera" {camera_attr}>{layer_svg}</g>'
        f'<g id="overlay">{overlay}</g>{fade}</g></svg>'
    )
