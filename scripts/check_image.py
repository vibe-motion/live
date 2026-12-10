#!/usr/bin/env python3
"""Inspect generated raster images: dimensions, mode, and alpha distribution. Optionally generate a checkerboard preview.

Usage: python3 check_image.py a.png b.png [--preview]
"""
import sys
from PIL import Image

args = [a for a in sys.argv[1:] if not a.startswith("--")]
preview = "--preview" in sys.argv

for path in args:
    im = Image.open(path)
    print(f"{path}: {im.size[0]}x{im.size[1]} {im.mode}")
    if "A" not in im.getbands():
        print("  No alpha channel (opaque image)")
        continue
    h = im.getchannel("A").histogram()
    n = sum(h)
    top = max(i for i, c in enumerate(h) if c)
    print(f"  alpha=0 {h[0] / n:.1%} | alpha=255 {h[255] / n:.2%} | "
          f"intermediate values {sum(h[1:255]) / n:.1%} | maximum alpha {top} | alpha 1-9 specks {sum(h[1:10])}")
    if top < 255:
        print("  Note: the subject does not reach alpha=255; the maximum is", top)
    if preview:
        w, hh = im.size
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        tile = Image.new("RGBA", (32, 32), (200, 200, 200, 255))
        for y in range(0, hh, 32):
            for x in range(0, w, 32):
                if (x // 32 + y // 32) % 2:
                    bg.paste(tile, (x, y))
        bg.alpha_composite(im.convert("RGBA"))
        out = path.rsplit(".", 1)[0] + "_preview.jpg"
        bg.convert("RGB").save(out)
        print("  Preview:", out)
