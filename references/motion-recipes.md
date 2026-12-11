# Motion design (`scene.json`) for a 2 s seamless loop

## Loop rules
- Every motion is a function of θ = 2π·t/duration. `freq` must be a **whole number** of cycles per loop;
  then frame N equals frame 0. One-shot moves (a sweep) must start and end off-screen/invisible (like `sheen`).
- The Live Photo step requires ≤3 s; keep `duration` 2.0 and `fps` 30 (Live Photo is 30 fps).
- Subtle beats busy: camera ≤10 design px, props ≤2 px, rotations ≤1°. Let one hero motion tell the story
  (breathing, hair in wind, train rumble, steam, leaves) and keep the rest supportive.

## Schema
```json
{
  "fps": 30, "duration": 2.0, "zoom": "auto", "size": [1080, 1440], "depth_scale": 1.4,
  "camera": {"x": 18, "y": 5.0, "fx": 1, "fy": 2, "phase_y": 0.4, "dolly": 0.03, "dolly_phase": 0.9,
             "pivot": 0.5, "rumble": 0.0, "rumble_freq": [6, 14]},
  "layers": [ { "name": "...", "depth": 0.6, "depth_mode": "continuous", "depth_strength": 1.0,
                "effects": [], "shadow": {}, "split": [], "phase_step": 1.7,
                "rumble": 1.0, "hidden": false } ],
  "fx": [ ... ]
}
```
- `size` optional: default short side 1080, long side ≤1920 (the Live Photo / H.264 L4.2 limit).
- `zoom: "auto"` crops just enough that full-frame layers never reveal edges; or give a number (e.g. 1.05).

### Camera (applies to every layer by its depth)
| key | meaning |
|---|---|
| `x`, `y` | Lissajous drift amplitude (design px) for a layer with depth 1 |
| `fx`, `fy`, `phase_y` | integer frequencies (1, 2 = figure-8) and phase of the y term |
| `dolly`, `dolly_phase` | push-in/out: scale = 1 + dolly·(depth − pivot)·sin(θ+phase) |
| `pivot` | zero-parallax focal depth (default `0.0` for legacy flat scenes; auto-set ~`0.4–0.6` when depth maps are used so foreground and background orbit in opposite directions) |
| `rumble`, `rumble_freq` | vertical vibration (design px), two integer harmonics; per layer multiplied by its `rumble` (default 1 for depth ≥ 0, 0.3 behind) |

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
| type | params (defaults) | use |
|---|---|---|
| `float` | `x`, `y`, `freq` 1, `phase` | gentle drift: clouds, floating objects, boats |
| `bounce` | `amp` 1.5, `freq` 6, `sharp` 3, `phase` | small hops from vibration (luggage, cups) |
| `rock` | `deg` 0.5, `freq` 6, `pivot` "bottom", `phase` | wobble around base; hanging signs (pivot top: `[x, y]`) |
| `pulse` | `amp` 0.01, `freq` 1, `pivot` "center" | breathing glow, heartbeat, lamp |
| `spin` | `turns` 1, `pivot` "center" | wheels, fans, clock hands (integer turns per loop) |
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
**Interior with window, on a train/bus** — view depth -1.5 + `flicker`; plate 0.1–0.15; camera rumble 0.25;
props split + `bounce`/`rock` freq 6 with `phase_step` 1.7; furniture 0.55–0.85; person 1.0 with `breathe` +
`sway` on hair; fx glow + sheen + vignette + grain.

**Portrait** — plate 0.05; person 0.8 with `breathe` (pivot at waist) and `sway` on hair (freq 1, amp 2–3);
foreground element 1.3; camera x 6, y 3, dolly 0.015; vignette.

**Landscape** — sky/extend -1.0 with `float` x 6 (clouds); far hills 0.1; mid trees 0.4 with `sway` small;
foreground grass 1.2 with `sway` amp 3 axis x; camera x 10, y 2, fx 1, fy 1.

**Product** — backdrop 0; product 0.6 with `float` y 3 + `pulse` 0.006; props 0.9 with `float` phases offset;
camera dolly 0.02; sheen mask only if the plate has a glass/screen hole.

## QA
- `render.py --frames 0,15,30,45` and look at `out/contact.jpg` — layers should shift relative to each other.
- Full render prints the loop-seam ratio (last→first diff ÷ neighbouring diffs): 0.7–1.3 is seamless.
  Larger means a non-integer `freq`, a non-looping custom effect, or a sweep that is visible at t=0.
- Watch for edge reveals (raise `zoom`), cut-off split pieces (enlarge boxes), halos (lower shadow opacity), and
  holes showing the extend layer's edge (raise extend `margin` in plan.json and re-run align.py).
