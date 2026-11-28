"""Byte-range support for audio responses. Safari will not play an <audio> element
from a server that ignores Range requests."""
import re
from pathlib import Path
from typing import Iterator, Optional, Tuple

_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")


class RangeNotSatisfiable(Exception):
    pass


def parse_byte_range(header: Optional[str], size: int) -> Optional[Tuple[int, int]]:
    """(first, last) byte positions, inclusive, or None when the whole file is wanted.

    Only a single range is supported; anything else is served as the whole file.
    Raises RangeNotSatisfiable when the range starts beyond the end of the file.
    """
    if not header:
        return None
    match = _RANGE.match(header.strip())
    if not match:
        return None
    first, last = match.groups()
    if first == "" and last == "":
        return None
    if first == "":  # suffix range: the last N bytes
        length = int(last)
        if length == 0:
            raise RangeNotSatisfiable()
        return max(size - length, 0), size - 1
    start = int(first)
    end = int(last) if last != "" else size - 1
    if start >= size or end < start:
        raise RangeNotSatisfiable()
    return start, min(end, size - 1)


def iter_file_range(path: Path, first: int, last: int, chunk: int = 1 << 20) -> Iterator[bytes]:
    """The bytes first..last (inclusive) of a file, a block at a time, so a large video is never held in memory."""
    with Path(path).open("rb") as handle:
        handle.seek(first)
        remaining = last - first + 1
        while remaining > 0:
            block = handle.read(min(chunk, remaining))
            if not block:
                break
            remaining -= len(block)
            yield block
