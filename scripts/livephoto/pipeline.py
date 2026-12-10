"""Orchestrates the stages: trim -> cover -> native metadata -> pack -> verify -> publish."""
from __future__ import annotations

import os
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import native, package, transcode, verify
from .errors import LivePhotoError
from .tools import require_tools

MIN_MS, MAX_MS = 100, 3000
Progress = Callable[[str, int], None]


@dataclass(frozen=True)
class LivePhotoRequest:
    input_path: Path
    start_ms: int
    end_ms: int
    output_path: Path


@dataclass(frozen=True)
class LivePhotoResult:
    output: Path
    asset_id: str
    duration: float
    still_image_time: float
    size_bytes: int
    width: int
    height: int
    video_profile: str = "H.264 High L4.2"


def _validate(req: LivePhotoRequest) -> tuple[Path, Path]:
    src = req.input_path.expanduser().resolve()
    out = req.output_path.expanduser().absolute()
    length = req.end_ms - req.start_ms
    if not src.is_file():
        raise LivePhotoError(f"找不到输入视频：{src}")
    if req.start_ms < 0 or not (MIN_MS <= length <= MAX_MS):
        raise LivePhotoError("片段时长必须在 0.1–3 秒之间")
    if out.suffix != ".pvt":
        raise LivePhotoError("输出文件名必须以 .pvt 结尾")
    if os.path.lexists(out):
        raise LivePhotoError("目标位置已经存在同名文件")
    return src, out


def generate_live_photo(req: LivePhotoRequest, progress: Progress | None = None) -> LivePhotoResult:
    notify = progress or (lambda _m, _p: None)
    src, out = _validate(req)
    t = require_tools()
    ffmpeg, ffprobe, writer = t["ffmpeg"], t["ffprobe"], t["writer"]

    notify("正在准备…", 5)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="LivePhotoMaker-") as tmp:
        work = Path(tmp)
        name = out.stem  # package, JPEG and MOV must share this basename
        trimmed, movie, cover = work / f".{name}.trimmed.mov", work / f"{name}.mov", work / f"{name}.jpg"

        notify("正在裁剪视频…", 18)
        transcode.trim_to_mov(ffmpeg, ffprobe, src, trimmed, req.start_ms, req.end_ms)

        notify("正在生成中间帧封面…", 42)
        transcode.extract_cover(ffmpeg, trimmed, cover, transcode.frame_count(ffprobe, trimmed) // 2)

        notify("正在写入实况照片关键帧…", 54)
        asset_id = str(uuid.uuid4()).upper()
        native.write_live_metadata(writer, trimmed, movie, asset_id)

        notify("正在打包 .pvt…", 64)
        pkg = package.pack_pvt(cover, movie, asset_id)
        inner_cover, inner_movie = pkg / cover.name, pkg / movie.name

        notify("正在验证实况照片…", 78)
        verify.verify_pair(inner_cover, inner_movie, asset_id)
        duration, video, still = verify.verify_video_spec(verify.probe_movie(ffprobe, inner_movie))
        still_time = verify.verify_still_marker(ffmpeg, inner_movie, still, duration)

        notify("正在保存 .pvt…", 90)
        package.publish(pkg, out)

    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    notify("生成完成", 100)
    return LivePhotoResult(out, asset_id, duration, still_time, size,
                           int(video.get("width", 0)), int(video.get("height", 0)))
