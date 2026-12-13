#!/usr/bin/env python3
"""Step 2 — decompose the source into layers (+ optional depth map) with Nano Banana 3 (parallel, with retries).

Reads <project>/plan.json (back-to-front layer list, see references/layer-planning.md):

{
  "style": "loose graphite pencil sketch with white chalk on warm gray toned paper",
  "depth": true,
  "layers": [
    {"name": "scenery", "kind": "extend", "subject": "the outdoor view seen through the window: ...",
     "look": "a realistic daylight photograph", "absent": "the sketched train interior", "ratio": "4:3"},
    {"name": "wall", "kind": "plate", "remove": "the girl, the table, both seats",
     "keep": "the window frame and luggage rack", "holes": "the glass area inside the window frame"},
    {"name": "girl", "kind": "cutout", "subject": "the girl with long hair sitting by the window"},
    {"name": "custom", "prompt": "raw prompt ...", "transparent": true, "ratio": "3:4"}
  ]
}

Writes <project>/layers/raw/<name>.png|jpg (plus layers/raw/depth.jpg when enabled) and <project>/gen/.

usage: gen_layers.py PROJECT_DIR [--only name1,name2,depth] [--no-depth] [--jobs 6] [--retries 3] [--dry-run]
"""
import argparse
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nb3 import NB3Error, agy_available, generate  # noqa: E402

LEAD = "Layer extraction for a short animated shot."


def build_prompt(layer: dict, style: str) -> tuple[str, bool]:
    """Return (prompt, needs_transparency) for a plan entry."""
    if layer.get("prompt"):
        return layer["prompt"], bool(layer.get("transparent", False))
    kind = layer.get("kind", "cutout")
    style = layer.get("style", style) or "same visual style"

    if kind == "plate":
        keep = layer.get("keep")
        p = [LEAD, f"Edit this {style} image to produce a clean background plate.",
             f"Remove {layer['remove']} entirely, and redraw the surfaces that were behind them in exactly "
             f"the same {style}, continuing lines, textures, colors and lighting naturally.",
             (f"Keep {keep} exactly in place with identical size and position; everything else stays unchanged."
              if keep else "Keep everything else exactly in place with identical size, position and framing.")]
        holes = layer.get("holes")
        if holes:
            p.append(f"The {holes} is fully transparent in the alpha channel; the rest of the image is opaque.")
        return " ".join(p), bool(holes)

    if kind == "cutout":
        exclude = layer.get("exclude", "All other elements from the reference")
        p = [LEAD, f"From this {style} image, extract only {layer['subject']}.",
             f"Keep exactly the same pose, size, position in the frame and the same {style}, with solid opaque "
             "fill inside the shapes so nothing behind shows through, isolated on a transparent background.",
             "Complete any parts that were hidden behind other objects.",
             f"{exclude} are absent."]
        return " ".join(p), True

    if kind == "extend":
        look = layer.get("look", f"the same {style}")
        absent = layer.get("absent", "All foreground elements and frames from the reference")
        p = [LEAD, f"Using the reference image only as the source for {layer['subject']}, create a full-frame "
             f"image of that same content rendered as {look}.",
             "Extend it naturally beyond the visible area in every direction so it fills the whole frame edge "
             "to edge, matching the colors, lighting and perspective of the reference.",
             f"{absent} are completely absent."]
        return " ".join(p), False

    raise ValueError(f"unknown layer kind {kind!r} (plate | cutout | extend, or give a raw 'prompt')")


def build_depth_prompt(plan: dict) -> str | None:
    """Return a pixel-aligned near-to-far grayscale inverse-depth prompt, or None if depth is disabled."""
    cfg = plan.get("depth", True)
    if cfg is False:
        return None
    if isinstance(cfg, str):
        return cfg
    if isinstance(cfg, dict) and cfg.get("prompt"):
        return cfg["prompt"]

    if isinstance(cfg, list) and cfg:
        order = [str(x).strip() for x in cfg if str(x).strip()]
    elif isinstance(cfg, dict) and cfg.get("order"):
        order = [str(x).strip() for x in cfg["order"] if str(x).strip()]
    else:
        order = []
        for L in reversed(plan.get("layers", [])):
            desc = L.get("subject") or L.get("keep") or L["name"]
            if L.get("kind") == "plate":
                desc = f"the background/ground surfaces ({desc}), receding smoothly from near ground to far distance"
            elif L.get("kind") == "extend":
                desc = f"the farthest background/view ({desc}), darkest near-black or solid black at the sky/horizon"
            order.append(desc)

    ignore = (cfg.get("ignore") if isinstance(cfg, dict) else None) or (
        "surface color, white snow/cloud/clothing brightness, sunlight, shadows, and surface textures"
    )
    numbered = "; ".join(f"({i}) {item}" for i, item in enumerate(order, 1))
    return (
        "Convert the input image into a high-precision pure grayscale monocular inverse-depth map "
        "(disparity map) for 2.5D camera parallax, locked pixel-for-pixel to the exact geometry, "
        "silhouettes, and framing of the input image with zero shift, cropping, or distortion. "
        "Pure white (#FFFFFF) represents the closest distance to the camera and pure black (#000000) "
        "represents the open sky or farthest infinite horizon. "
        f"Completely ignore {ignore}—encode strictly physical 3D distance from the camera in this exact "
        f"near-to-far order from brightest (closest) to darkest (farthest): {numbered}. "
        "Render clean, crisp depth edges around foreground silhouettes and smooth, noise-free gradients "
        "across receding ground, walls, roofs, water, and sky, as a full-bleed monochrome grayscale image."
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--only", help="comma-separated layer or mask names to (re)generate (use 'depth' for the depth map)")
    ap.add_argument("--no-depth", action="store_true", help="skip generating the NB3 depth map")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--dry-run", action="store_true", help="print prompts only")
    a = ap.parse_args()

    proj = Path(a.project).resolve()
    meta = json.loads((proj / "project.json").read_text())
    plan = json.loads((proj / "plan.json").read_text())
    style = plan.get("style", "")
    only = set(a.only.split(",")) if a.only else None
    raw_dir = proj / "layers" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    source = proj / meta["source"]

    jobs = []
    names = [layer["name"] for layer in plan["layers"]] + list(plan.get("masks", {}))
    if len(set(names)) != len(names) or "depth" in names or any(
            not n or not all(c.isalnum() or c in "_-" for c in n) for n in names):
        sys.exit("Use unique layer and mask names with letters, digits, _ or -. Reserve depth.")
    if only and only.difference(names + ["depth"]):
        sys.exit(f"Unknown layer or mask in --only: {a.only}")
    for L in plan["layers"]:
        if only and L["name"] not in only:
            continue
        prompt, transparent = build_prompt(L, style)
        ratio = L.get("ratio", meta["ratio"])
        refs = [source] + [proj / r for r in L.get("refs", [])]
        jobs.append((L["name"], prompt, ratio, refs, transparent))
        print(f"--- {L['name']}  ratio={ratio} transparent={transparent}\n{prompt}\n", file=sys.stderr)

    for name, subject in plan.get("masks", {}).items():
        if only and name not in only:
            continue
        prompt = (
            "Create a full-frame grayscale compositing mask. Lock framing, perspective and every edge "
            f"to the input image. Paint only {subject} pure white. Everything else is solid black. "
            "Use gray only for partial coverage along soft edges. Opaque image, no text or shading."
        )
        jobs.append((name, prompt, meta["ratio"], [source], False))
        print(f"--- {name} (mask)\n{prompt}\n", file=sys.stderr)

    depth_prompt = None if a.no_depth else build_depth_prompt(plan)
    if depth_prompt and (only is None or "depth" in only):
        jobs.append(("depth", depth_prompt, meta["ratio"], [source], False))
        print(f"--- depth  ratio={meta['ratio']} transparent=False\n{depth_prompt}\n", file=sys.stderr)
    if a.dry_run:
        return 0
    if not agy_available():
        sys.exit("agy (Antigravity CLI) not found — Nano Banana 3 is required. See references/nano-banana-3.md")

    def work(job):
        name, prompt, ratio, refs, transparent = job
        p = generate(prompt, name, ratio, refs, proj / "gen", transparent=transparent, retries=a.retries)
        for old in raw_dir.glob(f"{name}.*"):
            old.unlink()
        dst = raw_dir / f"{name}{p.suffix}"
        shutil.copy2(p, dst)
        return name, dst

    failed = []
    with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as ex:
        futs = {ex.submit(work, j): j[0] for j in jobs}
        for f in as_completed(futs):
            try:
                name, dst = f.result()
                print(f"OK   {name:12s} -> {dst}")
            except NB3Error as e:
                failed.append(futs[f])
                print(f"FAIL {futs[f]:12s} {e}")
    if failed:
        print(f"\nRe-run failed layers with: --only {','.join(failed)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
