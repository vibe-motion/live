---
name: image-live-loop
description: 把一张图片用 Nano Banana 3 拆解为图层与深度图，设计 2–3 秒的 2.5D 分层动画（视差主导时做无缝循环，氛围/叙事向优先自然单程运镜与光影），再转为 iPhone 实况照片（Live Photo .pvt）。Use when the user wants to turn a still image / illustration / photo into an iPhone Live Photo, layered 2.5D motion, atmospheric push-in, or parallax loop — e.g. "图片拆图层做动画", "2.5D 动起来", "做成 live 图/实况照片", "parallax loop from an image". Requires macOS and the Antigravity CLI (agy) with Nano Banana 3 access.
---

# Image → layers → 2.5D motion → iPhone Live Photo

Self-contained pipeline. Nano Banana 3 access (via `agy`) is bundled in `scripts/nb3.py`; no
other skill is needed.

## Prerequisites (check first, stop and tell the user if missing)

1. **macOS** with Xcode command line tools (`xcode-select --install`) and **ffmpeg/ffprobe** with libx264.
2. **Nano Banana 3 via Antigravity CLI**: `agy` on PATH (or `AGY_BIN`), already signed in once interactively
   with a Google account that has Nano Banana 3. Details, quirks, prompting rules: [references/nano-banana-3.md](references/nano-banana-3.md).
3. One-time: `./setup.sh` in this skill folder (builds `.runtime/`: Python venv with numpy/pillow/opencv/makelive
   and the native Live Photo writer). Then use `PY=<skill>/.runtime/venv/bin/python` for every script.

```bash
SK=<absolute path of this skill>; PY=$SK/.runtime/venv/bin/python
[ -x "$PY" ] || "$SK/setup.sh"
```

## Workflow

Use one project folder per image (e.g. `./<image-stem>_live/`). All coordinates in plan/scene files are
**design px = pixels of `<project>/source.png`**.

### 1. Prepare
```bash
$PY $SK/scripts/prepare.py IMAGE PROJECT
```
Center-crops to the nearest Nano Banana 3 ratio (1:1, 2:3, 3:2, 3:4, 4:3, 9:16, 16:9) so generated layers map
1:1 onto the source. Report how much was cropped if it is noticeable.

### 2. Plan layers (you decide)
Look at `PROJECT/source.png` and write `PROJECT/plan.json`: 3–6 layers, **back to front**, each of kind
`extend` (scene seen through a window/opening, extended beyond the frame), `plate` (clean background with the
foreground removed; optional transparent `holes`) or `cutout` (one element or group, isolated, hidden parts
completed). Schema, how to choose the split, wording tips: [references/layer-planning.md](references/layer-planning.md).
Preview prompts with `--dry-run`.

### 3. Generate with Nano Banana 3
```bash
$PY $SK/scripts/gen_layers.py PROJECT            # parallel layers + NB3 depth map, auto-retries
$PY $SK/scripts/gen_layers.py PROJECT --only girl,depth  # regenerate selected layers or depth map
```
~40–60 s for all layers + depth map in parallel (add `--no-depth` or `"depth": false` in `plan.json` to skip depth). Outputs `PROJECT/layers/raw/`.

### 4. Align and check
```bash
$PY $SK/scripts/align.py PROJECT
```
Registers layers (scale + bounded ECC for plate/cutout; SIFT placement for extend, grown to cover holes),
tone-matches, builds clean per-layer continuous depth maps from `layers/raw/depth.*` (occluded zones filled via
planar-trend inpainting so foreground depth never bleeds into the background), auto-calibrates `scene.json` depths,
and writes `layers/composite.jpg`, `layers/sheet.jpg`, and `layers/depth_preview.jpg`. **Look at all three images.**
If a layer is wrong or the depth map has an albedo inversion (e.g., bright snow/clouds closer than dark rocks), fix
`plan.json` (use a custom near→far `"depth"` list) and re-run step 3 with `--only`, then step 4.

### 5. Design the motion and render

**Loop vs. one-shot policy (important):**
- **Seamless looping (`"loop": true`) is optional** — use it **only when a parallax camera move is explicitly the main animation** (e.g. orbital / figure-8 2.5D parallax, 2.0 s, integer `freq`).
- **Otherwise, do NOT force looping.** For atmospheric, portrait, cinematic, or narrative Live Photos (slow push-in, drifting light/mist/particles, wind-blown hair, quiet character moment), set `"loop": false` (`duration`: 2.0–3.0 s at 30 fps) and prioritize mood, pacing, and storytelling — using `render.py`'s one-shot camera (`drift`, `dolly_to`, `push`, `ease`) and layer effects (`drift`, fractional `freq`), **or** a custom scene-specific renderer on top of the extracted NB3 layers & depth maps, then pack directly with `make_live.py`.

Edit `PROJECT/scene.json`: `loop` (`true` for parallax loops, `false` for one-shot), `duration` (2.0–3.0 s), `depth`,
`depth_mode` (`"continuous"` for receding terrain/architecture/ground/sloped foregrounds vs `"rigid"` for flat
cutouts), `depth_strength` (`0–1`), `camera` (`orbit` or `oneshot` + `pivot`), splits for groups, per-layer
effects (`drift`, `bounce`, `rock`, `float`, `pulse`, `breathe`, `sway`, `flicker`, `spin`), shadows, and fx.
Effect catalog and scene recipes: [references/motion-recipes.md](references/motion-recipes.md).
```bash
$PY $SK/scripts/render.py PROJECT --frames 0,15,30,45   # quick preview -> out/contact.jpg
$PY $SK/scripts/render.py PROJECT                       # all frames -> out/loop.mp4 (loop=true) or out/live.mp4 (loop=false)
```
View `out/contact.jpg`. Keep motion subtle and story-driven; when `"loop": true`, check the loop-seam ratio (~0.7–1.3).
When `"loop": false`, judge pacing, atmosphere, and the midpoint cover frame instead.

### 6. Live Photo
```bash
$PY $SK/scripts/make_live.py PROJECT            # auto-picks latest out/live.mp4 or out/loop.mp4 -> PROJECT/out/<project>.pvt
$PY $SK/scripts/make_live.py any.mp4 -o x.pvt   # any 0.1–3 s clip (including custom-rendered scenes)
```
Transcodes to 30 fps H.264 High@4.2 (≤1080×1920 / 1920×1080), writes the content identifier and native
still-image-time marker at the midpoint, packs `.pvt`, and verifies everything. Never overwrites an existing `.pvt`
when invoked with `-o`.

## Deliver
- `out/live.mp4` (one-shot) or `out/loop.mp4` (seamless parallax loop), `out/<name>.pvt` (Live Photo), `layers/*.png` (the decomposition).
- Tell the user: AirDrop the whole `.pvt` package (Finder → Share → AirDrop) and it lands in Photos as a Live
  Photo; do not rename only the outer folder (package, JPG and MOV must share one basename).
- Mention anything you changed or could not get right (crop, regenerated layers, artifacts).
