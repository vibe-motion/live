"""FFmpeg stage: trim to an iPhone-compatible MOV and grab the cover frame."""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from .errors import LivePhotoError
from .tools import run

FPS = 30
# H.264 Level 4.2 allows at most 8,704 macroblocks per frame: keep landscape inside
# 1920x1080 and portrait inside 1080x1920 (square therefore caps at 1080x1080).
SCALE_FILTER = (
    "scale="
    "w='if(gte(iw,ih),min(iw,1920),min(iw,1080))':"
    "h='if(gte(iw,ih),min(ih,1080),min(ih,1920))':"
    "force_original_aspect_ratio=decrease:force_divisible_by=2"
)


def probe_duration_ms(ffprobe: str, path: Path) -> int | None:
    data = json.loads(run([ffprobe, "-v", "error", "-select_streams", "V:0",
                           "-show_entries", "stream=index,duration:format=duration", "-of", "json",
                           str(path)], "Duration check"))
    streams = data.get("streams", [])
    if not streams:
        raise LivePhotoError("Input has no video track")
    for v in (streams[0].get("duration"), data.get("format", {}).get("duration")):
        if v in (None, "N/A"):
            continue
        d = Decimal(v)
        if d.is_finite() and d > 0:
            return int(d * 1000)
    return None


def has_audio(ffprobe: str, path: Path) -> bool:
    return bool(run([ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=index",
                     "-of", "csv=p=0", str(path)], "Audio track check"))


def trim_to_mov(ffmpeg: str, ffprobe: str, src: Path, dst: Path, start_ms: int, end_ms: int) -> None:
    """Cut [start, end) to 30 fps CFR H.264 High@4.2 yuv420p (+AAC if the source has audio)."""
    start, duration = start_ms / 1000, (end_ms - start_ms) / 1000
    # fast input seek to <=5 s before the cut, then frame-accurate trim in the filter graph
    seek_base = max(0.0, start - 5.0)
    rel_start = start - seek_base
    rel_end = rel_start + duration
    audio = has_audio(ffprobe, src)

    graph = (f"[0:V:0]fps=fps={FPS},trim=start={rel_start:.6f}:end={rel_end:.6f},"
             f"setpts=PTS-STARTPTS,{SCALE_FILTER},format=yuv420p[v]")
    if audio:
        graph += f";[0:a:0]atrim=start={rel_start:.6f}:end={rel_end:.6f},asetpts=PTS-STARTPTS[a]"

    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{seek_base:.6f}", "-i", str(src),
           "-filter_complex", graph, "-map", "[v]"]
    if audio:
        cmd += ["-map", "[a]"]
    cmd += ["-sn", "-dn", "-c:v", "libx264", "-preset", "slow", "-crf", "17",
            "-profile:v", "high", "-level:v", "4.2", "-fps_mode", "cfr"]
    if audio:
        cmd += ["-c:a", "aac", "-b:a", "192k"]
    cmd += ["-movflags", "+faststart", str(dst)]
    run(cmd, "Video trim")


def frame_count(ffprobe: str, path: Path) -> int:
    n = run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=nb_frames",
             "-of", "csv=p=0", str(path)], "Trimmed frame count check")
    if not n.isdecimal() or int(n) < 1:
        raise LivePhotoError("Trimmed clip has no usable frames")
    return int(n)


def extract_cover(ffmpeg: str, movie: Path, dst: Path, frame_index: int) -> None:
    """Save one frame as a full-range JPEG (the Live Photo's still image)."""
    run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(movie), "-map", "0:V:0",
         "-frames:v", "1", "-vf", f"select=eq(n\\,{frame_index}),scale=out_range=full,format=yuvj420p",
         "-q:v", "2", str(dst)], "Still extraction")
