"""Post-build checks: asset-id pairing, iPhone video spec, still-image-time marker."""
from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

from .errors import LivePhotoError
from .tools import run, run_bytes

MAX_DURATION = 3.0005
STILL_KEY = b"com.apple.quicktime.still-image-time"


def _file_contains(path: Path, needle: bytes) -> bool:
    overlap, prev = max(0, len(needle) - 1), b""
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            buf = prev + chunk
            if needle in buf:
                return True
            prev = buf[-overlap:] if overlap else b""
    return False


def verify_pair(cover: Path, movie: Path, asset_id: str) -> None:
    try:
        from makelive import is_live_photo_pair
        got = is_live_photo_pair(cover, movie)
    except Exception as e:
        raise LivePhotoError(f"实况照片验证失败：{e}") from e
    if not got or str(got) != str(asset_id):
        raise LivePhotoError("照片和视频的 Asset ID 未匹配")


def probe_movie(ffprobe: str, movie: Path) -> dict:
    out = run([ffprobe, "-v", "error", "-show_entries",
               "format=duration:stream=index,codec_name,codec_type,codec_tag_string,profile,level,"
               "pix_fmt,width,height,r_frame_rate,start_time,duration,nb_frames:stream_tags=handler_name",
               "-of", "json", str(movie)], "成品时长验证")
    try:
        return json.loads(out)
    except json.JSONDecodeError as e:
        raise LivePhotoError("无法读取成品视频的兼容性信息") from e


def verify_video_spec(probe: dict) -> tuple[float, dict, dict]:
    """Returns (duration, video_stream, still_image_stream)."""
    try:
        duration = float(probe["format"]["duration"])
        video = next(s for s in probe["streams"] if s.get("codec_type") == "video")
        still = next(s for s in probe["streams"]
                     if s.get("codec_type") == "data" and s.get("codec_tag_string") == "mebx"
                     and s.get("tags", {}).get("handler_name") == "Core Media Metadata")
    except (KeyError, TypeError, ValueError):
        raise LivePhotoError("无法读取成品视频的兼容性信息")
    except StopIteration:
        raise LivePhotoError("成品缺少视频轨道或实况照片关键帧元数据轨")
    if duration > MAX_DURATION:
        raise LivePhotoError(f"成品时长为 {duration:.3f} 秒，超过 3 秒限制")

    codec, profile, pix = (str(video.get(k, "")) for k in ("codec_name", "profile", "pix_fmt"))
    try:
        level, w, h = int(video.get("level", 0)), int(video.get("width", 0)), int(video.get("height", 0))
        fps = float(Fraction(str(video.get("r_frame_rate", "0/1"))))
    except (TypeError, ValueError):
        level, w, h, fps = 0, 0, 0, 0.0
    mbs = ((w + 15) // 16) * ((h + 15) // 16)
    ok = (codec == "h264" and profile == "High" and pix == "yuv420p" and level == 42 and w > 0 and h > 0
          and w % 2 == 0 and h % 2 == 0 and max(w, h) <= 1920 and min(w, h) <= 1080 and mbs <= 8704
          and abs(fps - 30.0) <= 0.01)
    if not ok:
        raise LivePhotoError(f"成品视频不符合 iPhone 兼容规格：{codec or '未知编码'} / {profile or '未知 Profile'} / "
                             f"{pix or '未知像素格式'} / Level {level / 10:.1f} / {w}×{h} / {fps:.3f} fps")
    return duration, video, still


def verify_still_marker(ffmpeg: str, movie: Path, still: dict, duration: float) -> float:
    """The marker must exist once, sit at the midpoint and carry the native 0xFF payload."""
    if not _file_contains(movie, STILL_KEY):
        raise LivePhotoError("成品缺少 still-image-time 关键帧标记")
    try:
        idx, t, n = int(still["index"]), float(still["start_time"]), int(still.get("nb_frames", 1))
    except (KeyError, TypeError, ValueError):
        raise LivePhotoError("无法读取实况照片关键帧标记")
    if n != 1:
        raise LivePhotoError("实况照片关键帧标记数量不正确")
    if abs(t - duration / 2) > 0.05:
        raise LivePhotoError(f"实况照片关键帧没有位于视频中点：{t:.3f} / {duration:.3f} 秒")
    payload = run_bytes([ffmpeg, "-v", "error", "-i", str(movie), "-map", f"0:{idx}", "-c", "copy",
                         "-f", "data", "pipe:1"], "实况照片关键帧标记验证")
    if len(payload) != 9 or not payload.endswith(b"\xff"):
        raise LivePhotoError("实况照片关键帧标记值不符合 iPhone 原生格式")
    return t
