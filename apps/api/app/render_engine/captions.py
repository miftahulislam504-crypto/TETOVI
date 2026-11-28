"""Subtitle files for the renderer: SRT (also exported) and ASS (drawn into the picture)."""
from typing import Iterable, List, Tuple

from app.voice_engine.subtitles import Cue, format_srt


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
    captions stand higher, clear of that strip and of the characters' feet (see canvas.py).
    """
    shape = width / height
    if shape < 0.8:      # tall, 9:16: a little larger, because a phone screen is small
        text, bottom, side = 0.056, 0.15, 0.05
    elif shape < 1.25:   # square, 1:1
        text, bottom, side = 0.05, 0.08, 0.06
    else:                # wide, 16:9
        text, bottom, side = 0.05, 0.07, 0.06
    return max(14, int(round(min(width, height) * text))), int(round(height * bottom)), int(round(width * side))


def build_ass(captions: Iterable[dict], width: int, height: int, family: str) -> str:
    """White text with a black outline near the bottom, sized from the picture so that the
    preview and the final render look alike."""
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
        f"Style: Caption,{family},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,"
        f"{outline},0,2,{margin_h},{margin_h},{margin_v},1",
        "",
        "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for cue in captions:
        lines.append(f"Dialogue: 0,{_ass_time(cue['start'])},{_ass_time(cue['end'])},Caption,,0,0,0,,{_ass_text(cue['text'])}")
    return "\n".join(lines) + "\n"
