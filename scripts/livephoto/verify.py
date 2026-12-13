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
        raise LivePhotoError(f"Live Photo verification failed: {e}") from e
    if not got or str(got) != str(asset_id):
        raise LivePhotoError("Photo and video asset IDs do not match")


def probe_movie(ffprobe: str, movie: Path) -> dict:
    out = run([ffprobe, "-v", "error", "-show_entries",
               "format=duration:stream=index,codec_name,codec_type,codec_tag_string,profile,level,"
               "pix_fmt,width,height,r_frame_rate,start_time,duration,nb_frames:stream_tags=handler_name",
               "-of", "json", str(movie)], "Output duration check")
    try:
        return json.loads(out)
    except json.JSONDecodeError as e:
        raise LivePhotoError("Cannot read output video properties") from e


def verify_video_spec(probe: dict) -> tuple[float, dict, dict]:
    """Returns (duration, video_stream, still_image_stream)."""
    try:
        duration = float(probe["format"]["duration"])
        video = next(s for s in probe["streams"] if s.get("codec_type") == "video")
        still = next(s for s in probe["streams"]
                     if s.get("codec_type") == "data" and s.get("codec_tag_string") == "mebx"
                     and s.get("tags", {}).get("handler_name") == "Core Media Metadata")
    except (KeyError, TypeError, ValueError):
        raise LivePhotoError("Cannot read output video properties")
    except StopIteration:
        raise LivePhotoError("Missing video or still marker track")
    if duration > MAX_DURATION:
        raise LivePhotoError(f"Output duration of {duration:.3f} seconds exceeds the 3 second limit")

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
        raise LivePhotoError(f"Video is incompatible with iPhone Live Photo export: {codec or 'unknown codec'} / {profile or 'unknown profile'} / "
                             f"{pix or 'unknown pixel format'} / Level {level / 10:.1f} / {w}×{h} / {fps:.3f} fps")
    return duration, video, still


def verify_still_marker(ffmpeg: str, movie: Path, still: dict, duration: float) -> float:
    """The marker must exist once, sit at the midpoint and carry the native 0xFF payload."""
    if not _file_contains(movie, STILL_KEY):
        raise LivePhotoError("Missing still-image-time marker")
    try:
        idx, t, n = int(still["index"]), float(still["start_time"]), int(still.get("nb_frames", 1))
    except (KeyError, TypeError, ValueError):
        raise LivePhotoError("Cannot read still frame marker")
    if n != 1:
        raise LivePhotoError("Expected exactly one still frame marker")
    if abs(t - duration / 2) > 0.05:
        raise LivePhotoError(f"Still frame is off center at {t:.3f} of {duration:.3f} seconds")
    payload = run_bytes([ffmpeg, "-v", "error", "-i", str(movie), "-map", f"0:{idx}", "-c", "copy",
                         "-f", "data", "pipe:1"], "Still frame marker verification")
    if len(payload) != 9 or not payload.endswith(b"\xff"):
        raise LivePhotoError("Unexpected iPhone still frame marker value")
    return t
