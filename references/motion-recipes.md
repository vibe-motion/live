# Directing motion in scene.json

Design in source pixels. The origin is top left. Positive x moves right and positive y moves down.
All times below are fractions of the shot, angles are degrees and phases are radians unless specified.
Use RGB values from 0 to 1. The shot defaults to two seconds at 30 fps.

## Example: a gust reaches a harbor

For a 1200 × 900 source, let a flag catch the gust first. Delay the water response, hold focus on
the flag, then pull attention toward the harbor lights. Replace layer names and the mask path with
your own assets. Keep the water flat in the mask wherever lettering or solid objects need to hold.

```json
{
  "duration": 2, "fps": 30, "loop": false, "zoom": "auto",
  "camera": {"anchor": [690, 320], "pivot": 0.8, "drift": [24, -4], "push": 0.055},
  "focus": {"depth": [[0, 0.95], [0.52, 0.95], [0.96, 0.48]], "aperture": 5},
  "layers": [
    {"name": "harbor", "depth": 0.38, "depth_mode": "continuous", "effects": [
      {"type": "flow", "mask": "layers/raw/water.jpg", "angle": 88, "direction": [1, 0.22],
       "wavelength": 35, "freq": 1.4, "amp": [[0.18, 0.2], [0.65, 2.5], [1, 1.1]]},
      {"type": "light", "center": [[[0, 330], [1, 800]], 480], "width": [140, 320],
       "strength": [[0, 0], [0.78, 0.32], [1, 0.2]]}
    ]},
    {"name": "flag", "depth": 0.95, "effects": [
      {"type": "flow", "center": [775, 310], "radius": [90, 100], "wavelength": 155,
       "freq": 1.6, "amp": [[0, 1], [0.35, 10], [1, 2]]}
    ]}
  ],
  "fx": [{"type": "bloom", "threshold": 0.83, "radius": 14, "strength": 0.2}]
}
```

## Timing and output

- A **track** is a number or an ordered list of `[time, value]` pairs such as `[[0, 0], [0.36, 1], [1, 0.2]]`.
  Values ease between keys and hold outside the range. Stagger related tracks to show cause and response.
- By default render a one-way shot to `out/live.mp4`. For a seamless cycle set `loop` to true and use
  integer frequencies, turns and cycles, with matching endpoints for every track. Avoid one-way drift in loops.
- `size` defaults to a short side of 1080 with a long side capped at 1920. Override with an even
  width and height matching the source ratio. Set `fps` and `duration` to match the edit.
- `samples` (default 1) integrates multiple subframes in approximate linear light. Try 3–5 for
  fast particles or fast rotation. `shutter` is the exposed fraction of a frame, 0–1, default 0.5.
  Preview at one sample. Cost grows with the sample count.
- `zoom: "auto"` estimates overscan for camera motion. Increase it manually if local effects reveal edges.
- `focus` blurs each premultiplied layer before compositing. `depth` is a track in layer-depth units.
  Blur sigma is the distance from each layer's scalar depth times `aperture` (default 6), capped by
  `max` (default 10 design pixels). For a focus rack across one surface, separate it into depth bands
  or write a depth-aware lens pass. The built-in approximation treats each layer as one focal plane.

### Camera (applies to every layer by its depth)
| key | mode | meaning |
|---|---|---|
| `mode` | all | `"orbit"` (default when `loop: true`) or `"oneshot"` (default when `loop: false`) |
| `anchor` | oneshot | [x, y] center of the global push in design pixels. Defaults to the frame center |
| `path` | oneshot | replaces drift, dolly and push settings with absolute tracks, e.g. `{"x":[[0,-12],[0.7,14],[1,10]],"push":[[0,0],[1,0.06]]}`. Omitted x, y, dolly or push tracks are zero |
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
| `keyframe` | tracks for `x`, `y`, `deg`, `scale` (1), `brightness` (1), fixed `pivot` | animate an impact with overshoot and settle |
| `light` | `center` [x track,y track], `width` [rx,ry], `angle`, `strength` track, `color`, optional `mask` | soft elliptical relighting within the silhouette. Negative strength casts a shadow |
| `flow` | `angle` propagation, `direction` displacement vector, `wavelength` 60, `amp` track, `freq`, `phase` | turbulent travelling wave on cloth or reflections |
| `ripple` | `center`, `aspect` 0.45, `wavelength` 60, `amp` track, `freq`, `phase` | elliptical radial refraction for a drop or resonant surface |
| `vapor` | `origin`, `rise` 180, `drift` 85, `width` 8, `spread` 40, `cycles` 1, `phase` in cycles, `color`, `opacity` track | curling plume attached to a moving cup or chimney |
| `particles` | see emitters below | snow, fireflies, dust or embers behind the next layer |
| `drift` | `x` 0, `y` 0, `scale` 0, `deg` 0, `bright` 0, `pivot` "center", `ease` "smoothstep", `centered` true, `start` 0, `end` 1 | one-shot eased translation/scale/rotation/brightness (clouds, mist, light rays, drifting boats, subtle settle) |
| `float` | `x`, `y`, `freq` 1, `phase` | gentle oscillatory drift: clouds, floating objects, boats |
| `bounce` | `amp` 1.5, `freq` 6, `sharp` 3, `phase` | small hops from vibration (luggage, cups) |
| `rock` | `deg` 0.5, `freq` 6, `pivot` "bottom", `phase` | wobble around base; hanging signs (pivot top: `[x, y]`) |
| `pulse` | `amp` 0.01, `freq` 1, `pivot` "center" | breathing glow, heartbeat, lamp |
| `spin` | `turns` 1, `pivot` "center" | wheels, fans, clock hands (integer turns when `loop: true`, fractional allowed when `loop: false`) |
| `breathe` | `amp` 0.01, `pivot_y`, `falloff` 250, `freq` 1 | chest/shoulders rise: stretches everything above `pivot_y` |
| `sway` | `center` [x,y], `radius` [rx,ry], `amp` 2, `freq` 1, `phase`, `lag` 0.6, `axis` "x" | hair, scarf, leaves, grass, flags, curtains — wave travels downward |
| `flicker` | `amp` 0.04, `freq` 4, `freq2` 2·freq+2 | brightness: passing shadows through a train window, candle, neon |

For `flow` and `ripple`, restrict displacement with a grayscale `mask` path relative to the project
(white moves, black stays fixed), a soft ellipse via `center` and `radius` pairs, or both.
Use `width` for the shape of a moving light. Light, vapor and particles run in list order on the
layer before warps and camera movement. Each split piece inherits effects unless overridden.
Attach an emitter to a single piece to avoid duplicates. Add shadows only for grounded objects.

### Emitters

```json
{"type":"particles","seed":31,"box":[-100,-250,1200,900],"count":140,
 "size":[0.7,2.4],"color":[0.9,0.95,1],"opacity":0.75,"travel":[80,165],
 "gravity":[0,70],"spread":20,"curl":10,"grow":0.3,"cycles":1}
```

The spawn box is [left, top, right, bottom]. Set all corners to the source point for sparks.
Each particle travels for one lifetime, fades at both ends, and respawns deterministically.
`cycles` counts lifetimes per shot. `size` is the starting Gaussian radius range, `grow` is fractional
growth over a lifetime, `opacity` is a track. `travel` gives displacement before acceleration.
`gravity` adds half its value over a full lifetime. `spread` varies horizontal travel, `curl` adds sway.
Use small slow particles on the background and sparse soft ones in front, with different seeds.

### Global fx (`fx: [...]`, in order)
| type | params | use |
|---|---|---|
| `particles` | emitter settings above | foreground particles before final camera push |
| `bloom` | `threshold` 0.8, `radius` 16, `strength` track 0.25 | diffuse highlight energy at two scales. Apply before grain |
| `glow` | `mask` (plate name with holes), `strength` 0.05, `blur` 60, `freq` 4 | light spilling from windows/openings, pulsing |
| `sheen` | `mask`, `strength` 0.16, `angle` 0.55, `width` 38, `speed` 1.6, `travel_pad` 200 | glass reflection sweeping across the holes once per loop |
| `vignette` | `amount` 0.18 | focus |
| `grain` | `amount` 0.012, `seed` | static paper/film grain (static so it does not boil) |

## Practical checks

- Preview the opening, action peak, overshoot and ending. Check loop boundaries in motion.
  The reported seam ratio compares last-to-first change with adjacent steps. A value near 1
  is useful evidence when motion is continuous. A static hold can give 0.
- Pin the subject's depth to its contact surface. Reduce depth strength near faces and hard edges.
  If the subject bends, use rigid geometry. Inspect the alpha contour at maximum displacement.
- Check for drifting masks, false shadows, clipped highlights and edge reveals. Increase the
  extend margin in plan.json and realign if a window reveals a missing area.
- For a custom renderer or code-video integration see [custom passes](custom-passes.md).
