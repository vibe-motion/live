# Planning the layer split (`plan.json`)

## Principles
- **3–6 layers**, ordered **back → front**. Each extra layer costs one generation (~40 s, parallel) and adds
  depth / independent motion; more than 6 rarely reads better in a 2–3 s Live Photo.
- Plan layers for the motion the image actually wants — whether that is a **seamless 2.5D parallax loop**
  (when parallax is the main animation) or a **one-shot atmospheric / narrative Live Photo** (slow push-in,
  drifting light/clouds/mist, swaying hair/foliage, or a custom per-scene renderer).
- Split by **depth**, not by object type: things at the same distance that move together can share a layer
  (split them later in `scene.json` with `split` boxes, e.g. several suitcases on one rack).
- Exactly **one `plate`** usually: the backmost full-frame surface with every cutout removed. It must not
  contain anything that moves separately, otherwise you get ghost duplicates when layers shift.
- Openings (windows, doors, sky through a frame, screens): make them **`holes`** in the plate and add an
  **`extend`** layer behind them so the view can slide independently.
- Every element that should move (character, hair, props, foreground foliage) → its own **`cutout`**.
- Something in front of the main subject (foreground plant, table edge, railing) → cutout at a higher depth;
  this sells 2.5D the most.

## Schema
```json
{
  "style": "<medium in words, reused for every layer>",
  "depth": ["<optional explicit near-to-far list, or true (default) / false>"],
  "layers": [
    {"name": "view",  "kind": "extend", "subject": "...", "look": "a realistic photograph", "absent": "...", "ratio": "4:3"},
    {"name": "room",  "kind": "plate",  "remove": "...", "keep": "...", "holes": "glass area inside the window frame"},
    {"name": "props", "kind": "cutout", "subject": "...", "exclude": "All other elements, including the shelf itself,"},
    {"name": "hero",  "kind": "cutout", "subject": "...", "exclude": "..."},
    {"name": "raw1",  "prompt": "<full prompt>", "transparent": true, "kind": "cutout"}
  ]
}
```
- **Depth map (`depth` at top level of `plan.json`)**: enabled by default (`true`), generated in parallel with the layers at no extra wall-clock cost. Combine layers + depth for true 3D perspective on receding buildings, streets, floors, courtyards, and landscapes without single-image disocclusion tearing.
  - Omit or `true`: auto-builds a near-to-far prompt from `layers` (front → back).
  - `list[str]` (recommended for scenes with bright snow, clouds, water, or deep architecture): explicit near-to-far ordering from closest (`1`) to sky/horizon (`N`), so bright white snow/clouds never invert in front of darker foreground objects.
  - `{"order": [...], "ignore": "bright white snow and marble"}` or raw `string`: full control.
  - `false`: disable depth map generation (rigid flat layers only).
| field | used by | meaning |
|---|---|---|
| `name` | all | file stem (letters, digits, `_`, `-`); also the key in scene.json |
| `kind` | all | `extend` / `plate` / `cutout` (controls prompt template + alignment) |
| `style` | all | override the global style for this layer |
| `ratio` | all | default = project ratio. Keep plate/cutout at the project ratio (1:1 mapping); `extend` may be wider (`4:3`, `16:9`) for more pan room |
| `subject` | cutout, extend | what to extract / what the view contains — be concrete (count, position, colors) |
| `remove`, `keep` | plate | what disappears; what must stay exactly in place |
| `holes` | plate | region that becomes transparent ("glass area inside the window frame", "the sky above the rooftops") |
| `look`, `absent` | extend | rendering look (may differ from style); what must not appear |
| `exclude` | cutout | sentence subject for "… are absent." (default "All other elements from the reference") |
| `prompt`, `transparent` | any | raw prompt override; set `transparent` true for cutouts |
| `refs` | any | extra reference images (paths relative to project), after the source |
| `tone` | plate, cutout | 0–1 strength of auto tone match to the source (default 0.5) |
| `align` | any | `"fill"` = skip refinement / feature placement |
| `margin` | extend | extra cover around holes as a fraction of width (default 0.04) |

## Typical splits
| Image | Layers (back → front) |
|---|---|
| Interior with window | extend(view) · plate(room, holes=window) · cutout(props on shelf) · cutout(furniture) · cutout(person) |
| Portrait / character | plate(background without person) · cutout(person) · cutout(hair or scarf, if it should sway separately) · cutout(foreground element) |
| Landscape | extend(sky, if a hole) or plate(sky+far hills) · cutout(mid hills/trees) · cutout(buildings) · cutout(foreground grass/branches) |
| Street scene | plate(buildings, holes=sky optional) · cutout(cars/bikes) · cutout(people) · cutout(foreground lamp post) |
| Product shot | plate(backdrop) · cutout(product) · cutout(props) · cutout(foreground flowers/drops) |

## After generation — QA (`layers/composite.jpg`, `layers/sheet.jpg`, `layers/depth_preview.jpg`)
- Recomposite should look like the source (MAD printed by align.py is typically 0.03–0.06 for sketches).
- Plate: no leftover fragments of removed objects; hidden areas redrawn in style; holes really transparent.
- Cutouts: complete silhouettes, opaque interiors, nothing extra (other objects, background patches).
- Extend: content matches what was visible; `align` result `features` (else check placement in composite).
- Depth (`layers/depth_preview.jpg`): edges align cleanly on the overlay, sky/infinity is pure black, and near→far brightness is monotonic (no bright snow/clouds reading brighter than nearer dark objects). If inverted, supply an explicit `"depth"` near→far list and re-run `gen_layers.py --only depth` → `align.py`.
- Fix by editing the entry (more specific subject/exclude, or a raw `prompt`) → `gen_layers.py --only NAME` → `align.py`.
