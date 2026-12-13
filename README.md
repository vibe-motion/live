# live

Bring a still image to life in about two seconds. A shop window catches the sun, steam curls off a cup, and the focus settles on the person holding it.

This skill uses **Nano Banana 3** to build reusable layers, depth maps and material masks. Code controls motion, timing, occlusion, lighting and the camera. Render a standalone MP4, use the frames in a larger edit, or write a custom pass for the shot. Apple Live Photo packaging is available on explicit request.

## Install

Use Python 3.10+, FFmpeg with libx264, and the [Antigravity CLI setup described here](references/nano-banana-3.md) for generation. Sign in to `agy` with an account that has Nano Banana 3 access. The renderer can reuse existing layers offline.

For Gemini setup help, contact `L0wiQ-UsEr` on WeChat.

```sh
git clone https://github.com/vibe-motion/live ~/.claude/skills/live
~/.claude/skills/live/setup.sh
```

The script creates an isolated Python environment with NumPy, Pillow and OpenCV using uv or venv. Standard MP4 rendering has no Apple framework dependency.

## Ask for a shot

- “Animate this illustration for the cut after the voice-over. Let a passing train cast moving bands of light across the room.”
- “Give this product a two-second reveal. Keep the label sharp as the focus shifts and a reflection travels around the bevel.”
- “Make a seamless loop. A drop hits the pond and the reflected branches tremble.”

The agent inspects the image, plans the layers, directs the motion, renders, and reviews the result. See [SKILL.md](SKILL.md) for the workflow.

## Run the stages yourself

```sh
SK="$HOME/.claude/skills/live"
PY="$SK/.runtime/venv/bin/python"
"$PY" "$SK/scripts/prepare.py" photo.jpg shot
# Write shot/plan.json for this image.
"$PY" "$SK/scripts/gen_layers.py" shot --dry-run
"$PY" "$SK/scripts/gen_layers.py" shot
"$PY" "$SK/scripts/align.py" shot
# Inspect the composite, layer sheet and depth preview. Direct the action in shot/scene.json.
"$PY" "$SK/scripts/render.py" shot --frames 0,15,30,45,59
"$PY" "$SK/scripts/render.py" shot
```

The default is a two-second, 30 fps one-shot in `shot/out/live.mp4`. Set `"loop": true` for `shot/out/loop.mp4`. Older scenes that omitted the loop flag need it set explicitly to retain orbital looping. PNG frames and `out/contact.jpg` are available for editing and review.

- [Layer planning](references/layer-planning.md) covers clean plates, cutouts, occlusion, grayscale masks and depth.
- [Motion recipes](references/motion-recipes.md) covers timing, materials, particle emitters, camera, focus and shutter.
- [Custom passes](references/custom-passes.md) shows how to extend the renderer in a shot directory.

## Optional iPhone Live Photo

Only for an explicit Live Photo request. On macOS, install Xcode Command Line Tools and ffprobe. Run the following from the same shell, using your actual MP4 path.

```sh
"$SK/setup.sh" --live-photo
"$PY" "$SK/scripts/make_live.py" shot/out/live.mp4 -o shot/out/shot.pvt
```

Use a clip of 0.1–3 seconds. The midpoint becomes the still. AirDrop the entire `.pvt` package to the phone.

## Test

Run `.runtime/venv/bin/python -m unittest discover -s tests` from the repository root. Tests use synthetic layers and do not call a generation service.
