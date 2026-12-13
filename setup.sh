#!/bin/sh
# Install the shot renderer. Apple packaging is a separate, explicit option.
set -eu
case "$*" in
    "") photo=0 ;;
    --live-photo) photo=1 ;;
    *) echo "Usage: ./setup.sh [--live-photo]" >&2; exit 2 ;;
esac
skill="$(cd "$(dirname "$0")" && pwd -P)"
rt="$skill/.runtime"
mkdir -p "$rt"
py="$rt/venv/bin/python"
if command -v uv >/dev/null 2>&1; then
    [ -x "$py" ] || uv venv --python '>=3.10' "$rt/venv"
    install_packages() { uv pip install --python "$py" "$@"; }
else
    [ -x "$py" ] || python3 -m venv "$rt/venv"
    install_packages() { "$py" -m pip install "$@"; }
fi
"$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else "Python 3.10+ required")'
install_packages numpy pillow opencv-python-headless
if ! command -v ffmpeg >/dev/null || ! ffmpeg -hide_banner -encoders 2>/dev/null | grep -q ' libx264 '; then
    echo "Install FFmpeg with libx264 for MP4 encoding." >&2
    exit 1
fi
if ! command -v "${AGY_BIN:-agy}" >/dev/null; then
    echo "Layer generation requires agy with Nano Banana 3 access. Existing projects can still render." >&2
fi
if [ "$photo" = 1 ]; then
    [ "$(uname)" = Darwin ] || { echo "Live Photo export requires macOS." >&2; exit 1; }
    xcrun --find clang >/dev/null 2>&1 || { echo "Run xcode-select --install first." >&2; exit 1; }
    command -v ffprobe >/dev/null || { echo "Install ffprobe for Live Photo export." >&2; exit 1; }
    install_packages 'makelive @ git+https://github.com/RhetTbull/makelive.git@40abfa4a5bc458609ddb9087d3a2743a826103a4' ||
        install_packages 'makelive==0.7.0'
    (cd "$skill/scripts" && "$py" -c 'from livephoto.native import build_writer; build_writer()')
fi
echo "Ready. Python: $py"
