# Motion design (`scene.json`) for Live Photos (2–3 s)

## Loop vs. One-shot policy
- **Seamless looping (`"loop": true`) is optional — only require it when a parallax camera move is explicitly the main animation** (e.g. orbital / figure-8 2.5D parallax). In loop mode, every motion is a function of θ = 2π·t/duration with integer `freq` (whole cycles per loop) so frame N meets frame 0; sweeps (like `sheen`) start and end off-screen.
- **Otherwise (`"loop": false`), do NOT force looping.** For atmospheric, portrait, cinematic, or narrative Live Photos (slow push-in, drifting clouds/mist/light, wind-blown hair, quiet character moment), set `"loop": false` and prioritize mood, atmosphere, and visual storytelling over looping.
- **Duration & fps**: Live Photo requires ≤3.0 s at 30 fps. Use `2.0` s for tight parallax loops and `2.0–3.0` s for atmospheric / one-shot scenes.
- **Cover frame**: `make_live.py` extracts the Live Photo cover image at the **midpoint** (`t ≈ 0.5`). One-shot `drift` defaults to `centered: true` so the original framing is preserved right at the midpoint.
- **Custom scene-specific renderer**: When a non-looping scene needs bespoke atmospheric FX beyond `scene.json` (falling snow/petals, volumetric light shafts, water ripples, drifting embers, focus rack), write a custom Python renderer on top of `layers/*.png`, `layers.json`, and `layers/depth_*.png`, output a 2.0–3.0 s 30 fps MP4 (e.g. `out/live.mp4`), and pack it directly with `make_live.py`.
- Subtle beats busy: let one hero motion tell the story (push-in, breathing, hair in wind, drifting mist, train rumble, sunlight shift) and keep supporting elements restrained.

## Schema
Parallax loop (`"loop": true`, default):
```json
{
  "loop": true, "fps": 30, "duration": 2.0, "zoom": "auto", "size": [1080, 1440], "depth_scale": 1.4,
  "camera": {"x": 18, "y": 5.0, "fx": 1, "fy": 2, "phase_y": 0.4, "dolly": 0.03, "dolly_phase": 0.9,
             "pivot": 0.5, "rumble": 0.0, "rumble_freq": [6, 14]},
  "layers": [ { "name": "...", "depth": 0.6, "depth_mode": "continuous", "depth_strength": 1.0,
                "effects": [], "shadow": {}, "split": [], "phase_step": 1.7,
                "rumble": 1.0, "hidden": false } ],
  "fx": [ ... ]
}
```
One-shot atmospheric / cinematic (`"loop": false`):
```json
{
  "loop": false, "fps": 30, "duration": 2.5, "zoom": "auto", "depth_scale": 1.4,
  "camera": {"mode": "oneshot", "drift": [8, -2], "dolly_to": 0.03, "push": 0.025,
             "ease": "ease_out", "pivot": 0.5},
  "layers": [ ... ],
  "fx": [ ... ]
}
```
- `loop` optional: defaults to `true` for backward compatibility. Renders `out/loop.mp4` when `true` and `out/live.mp4` when `false`.
- `size` optional: default short side 1080, long side ≤1920 (the Live Photo / H.264 L4.2 limit).
- `zoom: "auto"` crops just enough that full-frame layers never reveal edges; or give a number (e.g. 1.05).

### Camera (applies to every layer by its depth)
| key | mode | meaning |
|---|---|---|
| `mode` | all | `"orbit"` (default when `loop: true`) or `"oneshot"` (default when `loop: false`) |
| `pivot` | all | zero-parallax focal depth (default `0.0` for legacy flat scenes; auto-set ~`0.4–0.6` when depth maps are used so foreground and background separate around the subject) |
| `rumble`, `rumble_freq` | all | vertical vibration (design px), two harmonics; per layer multiplied by its `rumble` (default 1 for depth ≥ 0, 0.3 behind) |
| `x`, `y`, `fx`, `fy`, `phase_y` | `orbit` | Lissajous drift amplitude (design px) for depth 1, integer frequencies (1, 2 = figure-8), and y phase |
| `dolly`, `dolly_phase` | `orbit` | oscillatory push-in/out: `scale = 1 + dolly·(depth − pivot)·sin(θ + phase)` |
| `drift` | `oneshot` | `[dx, dy]` total pan in design px; centered (`-drift/2 → +drift/2`) by default so the midpoint keeps source framing (set `"centered": false` for `0 → drift`) |
| `from`, `to` | `oneshot` | explicit `[x, y]` start and end camera offsets (overrides `drift`) |
| `dolly_from`, `dolly_to` | `oneshot` | eased parallax push-in/out from `dolly_from` (default `0`) to `dolly_to` (`scale = 1 + dg·(depth − pivot)`) |
| `push`, `push_from`, `push_to` | `oneshot` | global cinematic camera zoom-in (`1 + push_from → 1 + push_to`, independent of depth; e.g. `"push": 0.03`) |
| `ease` | `oneshot` | easing curve: `"smoothstep"` (default), `"smootherstep"`, `"ease_out"`, `"ease_in"`, `"sine_in_out"`, `"linear"` |

### Layer fields
| key | meaning |
|---|---|
| `depth` | mean parallax depth for the layer (auto-measured from NB3 depth map when present). Adjust this scalar to pin a character/tree to the exact ground depth beneath its feet/roots |
| `depth_mode` | `"continuous"` (per-pixel 2.5D warp from `layers/depth_<name>.png`, best for receding architecture, courtyards, roads, floors, mountains, sloped foreground railings) or `"rigid"` (flat plane, best for thin props or flat cutouts) |
| `depth_strength` | `0–1` blend of internal 3D depth relief (`k(x,y) = depth + strength·(k_raw − k_med)`). Use `1.0` on architecture/terrain, `0.2–0.4` on people/trees for gentle volume without shear, `0.0` for rigid |
| `shadow` | `{"blur": 10, "opacity": 0.18, "offset": [-3, 3], "depth": -0.12}` soft contact shadow drawn behind the layer |
| `split` | list of boxes `[x0,y0,x1,y1]` or `{"box": [...], "pivot": [x,y], "effects": [...]}`; each piece animates independently (pivot default = bottom centre) |
| `phase_step` | phase offset (rad) added per split piece so pieces don't move in unison |
| `rumble` | multiplier of camera rumble for this layer |

### Per-layer effects (`effects: [...]`)
When `"loop": false`, `freq` and `turns` may be fractional (e.g. `0.5` for a slow half-breath or gentle settle).

| type | params (defaults) | use |
|---|---|---|
| `drift` | `x` 0, `y` 0, `scale` 0, `deg` 0, `bright` 0, `pivot` "center", `ease` "smoothstep", `centered` true, `start` 0, `end` 1 | one-shot eased translation/scale/rotation/brightness (clouds, mist, light rays, drifting boats, subtle settle) |
| `float` | `x`, `y`, `freq` 1, `phase` | gentle oscillatory drift: clouds, floating objects, boats |
| `bounce` | `amp` 1.5, `freq` 6, `sharp` 3, `phase` | small hops from vibration (luggage, cups) |
| `rock` | `deg` 0.5, `freq` 6, `pivot` "bottom", `phase` | wobble around base; hanging signs (pivot top: `[x, y]`) |
| `pulse` | `amp` 0.01, `freq` 1, `pivot` "center" | breathing glow, heartbeat, lamp |
| `spin` | `turns` 1, `pivot` "center" | wheels, fans, clock hands (integer turns when `loop: true`, fractional allowed when `loop: false`) |
| `breathe` | `amp` 0.01, `pivot_y`, `falloff` 250, `freq` 1 | chest/shoulders rise: stretches everything above `pivot_y` |
| `sway` | `center` [x,y], `radius` [rx,ry], `amp` 2, `freq` 1, `phase`, `lag` 0.6, `axis` "x" | hair, scarf, leaves, grass, flags, curtains — wave travels downward |
| `flicker` | `amp` 0.04, `freq` 4, `freq2` 2·freq+2 | brightness: passing shadows through a train window, candle, neon |

### Global fx (`fx: [...]`, in order)
| type | params | use |
|---|---|---|
| `glow` | `mask` (plate name with holes), `strength` 0.05, `blur` 60, `freq` 4 | light spilling from windows/openings, pulsing |
| `sheen` | `mask`, `strength` 0.16, `angle` 0.55, `width` 38, `speed` 1.6, `travel_pad` 200 | glass reflection sweeping across the holes once per loop |
| `vignette` | `amount` 0.18 | focus |
| `grain` | `amount` 0.012, `seed` | static paper/film grain (static so it does not boil) |

## Recipes

### One-shot atmospheric / narrative (`"loop": false`, 2.0–3.0 s)
Use when mood, storytelling, or natural motion matters more than an endless parallax orbit:

**Cinematic portrait** — `"loop": false, "duration": 2.5`; camera `{"mode": "oneshot", "drift": [4, -1], "dolly_to": 0.025, "push": 0.02, "ease": "ease_out", "pivot": 0.6}`; person with subtle `breathe` (`freq: 0.7`, `amp: 0.008`) and `sway` on hair (`freq: 0.8`, `amp: 2.5`); background light warming via `drift` (`bright: 0.05`); soft `vignette`.

**Atmospheric landscape / drifting mist** — `"loop": false, "duration": 2.8`; camera `{"mode": "oneshot", "drift": [10, 0], "push": 0.02, "ease": "sine_in_out", "pivot": 0.4}`; sky/clouds `drift` (`x: 18`, `ease: "linear"`); mid trees subtle `sway` (`freq: 0.75`); foreground grass `sway` (`amp: 3`, `freq: 1.0`).

**Quiet narrative moment (minimal/static camera)** — `"loop": false, "duration": 2.5`; camera `{"mode": "oneshot", "push": 0.015, "ease": "smoothstep"}` (or all zeros for a locked-off living photograph); hero subject `breathe` + `sway`; window light `glow` + slow `sheen`; optional custom script for drifting dust/rain/petals before `make_live.py`.

### Seamless parallax loops (`"loop": true`, 2.0 s)
Use when a 2.5D parallax camera orbit is explicitly the main animation:

**Interior with window, on a train/bus** — `"loop": true`; view depth -1.5 + `flicker`; plate 0.1–0.15; camera rumble 0.25;
props split + `bounce`/`rock` freq 6 with `phase_step` 1.7; furniture 0.55–0.85; person 1.0 with `breathe` +
`sway` on hair; fx glow + sheen + vignette + grain.

**Depth-map orbital parallax showcase** — `"loop": true`; receding architecture/courtyard/street with `depth_mode: "continuous"`, `depth_strength: 1.0`; cutouts with `depth_strength: 0.2–0.4`; camera `x: 18, y: 5, fx: 1, fy: 2, dolly: 0.03, pivot: 0.5`.

**Product** — `"loop": true`; backdrop 0; product 0.6 with `float` y 3 + `pulse` 0.006; props 0.9 with `float` phases offset;
camera dolly 0.02; sheen mask only if the plate has a glass/screen hole.

## QA
- `render.py --frames 0,15,30,45` (or start/mid/end frames) and look at `out/contact.jpg` — verify layer separation, framing, and smoothness.
- **When `"loop": true`**: full render prints the loop-seam ratio (last→first diff ÷ neighbouring diffs): 0.7–1.3 is seamless.
  Larger means a non-integer `freq`, a one-shot effect, or a sweep that is visible at t=0.
- **When `"loop": false`**: no loop-seam check is needed; verify natural pacing from frame 0 to the final frame and check that the midpoint frame (`f{n//2}`) makes a strong Live Photo still cover.
- Watch for edge reveals (raise `zoom`), cut-off split pieces (enlarge boxes), halos (lower shadow opacity), and
  holes showing the extend layer's edge (raise extend `margin` in plan.json and re-run align.py).
