"""Render presets. One scale factor of the canvas, one frame rate, one encoder setting."""
from dataclasses import dataclass
from typing import Dict, Tuple

from app.visual_engine.canvas import canvas_size


@dataclass(frozen=True)
class Quality:
    id: str
    label: str
    scale: float      # of the canvas drawn by the visual engine (1080p for 16:9)
    fps: int
    preset: str       # x264 speed/size trade-off
    crf: int          # x264 quality, lower is better
    audio_bitrate: str


QUALITIES: Dict[str, Quality] = {
    "preview": Quality("preview", "Preview (360p, quick)", 1 / 3, 12, "veryfast", 28, "96k"),
    "standard": Quality("standard", "Standard (720p)", 2 / 3, 24, "fast", 22, "160k"),
    "final": Quality("final", "Final (1080p)", 1.0, 30, "medium", 18, "192k"),
}
DEFAULT_QUALITY = "final"


def get_quality(quality_id: str) -> Quality:
    try:
        return QUALITIES[quality_id]
    except KeyError:
        raise ValueError(f"quality must be one of: {', '.join(QUALITIES)}.") from None


def output_size(aspect_ratio: str, quality: Quality) -> Tuple[int, int]:
    """Pixel size of the video. Always even, as H.264 with 4:2:0 colour requires."""
    width, height = canvas_size(aspect_ratio)
    even = lambda value: max(2, int(round(value * quality.scale / 2)) * 2)
    return even(width), even(height)
