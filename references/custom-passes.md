# Write a pass for the shot

Choose a custom pass when the action depends on the shape of a particular object. A rolling reflection should trace the curvature of the bottle. A neon sign should illuminate the nearby wall with the same timing as its tubes.

## Example: a light travels along a curved seam

With Nano Banana 3, request a grayscale matte isolating the reflective trim, black everywhere else. Save it at `layers/raw/trim.png` in the project or adjust the filename below. Fit the curve to the trim. The mask preserves the original edges and lettering.

Save this as `shot/animate.py`. The layer called `shell` is the object carrying the trim.

```python
import numpy as np
from render import Renderer, main
from motion import track


class DetailShot(Renderer):
    def material_pass(self, p, t):
        base = super().material_pass(p, t)
        if p.name != "shell":
            return base
        # These grids use design pixels, independent of output resolution.
        x, y = self.materials.x, self.materials.y
        trim = self.materials.mask({"mask": "layers/raw/trim.png"})
        sweep = track([[0.06, -180], [0.86, self.W0 + 180]], t)
        distance = x + 0.00065 * (y - self.H0 * 0.45) ** 2 - sweep
        flash = 0.65 * np.exp(-(distance / 12) ** 2) + 0.23 * np.exp(-(distance / 68) ** 2)
        out = base.copy()
        room = out[..., 3:4] - out[..., :3]
        out[..., :3] += room * (trim * flash)[..., None] * np.float32([0.74, 0.9, 1])
        return out


if __name__ == "__main__":
    main(DetailShot)
```

```sh
PYTHONPATH="$SK/scripts" "$PY" shot/animate.py shot --frames 0,15,30,45,59
PYTHONPATH="$SK/scripts" "$PY" shot/animate.py shot
```

## Integration points

- `material_pass(piece, t)` receives an aligned piece before local warps, camera, focus and composition. Return a canvas-sized float32 RGBA array in [0,1], with RGB multiplied by alpha. Copy shared buffers before writing. On split layers the hook runs once per piece.
- Override `sample(t)` for a lens pass after the final camera transform. Call `super().sample(t)` for the base RGB frame. Return clipped float32 RGB. Evaluate from time and a fixed seed so random access and shutter sampling remain stable.
- For a frame callback, instantiate `Renderer(project_path, scene_dict)` once and request `frame(i)` for RGB uint8 pixels. The frame index starts at zero. Render to PNGs with `--no-video` for an external editor. Use exactly `renderer.n` frames starting at zero.
- For 3D scenes, transfer `layers.json` transforms, source-space depth and cutouts to your renderer. Build geometry for silhouettes and newly visible surfaces. A depth field approximates relief from one view. It cannot reveal the other side of a subject.
- For cloth, pin the attachment points and solve the free edge with damped springs. For glass, sample a separate background through a normal field and layer moving specular highlights on top. For a cast shadow, project the moving silhouette onto the receiving plane and soften it as the gap grows. Cache simulations for deterministic seeks.
