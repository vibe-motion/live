---
name: live
description: Bring a still photo, illustration, poster, or generated frame to life as a short, art-directed video shot. Use for image animation, cinematic inserts for code-driven video, local motion, animated lighting, 2.5D camera moves, seamless loops, or explicit iPhone Live Photo requests. Use Nano Banana 3 via agy for assets and code for motion. Default to a roughly two-second MP4. Export a Live Photo only on explicit request.
---

# Direct one memorable shot

Start with the image. Find the small event that would make someone watch it twice. Give it a cause, a visible response, and a finish. A gust tips a paper lantern, a moving shadow crosses a face, then the tassel catches up. A subtle shot can have a strong payoff.

**Default delivery is a finished video** (`out/live.mp4`, about two seconds at 30 fps). Match the surrounding edit's timing, resolution and frame rate when supplied. “Live”, “bring this to life”, and “animate” describe motion. Only an explicit request for an Apple/iPhone Live Photo or `.pvt` triggers the optional export below. A seamless loop is a separate creative choice.

## 1. Read the frame and plan the action

- Inspect the source at full resolution. Identify the focal point, existing light, occlusion, material, gravity, wind direction, and what must remain exact. Protect facial features, typography, product geometry and intentional negative space.
- Decide what changes **inside** the picture even with the camera locked. Name the action in one sentence. Plan an opening, a peak, and a final composition that cuts well. A useful starting rhythm is anticipation through 0.3 s, action by 1.2 s, follow-through to 2 s. Vary it to fit the image.
- Pick the smallest set of techniques that makes that action convincing. Stage foreground, subject and distance. Motivate camera movement and focus with the event. Offset secondary motion in timing and amplitude. A locked camera is valid.
- For an existing code video, check neighboring shots and project conventions. Work in its asset tree. Keep repeatable code and assets available for retiming.

## 2. Build the missing assets with Nano Banana 3

Use the directory containing this file as `SK`. The bundled client needs Antigravity CLI (`agy`) signed in with Nano Banana 3 access. See [generation notes](references/nano-banana-3.md). Use existing verified layers when available. If generation is unavailable, report which assets are missing and continue any useful work with supplied assets.

```sh
SK="$HOME/.claude/skills/live"
PY="$SK/.runtime/venv/bin/python"
[ -x "$PY" ] || "$SK/setup.sh"
"$PY" "$SK/scripts/prepare.py" input.png shot
```

Inspect `shot/source.png`. Preparation center-crops to a supported ratio. If that cuts essential detail, pad or extend the composition first. Coordinates below are source pixels.

Write `shot/plan.json` using [layer planning](references/layer-planning.md). Plan for the actual reveal. Ask for a clean plate behind the hero, completed hidden edges, transparent moving parts, and a depth map where perspective matters. Request separate grayscale `masks` for localized refraction, light, or wind. For a bespoke effect, generate consistent alternate states, a reflection plate, or a texture with `scripts/nb3.py`. Keep exact lettering and logos from the original. Reuse assets across frames to avoid flicker.

```sh
"$PY" "$SK/scripts/gen_layers.py" shot --dry-run
"$PY" "$SK/scripts/gen_layers.py" shot
"$PY" "$SK/scripts/align.py" shot
```

Inspect `layers/composite.jpg`, `layers/sheet.jpg`, any `layers/depth_preview.jpg`, and raw masks. Check edges, duplicate subjects, occlusion fills, and bright objects mistaken for near ones. Fix the plan and use `--only NAME,depth` to regenerate selectively, then realign. Existing scene edits survive realignment. Recheck the calibrated depths after changes.

## 3. Animate with code

Edit the draft `shot/scene.json`. Read [motion recipes](references/motion-recipes.md) for parameters and a complete example. The draft is a starting camera test. Design the actual action before delivery.

- Give one effect the lead. Pin fabric at its attachment, advect steam from a moving cup, refract only reflected light on water, or time a glint to a product turn. Use masks and staggered keyframes. Put particles on the correct side of the subject.
- Use continuous depth for receding surfaces, rigid layers for graphics and faces. Place the camera anchor on the detail that should hold its position. Choose focus, light direction and shutter deliberately.
- **Write scene-specific code whenever it improves the shot.** See [custom passes](references/custom-passes.md). Use meshes, procedural shaders, physically motivated simulation, vector paths, or actual 3D geometry when appropriate. For a large viewpoint change, reconstruct the surfaces and get missing views from Nano Banana 3. Preserve anatomy and contact points.
- Default to a one-way shot. Set `"loop": true` for a deliberate seamless cycle. Close every motion, light and emitter at the seam.

## 4. Render, critique, refine

```sh
"$PY" "$SK/scripts/render.py" shot --frames 0,10,24,38,50,59
"$PY" "$SK/scripts/render.py" shot
```

Adapt indices to duration and fps. Inspect `out/contact.jpg` and the frames around the peak at full size. Watch the clip at speed when possible. Does the event read at phone size? Is the ending intentional? Check edge reveals, texture swimming, flicker, broken silhouettes, particle resets, and focus on the wrong detail. Simplify distracting motion. Correct problems and render again. For loops inspect the wrap in motion and check the reported seam ratio.

Deliver the MP4 (`out/loop.mp4` for loops) or the requested integration. Keep `plan.json`, `scene.json`, the layers and any custom code with the project. Mention significant crops, regenerated details, and remaining artifacts.

## Optional Apple export

**Only when explicitly requested**, use macOS with Xcode Command Line Tools and ffprobe. Check that the midpoint works as a cover. Package the selected 0.1–3 s clip after finishing the motion.

```sh
"$SK/setup.sh" --live-photo
"$PY" "$SK/scripts/make_live.py" shot/out/live.mp4 -o shot/out/shot.pvt
```

Use the actual rendered path, including for loops or custom renders. AirDrop the entire package. The outer package, JPG and MOV must share a basename.
