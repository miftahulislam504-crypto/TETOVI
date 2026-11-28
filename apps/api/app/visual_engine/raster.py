"""SVG to PNG through FFmpeg (its librsvg decoder), so no new dependency is needed.

PNG is optional: the SVG is the master frame. When FFmpeg was built without librsvg, PNG
output is reported as unavailable instead of failing the whole generation.
"""
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable


class RasterError(Exception):
    """The SVG could not be converted to PNG."""


class RasterUnavailableError(RasterError):
    """FFmpeg is missing or has no SVG decoder."""


class FrameRasterizer:
    def __init__(self, ffmpeg: str = "ffmpeg", timeout: float = 60.0, runner: Callable = subprocess.run):
        self.ffmpeg = ffmpeg
        self.timeout = timeout
        self._runner = runner
        self._supported = None

    def available(self) -> bool:
        """True when FFmpeg exists and can decode SVG. Checked once."""
        if self._supported is None:
            self._supported = False
            if shutil.which(self.ffmpeg) is not None:
                try:
                    result = self._runner([self.ffmpeg, "-hide_banner", "-decoders"], capture_output=True, timeout=15)
                    listing = result.stdout.decode("utf-8", errors="replace")
                    # FFmpeg names the decoder "librsvg" (its codec is "svg").
                    self._supported = any(line.split()[1:2] in (["librsvg"], ["svg"])
                                          for line in listing.splitlines() if line.strip())
                except (OSError, subprocess.SubprocessError):
                    self._supported = False
        return self._supported

    def svg_to_png(self, svg: str) -> bytes:
        if not self.available():
            raise RasterUnavailableError("This FFmpeg cannot decode SVG (it needs librsvg), so no PNG is made.")
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "frame.svg", Path(tmp) / "frame.png"
            source.write_text(svg, encoding="utf-8")
            command = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                       "-i", str(source), "-frames:v", "1", str(target)]
            try:
                result = self._runner(command, capture_output=True, timeout=self.timeout)
            except subprocess.TimeoutExpired as exc:
                raise RasterError(f"ffmpeg took longer than {self.timeout:.0f} s to draw the frame.") from exc
            except OSError as exc:
                raise RasterUnavailableError("ffmpeg could not be started.") from exc
            if result.returncode != 0 or not target.is_file():
                tail = result.stderr.decode("utf-8", errors="replace").strip()[-300:]
                raise RasterError(f"ffmpeg failed to draw the frame: {tail}")
            return target.read_bytes()
