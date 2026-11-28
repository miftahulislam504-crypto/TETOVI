"""Checks for images the user uploads to replace a background or a character.

Only raster images are accepted. An SVG upload could carry a script, and the frames are
shown in the user's browser, so SVG is not allowed.
"""
from typing import Optional

MAX_ASSET_BYTES = 6 * 1024 * 1024
KINDS = ("background", "character")
EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}


def sniff_image(data: bytes) -> Optional[str]:
    """The MIME type of PNG, JPEG or WebP data, judged by its first bytes; otherwise None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None
