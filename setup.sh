#!/bin/sh
# One-time setup for the image-live-loop skill (macOS).
#  - compiles the AVFoundation Live Photo helper  -> .runtime/live_photo_video_writer
#  - creates .runtime/venv with numpy, pillow, opencv, makelive
#  - checks ffmpeg / agy
set -eu
skill="$(cd "$(dirname "$0")" && pwd -P)"
rt="$skill/.runtime"
mkdir -p "$rt"

[ "$(uname)" = "Darwin" ] || { echo "macOS is required (AVFoundation)"; exit 1; }
xcrun --find clang >/dev/null 2>&1 || { echo "Xcode command line tools missing: xcode-select --install"; exit 1; }

/usr/bin/xcrun clang -fobjc-arc -O2 -mmacosx-version-min=12.0 -Wno-deprecated-declarations \
    -framework AVFoundation -framework CoreMedia -framework Foundation \
    "$skill/scripts/livephoto/native/live_photo_video_writer.m" -o "$rt/live_photo_video_writer.building"
mv -f "$rt/live_photo_video_writer.building" "$rt/live_photo_video_writer"

PKGS="numpy pillow opencv-python-headless"
MAKELIVE='makelive @ git+https://github.com/RhetTbull/makelive.git@40abfa4a5bc458609ddb9087d3a2743a826103a4'
if command -v uv >/dev/null 2>&1; then
    [ -x "$rt/venv/bin/python" ] || uv venv "$rt/venv"
    uv pip install --python "$rt/venv/bin/python" $PKGS "$MAKELIVE" || \
        uv pip install --python "$rt/venv/bin/python" $PKGS 'makelive==0.7.0'
else
    [ -x "$rt/venv/bin/python" ] || python3 -m venv "$rt/venv"
    "$rt/venv/bin/pip" install -q $PKGS "$MAKELIVE" || "$rt/venv/bin/pip" install -q $PKGS 'makelive==0.7.0'
fi

ok=1
command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1 || { echo "!! ffmpeg/ffprobe missing: brew install ffmpeg"; ok=0; }
command -v agy >/dev/null 2>&1 || [ -n "${AGY_BIN:-}" ] || { echo "!! agy (Antigravity CLI) missing — Nano Banana 3 is required, see references/nano-banana-3.md"; ok=0; }
[ $ok = 1 ] && echo "ready. python: $rt/venv/bin/python"
