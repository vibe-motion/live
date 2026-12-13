"""Locate external tools and run them with consistent error handling."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from .errors import LivePhotoError

PACKAGE_DIR = Path(__file__).resolve().parent
# shared skill runtime: <skill>/.runtime (built by <skill>/setup.sh)
RUNTIME_DIR = Path(os.environ.get("IMAGE_LIVE_LOOP_RUNTIME", PACKAGE_DIR.parents[1] / ".runtime"))
WRITER_NAME = "live_photo_video_writer"
EXTRA_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
TIMEOUT = 600


def find_executable(name: str) -> str | None:
    """$NAME_PATH override -> PATH -> common install dirs."""
    candidates = [
        os.environ.get(f"{name.upper()}_PATH"),
        shutil.which(name),
        str(Path.home() / ".local" / "bin" / name),
        f"/opt/homebrew/bin/{name}",
        f"/usr/local/bin/{name}",
        f"/usr/bin/{name}",
    ]
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def find_writer() -> str | None:
    """$LIVE_PHOTO_WRITER_PATH override -> livephoto/.runtime/live_photo_video_writer."""
    for c in (os.environ.get("LIVE_PHOTO_WRITER_PATH"), str(RUNTIME_DIR / WRITER_NAME)):
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def require_tools() -> dict[str, str]:
    """Return paths of ffmpeg / ffprobe / native writer, or raise with what is missing."""
    ffmpeg, ffprobe, writer = find_executable("ffmpeg"), find_executable("ffprobe"), find_writer()
    if not ffmpeg or not ffprobe:
        raise LivePhotoError("Missing FFmpeg or ffprobe (brew install ffmpeg)")
    if not writer:
        raise LivePhotoError("Missing Live Photo writer. Run ./setup.sh --live-photo in the skill directory.")
    try:
        import makelive  # noqa: F401
    except Exception as e:
        raise LivePhotoError(f"Cannot load makelive. Run ./setup.sh --live-photo and use its Python interpreter. {e}") from e
    return {"ffmpeg": ffmpeg, "ffprobe": ffprobe, "writer": writer}


def dependency_status() -> tuple[bool, str]:
    try:
        require_tools()
        return True, "Live Photo writer and FFmpeg ready"
    except LivePhotoError as e:
        return False, str(e)


def _env() -> dict[str, str]:
    return {**os.environ, "PATH": f"{os.environ.get('PATH', '')}:{EXTRA_PATH}"}


def run(command: list[str], description: str) -> str:
    """Run, merge stderr into stdout, return stripped text; raise LivePhotoError on failure."""
    try:
        p = subprocess.run(command, check=False, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, timeout=TIMEOUT, env=_env())
    except subprocess.TimeoutExpired as e:
        raise LivePhotoError(f"{description} timed out") from e
    except OSError as e:
        raise LivePhotoError(f"Cannot start {description}: {e}") from e
    out = p.stdout.strip()
    if p.returncode != 0:
        raise LivePhotoError(f"{description} failed:\n{out[-1800:] if out else f'Exit code {p.returncode}'}")
    return out


def run_bytes(command: list[str], description: str) -> bytes:
    """Run and return raw stdout bytes (stderr kept separate for the error message)."""
    try:
        p = subprocess.run(command, check=False, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=TIMEOUT, env=_env())
    except subprocess.TimeoutExpired as e:
        raise LivePhotoError(f"{description} timed out") from e
    except OSError as e:
        raise LivePhotoError(f"Cannot start {description}: {e}") from e
    if p.returncode != 0:
        err = p.stderr.decode("utf-8", errors="replace").strip()
        raise LivePhotoError(f"{description} failed:\n{err[-1800:] if err else f'Exit code {p.returncode}'}")
    return p.stdout
