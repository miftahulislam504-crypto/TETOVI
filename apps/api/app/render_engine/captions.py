"""Subtitle files for the renderer: SRT (also exported) and ASS (drawn into the picture)."""
from typing import Iterable, List, Tuple

from app.voice_engine.subtitles import Cue, format_srt, word_timings


def cues_from_timeline(captions: Iterable[dict]) -> List[Cue]:
    return [Cue(index=int(c["index"]), start=float(c["start"]), end=float(c["end"]), text=c["text"]) for c in captions]


def timeline_srt(captions: Iterable[dict]) -> str:
    return format_srt(cues_from_timeline(captions))


def _ass_time(seconds: float) -> str:
    centis = int(round(max(seconds, 0.0) * 100))
    hours, rest = divmod(centis, 360000)
    minutes, rest = divmod(rest, 6000)
    secs, centis = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def _ass_text(text: str) -> str:
    # Braces start override tags in ASS; a caption never needs them.
    clean = text.replace("{", "(").replace("}", ")").replace("\\", "")
    return clean.replace("\r", "").replace("\n", "\\N")


def caption_layout(width: int, height: int) -> Tuple[int, int, int]:
    """(font size, bottom margin, side margin) in pixels, from the shape of the picture.

    A wide picture keeps its captions low. In a tall picture (a phone, held upright) the apps
    that play it cover the bottom of the frame with buttons and the account name, so the
    captions stand higher, clear of that strip and of the characters' feet (see canvas.py). The tall margin
    is 20% of the height (Phase 12.8): the player's buttons, caption and account name of the phone apps take up
    to about that much, so nothing important is drawn under them.
    """
    shape = width / height
    if shape < 0.8:      # tall, 9:16: a little larger, because a phone screen is small
        text, bottom, side = 0.056, 0.20, 0.05
    elif shape < 1.25:   # square, 1:1
        text, bottom, side = 0.05, 0.08, 0.06
    else:                # wide, 16:9
        text, bottom, side = 0.05, 0.07, 0.06
    return max(14, int(round(min(width, height) * text))), int(round(height * bottom)), int(round(width * side))


def _karaoke_text(cue: dict) -> str:
    """The cue with a sweep tag before each word, so the word turns to the highlight colour while it is spoken.
    A line break stays a line break. Times are in centiseconds and always add up to the cue's length."""
    lines = _ass_text(cue["text"]).split("\\N")
    flat_words = word_timings(cue["text"].replace("\n", " "), float(cue["start"]), float(cue["end"]))
    total_cs = int(round((float(cue["end"]) - float(cue["start"])) * 100))
    durations, used = [], 0
    for number, (_, a, b) in enumerate(flat_words):
        cs = total_cs - used if number == len(flat_words) - 1 else int(round((b - a) * 100))
        durations.append(max(cs, 0))
        used += durations[-1]
    out_lines, index = [], 0
    for line in lines:
        pieces = []
        for word in line.split():
            if index >= len(durations):
                break
            pieces.append(f"{{\\kf{durations[index]}}}{word} ")
            index += 1
        out_lines.append("".join(pieces).rstrip())
    return "\\N".join(out_lines)


def build_ass(captions: Iterable[dict], width: int, height: int, family: str, highlight: bool = False) -> str:
    """White text with a black outline near the bottom, sized from the picture so that the
    preview and the final render look alike. With `highlight`, each word is swept with a gold
    colour as it is spoken (see word_timings for how the times are found)."""
    size, margin_v, margin_h = caption_layout(width, height)
    outline = max(1.0, round(size / 18, 1))
    family = family.replace(",", " ")
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "WrapStyle: 0",
        "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
        # With highlight, the sweep goes from the secondary colour (white) to the primary one (gold).
        f"Style: Caption,{family},{size},{'&H0000D7FF' if highlight else '&H00FFFFFF'},&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,"
        f"{outline},0,2,{margin_h},{margin_h},{margin_v},1",
        "",
        "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for cue in captions:
        text = _karaoke_text(cue) if highlight else _ass_text(cue["text"])
        lines.append(f"Dialogue: 0,{_ass_time(cue['start'])},{_ass_time(cue['end'])},Caption,,0,0,0,,{text}")
    return "\n".join(lines) + "\n"


def card_layout(width: int, height: int) -> Tuple[int, int]:
    """(font size, side margin) in pixels of a title or closing card: larger than a caption, because it is the only
    thing on the picture while it shows."""
    shape = width / height
    size = min(width, height) * (0.085 if shape < 0.8 else 0.115)
    return max(18, int(round(size))), int(round(width * (0.08 if shape < 0.8 else 0.12)))


def build_cards_ass(cards: Iterable[dict], width: int, height: int, family: str) -> str:
    """The title card and the closing card (Phase 13.3 / 13.5): the person's own words in the middle of the picture,
    white on a soft dark box, fading in and out. They go through libass like the subtitles, so Bengali is shaped
    the same way (conjuncts and vowel signs are right) and the same font file is used."""
    size, margin = card_layout(width, height)
    pad = max(6.0, round(size / 3, 1))
    family = family.replace(",", " ")
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "WrapStyle: 0",
        "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
        # BorderStyle 3 draws a box in the outline colour: black at about 60% opacity
        f"Style: Card,{family},{size},&H00FFFFFF,&H00FFFFFF,&H66000000,&H66000000,0,0,0,0,100,100,0,0,3,{pad},0,5,{margin},{margin},0,1",
        "",
        "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for card in cards:
        lines.append(f"Dialogue: 1,{_ass_time(card['start'])},{_ass_time(card['end'])},Card,,0,0,0,,"
                     f"{{\\fad(350,350)}}{_ass_text(card['text'])}")
    return "\n".join(lines) + "\n"
