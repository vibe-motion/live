#!/usr/bin/env python3
"""Step 5 — convert the rendered clip (out/live.mp4 or out/loop.mp4) into an iPhone Live Photo (.pvt).

usage: make_live.py PROJECT_DIR [--name NAME] [--start 0] [--end 3]
       make_live.py VIDEO.mp4 -o OUT.pvt          (any video; 0.1-3 s clip)

The .pvt package (JPEG + MOV + metadata.plist, same basename) is AirDrop-able straight
into Photos. Cover frame and still-image-time are at the clip midpoint.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from livephoto.cli import main as live_cli  # noqa: E402


def _find_project_video(proj: Path) -> Path:
    out_dir = proj / "out"
    candidates = [p for p in (out_dir / "live.mp4", out_dir / "loop.mp4") if p.is_file()]
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        return max(candidates, key=lambda p: p.stat().st_mtime)
    raise SystemExit(f"no rendered video found in {out_dir} (expected live.mp4 or loop.mp4 — run render.py first)")


def main():
    args = sys.argv[1:]
    if args and Path(args[0]).is_dir():
        proj = Path(args[0]).resolve()
        rest = args[1:]
        name = proj.name
        if "--name" in rest:
            k = rest.index("--name")
            name = rest[k + 1]
            del rest[k:k + 2]
        src = _find_project_video(proj)
        out = proj / "out" / f"{name}.pvt"
        if out.exists():
            import shutil
            shutil.rmtree(out)
        args = [str(src), "-o", str(out), *rest]
    return live_cli(args)


if __name__ == "__main__":
    raise SystemExit(main())
