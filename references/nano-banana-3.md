# Nano Banana 3 via Antigravity CLI (bundled: `scripts/nb3.py`)

## Requirements
- **Antigravity CLI** (`agy`) installed and on PATH, or set `AGY_BIN=/path/to/agy`.
- Signed in **once interactively** (run `agy` and finish Google sign-in). Print mode cannot sign in.
- The Google account must have Nano Banana 3 access in Antigravity. Check the account before generation.
- Verified with `agy 1.5.27`. Re-verify after CLI updates.

Quick check: `$PY scripts/nb3.py --prompt "A small red apple on a wooden table, soft window light." --name test --ratio 1:1 --out /tmp/nb3test`

## How nb3.py drives agy
`agy` has no image subcommand; its agent calls a built-in `generate_image` tool (model fixed server-side).
`nb3.py`:
1. Copies reference images into an empty temp workspace (ImagePaths must be inside it).
2. Runs `agy --dangerously-skip-permissions -p <instructions> --output-format json` with stdin closed, asking for
   exactly one `generate_image` call with **verbatim** `Prompt`, `ImageName`, `AspectRatio` (always passed —
   ratio in prose alone falls back to 1:1) and absolute `ImagePaths`.
3. Finds the file in `~/.gemini/antigravity-cli/brain/<conversation_id>/` (override with `AGY_BRAIN_DIR`) and
   copies it to `<out>/agy-<time>-<name>/<name>.png|jpg` with `prompt.txt`, `agy.json`, `stderr.log`, `result.json`.
4. `generate(..., transparent=True, retries=3)` retries when no image came back (e.g. `HTTP 503 No capacity
   available for model gemini-nano-banana-3`) or when a transparent request came back fully opaque.

Python API: `from nb3 import generate, generate_once, nearest_ratio, has_real_transparency`.

## Tool limits
- Parameters: Prompt, ImageName, ImagePaths, AspectRatio only (`1:1` `2:3` `3:2` `3:4` `4:3` `9:16` `16:9`).
  No seed, resolution, mask, variant count or multi-layer export.
- Output ≈1 MP (`1024×1024`, `864×1152` at 3:4, `1264×848` at 3:2, `1376×768` at 16:9). Transparent requests give
  native 8-bit RGBA PNG; opaque ones are often JPEG.
- Edits follow AspectRatio, not the input's pixel size — that is why `prepare.py` crops the source to a supported ratio.
- Empty alpha regions can contain specks (alpha 1–5): treat alpha < 16 as empty (align.py does).
- One image per call, ~20–50 s each; ~17k–33k orchestration tokens per call. Run layers in parallel (gen_layers does).
- Outputs carry an invisible SynthID watermark.

## Prompting rules (what worked for layer extraction)
- Write a brief, not tags: **intent → subject & materials → setting → lighting → style**. Start with the purpose
  ("Layer extraction for a short animated shot.").
- Name the medium precisely and reuse the same `style` string for every layer so line weight/paper/colors match.
- Lock geometry: "Keep exactly the same pose, size, position in the frame". With the source as reference and the
  same aspect ratio, outputs usually land within ~1 px of the original.
- Scope edits with a keep clause: "Remove X entirely … keep Y exactly in place; everything else unchanged."
- Semantic negatives: say what is absent/present ("The seats and wall are absent") instead of "no …".
- **Transparency**: write "isolated on a transparent background" / "… is fully transparent in the alpha channel".
  Never mention "checkerboard" (it gets painted in), and avoid "white/black/solid background" (edge fringes).
- Ask for "solid opaque fill inside the shapes" for sketches/line art, otherwise interiors come back transparent
  and the background shows through the character.
- Ask to "complete any parts hidden behind other objects" for cutouts, and to "redraw the surfaces behind them"
  for plates — this is what makes parallax reveal plausible content.
- For things seen through openings use `extend`: the reference is only the content source; ask for the native
  look (e.g. a photograph even if the frame is a sketch) and for it to extend beyond the visible area.
- **Depth maps**: request a pure grayscale inverse-depth (disparity) map (`#FFFFFF` = closest, `#000000` = sky/infinity)
  locked pixel-for-pixel at the matching ratio (`< 0.5 px` alignment verified). Always specify an explicit near-to-far
  scene order and instruct the model to ignore snow/cloud/surface brightness — generic depth prompts suffer from albedo
  inversions (bright clouds or snow reading closer than darker rocks). Combine depth maps with semantic layers rather than
  single-image depth warping, and anchor a character's scalar `depth` to the ground beneath their feet if NB3 adds
  portrait pop-out bias.

## Beyond extraction

- For a material matte, specify one region in white and all protected regions in black. Grayscale
  represents coverage. A depth map instead represents distance. Keep them separate.
- For a light pass, request the identical scene with just one practical light turned on. Register
  it to the original, isolate the positive difference in linear light, and animate the light contribution.
- For moving parts, request a clean base and matching alternate poses on transparent backgrounds.
  Pin recognizable landmarks and inspect every silhouette. Use articulated geometry for a turn.
- Generate a reflection, caustic texture or displaced surface separately when it must move at a
  different speed. Drive its coordinates in code so the texture remains coherent over time.

## Troubleshooting
| Symptom | Fix |
|---|---|
| `agy executable not found` | install Antigravity CLI or set `AGY_BIN` |
| no image, reply mentions sign-in | run `agy` interactively once and sign in |
| `503 … No capacity` | transient; nb3 retries with backoff; re-run `--only` later |
| transparent layer came back opaque | retried automatically; if persistent, simplify the subject and restate "isolated on a transparent background" |
| layer drifted / re-composed | add stronger "same size and position" wording; align.py ECC fixes ≤3% drift |
| wrong ratio | check `result.json` → `image`; ratio must be one of the supported values |
