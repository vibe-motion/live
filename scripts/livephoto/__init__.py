"""livephoto — turn a video clip (0.1–3 s) into an iPhone Live Photo (.pvt package).

Derived from the LivePhotoMaker desktop app (generator core + native AVFoundation writer,
v1.0.4) and its command-line port (no PySide6; atomic publish, frame-count check,
fps-before-trim fix). Packing/pairing uses makelive (https://github.com/RhetTbull/makelive).

Python:
    from livephoto import make_live_photo
    result = make_live_photo("clip.mp4", "clip.pvt", start=0, end=2)

Needs macOS, ffmpeg/ffprobe (libx264), Xcode CLT; run <skill>/setup.sh --live-photo once.
"""
from __future__ import annotations

import os
from pathlib import Path

from .errors import LivePhotoError
from .pipeline import LivePhotoRequest, LivePhotoResult, generate_live_photo
from .tools import dependency_status, find_executable
from .transcode import probe_duration_ms

__all__ = ["make_live_photo", "generate_live_photo", "LivePhotoRequest", "LivePhotoResult",
           "LivePhotoError", "dependency_status"]


def make_live_photo(video: str | os.PathLike, output: str | os.PathLike | None = None,
                    start: float = 0.0, end: float | None = None, progress=None) -> LivePhotoResult:
    """Seconds-based convenience wrapper. `end` defaults to min(start + 3 s, video end);
    `output` defaults to ~/Downloads/<video name>.pvt."""
    src = Path(video).expanduser().resolve()
    start_ms = int(round(start * 1000))
    if end is None:
        ffprobe = find_executable("ffprobe")
        if not ffprobe:
            raise LivePhotoError("ffprobe was not found")
        dur = probe_duration_ms(ffprobe, src)
        if dur is None:
            raise LivePhotoError("Unknown video duration. Specify end.")
        end_ms = min(dur, start_ms + 3000)
    else:
        end_ms = int(round(end * 1000))
    out = Path(output) if output else Path.home() / "Downloads" / f"{src.stem}.pvt"
    return generate_live_photo(LivePhotoRequest(src, start_ms, end_ms, out), progress)
