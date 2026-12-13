"""Native AVFoundation stage (ObjC helper in native/live_photo_video_writer.m).

Copies the compressed samples untouched into a new QuickTime movie and adds:
  * com.apple.quicktime.content.identifier = asset UUID (movie metadata)
  * com.apple.quicktime.still-image-time   = SInt8 0xFF timed metadata at the midpoint
"""
from __future__ import annotations

from pathlib import Path

from .tools import PACKAGE_DIR, RUNTIME_DIR, WRITER_NAME, run

SOURCE = PACKAGE_DIR / "native" / f"{WRITER_NAME}.m"


def build_writer(output: Path = RUNTIME_DIR / WRITER_NAME) -> Path:
    """Compile the helper with Xcode command line tools (same flags as setup.sh)."""
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_suffix(".building")
    run(["/usr/bin/xcrun", "clang", "-fobjc-arc", "-O2", "-mmacosx-version-min=12.0",
         "-Wno-deprecated-declarations", "-framework", "AVFoundation", "-framework", "CoreMedia",
         "-framework", "Foundation", str(SOURCE), "-o", str(tmp)], "Native helper compilation")
    tmp.replace(output)
    return output


def write_live_metadata(writer: str, src: Path, dst: Path, asset_id: str) -> str:
    return run([writer, str(src), str(dst), asset_id], "Live Photo metadata write")
