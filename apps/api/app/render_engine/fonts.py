"""Find a font that can draw the subtitles, without any font library.

A subtitle in a font that lacks a letter shows an empty box, and nothing in FFmpeg warns
about it. So the font file is opened here (its `cmap` table lists the characters it covers)
and a font is used only if it covers every character of the captions.
"""
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Set

FONT_SUFFIXES = (".ttf", ".otf")
# Looked at first, in this order. Bengali-capable families lead; the plain Latin ones follow.
PREFERRED = ("hindsiliguri", "notosansbengali", "notoserifbengali", "kalpurush", "solaimanlipi", "siyamrupali",
             "lohit-bengali", "freesans", "freeserif", "dejavusans", "liberationsans", "notosans", "arial")
SYSTEM_DIRS = ("/usr/share/fonts", "/usr/local/share/fonts", "~/.fonts", "~/.local/share/fonts",
               "/Library/Fonts", "/System/Library/Fonts", "C:/Windows/Fonts")
IGNORED_CHARACTERS = {"\u200b", "\u200c", "\u200d", "\ufeff", "\n", "\r", "\t", " "}


@dataclass(frozen=True)
class FontInfo:
    path: Path
    family: str
    codepoints: frozenset = field(repr=False)

    def missing(self, text: str) -> List[str]:
        return sorted({ch for ch in text if ch not in IGNORED_CHARACTERS and ord(ch) not in self.codepoints})


def _tables(data: bytes) -> dict:
    if data[:4] == b"ttcf":
        raise ValueError("font collections are not supported")
    count = struct.unpack(">H", data[4:6])[0]
    tables = {}
    for index in range(count):
        tag, _checksum, offset, length = struct.unpack(">4sIII", data[12 + 16 * index:28 + 16 * index])
        tables[tag.decode("latin-1")] = (offset, length)
    return tables


def _cmap(data: bytes, offset: int) -> Set[int]:
    _version, count = struct.unpack(">HH", data[offset:offset + 4])
    found: Set[int] = set()
    for index in range(count):
        platform, encoding, sub = struct.unpack(">HHI", data[offset + 4 + 8 * index:offset + 12 + 8 * index])
        if (platform, encoding) not in ((0, 3), (0, 4), (0, 6), (3, 1), (3, 10)):
            continue
        start = offset + sub
        fmt = struct.unpack(">H", data[start:start + 2])[0]
        if fmt == 4:
            segments = struct.unpack(">H", data[start + 6:start + 8])[0] // 2
            ends = struct.unpack(f">{segments}H", data[start + 14:start + 14 + 2 * segments])
            begins = struct.unpack(f">{segments}H", data[start + 16 + 2 * segments:start + 16 + 4 * segments])
            for first, last in zip(begins, ends):
                if first != 0xFFFF:
                    found.update(range(first, last + 1))
        elif fmt == 12:
            groups = struct.unpack(">I", data[start + 12:start + 16])[0]
            for group in range(groups):
                first, last, _glyph = struct.unpack(">III", data[start + 16 + 12 * group:start + 28 + 12 * group])
                found.update(range(first, min(last, 0x10FFFF) + 1))
    return found


def _family(data: bytes, offset: int) -> str:
    _format, count, string_offset = struct.unpack(">HHH", data[offset:offset + 6])
    names = {}
    for index in range(count):
        platform, encoding, _lang, name_id, length, position = struct.unpack(
            ">HHHHHH", data[offset + 6 + 12 * index:offset + 18 + 12 * index])
        if name_id not in (1, 16):
            continue
        raw = data[offset + string_offset + position:offset + string_offset + position + length]
        try:
            text = raw.decode("utf-16-be") if platform in (0, 3) else raw.decode("mac_roman")
        except UnicodeDecodeError:
            continue
        if text.strip():
            names.setdefault((name_id, platform in (0, 3)), text.strip())
    for key in ((16, True), (1, True), (16, False), (1, False)):
        if key in names:
            return names[key]
    return ""


def read_font(path: Path) -> Optional[FontInfo]:
    """The family and covered characters of a TrueType or OpenType file, or None if unreadable."""
    try:
        data = Path(path).read_bytes()
        tables = _tables(data)
        if "cmap" not in tables or "name" not in tables:
            return None
        family = _family(data, tables["name"][0])
        codepoints = _cmap(data, tables["cmap"][0])
    except (OSError, ValueError, struct.error, IndexError):
        return None
    if not family or not codepoints:
        return None
    return FontInfo(path=Path(path), family=family, codepoints=frozenset(codepoints))


def _is_regular(path: Path) -> bool:
    name = path.stem.lower()
    return not any(word in name for word in ("bold", "italic", "oblique", "light", "thin", "black", "condensed",
                                              "mono", "narrow", "semi", "extra", "heavy", "medium"))


def _rank(path: Path) -> int:
    name = path.stem.lower().replace(" ", "").replace("_", "").replace("-", "")
    for position, wanted in enumerate(PREFERRED):
        if wanted.replace("-", "") in name:
            return position
    return len(PREFERRED)


def candidate_fonts(font_dirs: Sequence[Path], limit: int = 4000) -> List[Path]:
    """Font files in the given folders (searched first, in order), then in system folders."""
    seen: List[Path] = []
    roots = [Path(d).expanduser() for d in font_dirs] + [Path(d).expanduser() for d in SYSTEM_DIRS]
    for root in roots:
        if not root.is_dir():
            continue
        try:
            files = [p for p in root.rglob("*") if p.suffix.lower() in FONT_SUFFIXES and p.is_file()]
        except OSError:
            continue
        seen.extend(sorted(files, key=lambda p: (not _is_regular(p), _rank(p), str(p))))
        if len(seen) >= limit:
            break
    return seen[:limit]


def find_font(text: str, font_dirs: Iterable[Path] = ()) -> Optional[FontInfo]:
    """The first font that covers every character of `text`, or None."""
    for path in candidate_fonts(list(font_dirs)):
        info = read_font(path)
        if info is not None and not info.missing(text):
            return info
    return None
