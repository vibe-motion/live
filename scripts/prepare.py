#!/usr/bin/env python3
"""Step 1 — set up a project folder from one image.

Center-crops the image to the nearest aspect ratio Nano Banana 3 supports (1:1, 2:3, 3:2,
3:4, 4:3, 9:16, 16:9) so every generated layer maps 1:1 onto the source, then writes:

  <project>/source.png     working source (design space = its pixel grid)
  <project>/project.json   {"source", "ratio", "design": [w, h], "original": ...}

usage: prepare.py IMAGE PROJECT_DIR [--ratio 3:4]
"""
import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nb3 import RATIOS, nearest_ratio, ratio_value  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("project")
    ap.add_argument("--ratio", choices=RATIOS, help="force a ratio (default: nearest supported)")
    a = ap.parse_args()

    src = Path(a.image).expanduser().resolve()
    proj = Path(a.project).expanduser().resolve()
    proj.mkdir(parents=True, exist_ok=True)
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    w, h = im.size
    ratio = a.ratio or nearest_ratio(w, h)
    r = ratio_value(ratio)
    # largest centred crop with exactly ratio r, dims divisible by the ratio terms
    rw, rh = (int(x) for x in ratio.split(":"))
    k = min(w // rw, h // rh)
    cw, ch = k * rw, k * rh
    x0, y0 = (w - cw) // 2, (h - ch) // 2
    crop = im.crop((x0, y0, x0 + cw, y0 + ch))
    crop.save(proj / "source.png")
    meta = {"source": "source.png", "ratio": ratio, "design": [cw, ch],
            "original": {"path": str(src), "size": [w, h], "crop": [x0, y0, cw, ch]}}
    (proj / "project.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    lost = 1 - (cw * ch) / (w * h)
    print(json.dumps({**meta, "cropped_away": f"{lost:.1%}", "exact_ratio": cw / ch == r}, ensure_ascii=False))


if __name__ == "__main__":
    main()
