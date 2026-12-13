"""python -m livephoto VIDEO [--start S] [--end S] [--output X.pvt]"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .errors import LivePhotoError
from .pipeline import LivePhotoRequest, generate_live_photo
from .tools import find_executable
from .transcode import probe_duration_ms


def timestamp_ms(value: str) -> int:
    try:
        ms = Decimal(value) * 1000
        if not ms.is_finite() or ms < 0 or ms != ms.to_integral_value():
            raise ValueError
        return int(ms)
    except (InvalidOperation, ValueError, OverflowError) as e:
        raise argparse.ArgumentTypeError("Enter nonnegative seconds with up to three decimal places, e.g. 1.250") from e


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="livephoto", description="Convert a video to an iPhone Live Photo (.pvt)")
    p.add_argument("video", type=Path, help="local video")
    p.add_argument("--start", type=timestamp_ms, default=0, help="start in seconds (default 0)")
    p.add_argument("--end", type=timestamp_ms, help="end in seconds (default up to 3 seconds after start)")
    p.add_argument("-o", "--output", type=Path, help="output package (default ~/Downloads/VIDEO.pvt)")
    p.add_argument("-q", "--quiet", action="store_true", help="hide progress")
    a = p.parse_args(argv)

    if sys.platform != "darwin":
        p.exit(1, "Live Photo packaging requires AVFoundation on macOS.\n")
    progress = None if a.quiet else (lambda m, pct: print(f"[{pct:3d}%] {m}", file=sys.stderr))
    try:
        src = a.video.expanduser().resolve()
        if not src.is_file():
            raise LivePhotoError(f"Input video not found: {src}")
        ffprobe = find_executable("ffprobe")
        if not ffprobe:
            raise LivePhotoError("ffprobe was not found")
        dur = probe_duration_ms(ffprobe, src)
        end = a.end
        if end is None:
            if dur is None:
                raise LivePhotoError("Unknown duration. Set --end in seconds.")
            end = min(dur, a.start + 3000)
        if dur is not None and (a.start >= dur or end > dur):
            raise LivePhotoError(f"Time range exceeds the video duration ({dur / 1000:.3f} seconds)")
        out = a.output or Path.home() / "Downloads" / f"{a.video.stem}.pvt"
        r = generate_live_photo(LivePhotoRequest(src, a.start, end, out), progress)
        d = asdict(r)
        d["output"] = str(r.output)
        print(json.dumps({**d, "start_ms": a.start, "end_ms": end}, ensure_ascii=False))
    except (LivePhotoError, InvalidOperation, OSError, ValueError) as e:
        p.exit(1, f"{e}\n")
    return 0
