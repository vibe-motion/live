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
        raise argparse.ArgumentTypeError("请输入非负秒数，精确到毫秒，例如 1.250") from e


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="livephoto", description="从视频生成 iPhone Live Photo (.pvt)")
    p.add_argument("video", type=Path, help="本地视频")
    p.add_argument("--start", type=timestamp_ms, default=0, help="起始秒数，默认 0")
    p.add_argument("--end", type=timestamp_ms, help="结束秒数，默认起点后 3 秒与视频末尾取较早者")
    p.add_argument("-o", "--output", type=Path, help="输出 .pvt，默认 ~/Downloads/视频名.pvt")
    p.add_argument("-q", "--quiet", action="store_true", help="不打印进度")
    a = p.parse_args(argv)

    if sys.platform != "darwin":
        p.exit(1, "需要 macOS 的 AVFoundation。\n")
    progress = None if a.quiet else (lambda m, pct: print(f"[{pct:3d}%] {m}", file=sys.stderr))
    try:
        src = a.video.expanduser().resolve()
        if not src.is_file():
            raise LivePhotoError(f"找不到输入视频：{src}")
        ffprobe = find_executable("ffprobe")
        if not ffprobe:
            raise LivePhotoError("找不到 ffprobe")
        dur = probe_duration_ms(ffprobe, src)
        end = a.end
        if end is None:
            if dur is None:
                raise LivePhotoError("无法确定视频时长，请用 --end 指定结束秒数")
            end = min(dur, a.start + 3000)
        if dur is not None and (a.start >= dur or end > dur):
            raise LivePhotoError(f"时间范围超出视频时长（{dur / 1000:.3f} 秒）")
        out = a.output or Path.home() / "Downloads" / f"{a.video.stem}.pvt"
        r = generate_live_photo(LivePhotoRequest(src, a.start, end, out), progress)
        d = asdict(r)
        d["output"] = str(r.output)
        print(json.dumps({**d, "start_ms": a.start, "end_ms": end}, ensure_ascii=False))
    except (LivePhotoError, InvalidOperation, OSError, ValueError) as e:
        p.exit(1, f"{e}\n")
    return 0
