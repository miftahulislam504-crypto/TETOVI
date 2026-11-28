"""Run FFmpeg: report progress, stop when asked, keep the error text.

FFmpeg's progress report (`-progress pipe:1`) and its errors are read from one stream by a
background thread, so a quiet process can still be cancelled and a chatty one cannot fill a
pipe and stall.
"""
import queue
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional

from app.render_engine.errors import RenderCancelled, RenderError

_PROGRESS_LINE = re.compile(r"^([a-z_0-9]+)=(.*)$")
TAIL_LINES = 12


def _pump(stream, lines: "queue.Queue") -> None:
    try:
        for raw in iter(stream.readline, b""):
            lines.put(raw.decode("utf-8", errors="replace").rstrip("\r\n"))
    finally:
        lines.put(None)


def run_ffmpeg(args: List[str], *, ffmpeg: str = "ffmpeg", cwd: Optional[Path] = None,
               timeout: float = 3600.0, on_frame: Optional[Callable[[int], None]] = None,
               should_cancel: Optional[Callable[[], bool]] = None) -> str:
    """Run FFmpeg with `args` and return the last lines it printed.

    Raises RenderCancelled when `should_cancel()` turns true and RenderError on any failure.
    """
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
               "-progress", "pipe:1", "-nostats", *args]
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   cwd=str(cwd) if cwd else None)
    except FileNotFoundError as exc:
        raise RenderError("ffmpeg was not found. Install FFmpeg or set FFMPEG_PATH.") from exc
    lines: "queue.Queue" = queue.Queue()
    reader = threading.Thread(target=_pump, args=(process.stdout, lines), daemon=True)
    reader.start()

    tail: List[str] = []
    started = time.monotonic()
    finished_reading = False
    try:
        while not finished_reading:
            if should_cancel is not None and should_cancel():
                raise RenderCancelled("The render was stopped.")
            if time.monotonic() - started > timeout:
                raise RenderError(f"ffmpeg took longer than {timeout:.0f} s and was stopped.")
            try:
                line = lines.get(timeout=0.2)
            except queue.Empty:
                continue
            if line is None:
                finished_reading = True
                continue
            match = _PROGRESS_LINE.match(line)
            if match:
                if match.group(1) == "frame" and on_frame is not None:
                    try:
                        on_frame(int(match.group(2)))
                    except ValueError:
                        pass
                continue
            if line.strip():
                tail.append(line)
                del tail[:-TAIL_LINES]
        code = process.wait(timeout=30)
    except BaseException:
        process.kill()
        process.wait()
        raise
    finally:
        reader.join(timeout=2)
        process.stdout.close()
    if code != 0:
        raise RenderError("ffmpeg failed: " + (" | ".join(tail[-6:]) or f"exit code {code}"))
    return "\n".join(tail)
