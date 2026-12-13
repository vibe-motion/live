"""Offline render checks using a temporary checker pattern and transparent foreground."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from align import scene_draft
from motion import track
from render import Renderer


class ShotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name)
        self.design = [120, 90]
        y, x = np.indices((90, 120))
        bg = np.stack([x * 2, y * 2, 220 * ((x // 4 + y // 5) % 2)], -1).astype(
            np.uint8
        )
        fg = np.zeros((90, 120, 4), np.uint8)
        fg[28:78, 45:85] = [180, 48, 35, 255]
        Image.fromarray(bg).save(self.p / "harbor.png")
        Image.fromarray(fg).save(self.p / "flag.png")
        self.raw = self.p / "layers/raw"
        self.raw.mkdir(parents=True)
        Image.fromarray(np.uint8(x < 60) * 255).save(self.raw / "trim.png")
        Image.fromarray(np.uint8(x < 60) * 255).save(self.raw / "water.jpg")
        Image.fromarray(np.uint16(y * 700)).save(self.p / "depth.png")
        entries = [
            {"name": n, "kind": k, "file": n + ".png", "matrix": [[1, 0, 0], [0, 1, 0]]}
            for n, k in [("harbor", "plate"), ("flag", "cutout")]
        ]
        entries[0]["depth_map"] = "depth.png"
        self.scene = scene_draft(entries, None)
        self.scene.update(size=self.design, duration=0.2)
        for name, data in [
            (
                "project",
                {"source": "harbor.png", "design": self.design, "ratio": "4:3"},
            ),
            ("layers", {"layers": entries}),
            ("scene", self.scene),
        ]:
            (self.p / (name + ".json")).write_text(json.dumps(data))

    def run_script(self, script, *args):
        return subprocess.run(
            [sys.executable, script, self.p, *args],
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "PYTHONPATH": str(ROOT / "scripts")},
        )

    def test_default_mp4(self):
        self.assertFalse(self.scene["loop"])
        self.run_script(ROOT / "scripts/render.py")
        self.assertTrue((self.p / "out/live.mp4").is_file())
        self.assertFalse(list(self.p.rglob("*.pvt")))
        self.assertEqual(len(list((self.p / "frames").glob("f*.png"))), 6)
        del self.scene["loop"]
        self.assertFalse(Renderer(self.p, self.scene).loop)

    def test_mask_generation_plan(self):
        plan = {
            "layers": [{"name": "harbor", "kind": "plate", "remove": "flag"}],
            "masks": {"water": "only the pond surface"},
        }
        (self.p / "plan.json").write_text(json.dumps(plan))
        result = self.run_script(
            ROOT / "scripts/gen_layers.py", "--only", "water", "--dry-run"
        )
        self.assertIn("only the pond surface", result.stderr)
        self.assertNotIn("--- depth", result.stderr)

    def test_mask_protects_other_half(self):
        self.scene.update(camera={}, fx=[], layers=[{"name": "harbor"}])
        original = Renderer(self.p, self.scene).frame(0)
        for kind in ["ripple", "flow", "light"]:
            with self.subTest(kind=kind):
                self.scene["layers"][0]["effects"] = [
                    {
                        "type": kind,
                        "center": [38, 45],
                        "mask": "layers/raw/trim.png",
                        "amp": 5,
                    }
                ]
                changed = Renderer(self.p, self.scene).frame(0)
                np.testing.assert_array_equal(original[:, 60:], changed[:, 60:])
                self.assertFalse(np.array_equal(original[:, :60], changed[:, :60]))

    def test_loop_seek_shutter_and_occlusion(self):
        self.scene.update(
            loop=True, camera={"x": 0, "y": 0, "dolly": 0}, samples=3, fx=[]
        )
        self.scene["layers"][0]["effects"] = [
            {"type": "particles", "count": 150, "seed": 87},
            {"type": "vapor", "origin": [32, 83], "rise": 75, "drift": 38},
        ]
        self.scene["layers"][1].pop("shadow", None)
        r = Renderer(self.p, self.scene)
        first = r.frame(0)
        other = r.frame(3)
        self.assertFalse(np.array_equal(first, other))
        np.testing.assert_array_equal(first[44, 62], [180, 48, 35])
        np.testing.assert_array_equal(first, r.frame(r.n))
        np.testing.assert_array_equal(first, r.frame(0))
        np.testing.assert_allclose(r.sample(0), r.sample(1), atol=1e-5)

    def test_camera_and_keys(self):
        self.scene.update(
            camera={"path": {"x": [[0, -10], [0.5, 12], [1, 3]], "push": 0.1}}
        )
        self.scene["layers"][1]["effects"] = [
            {"type": "keyframe", "deg": [[0, 0], [1, 12]], "x": 2}
        ]
        r = Renderer(self.p, self.scene)
        self.assertEqual(r.cam_at(0.5, np.pi), (12, 0, 0, 0, 1.1))
        self.assertGreater(r.zoom, 1)
        self.assertFalse(np.array_equal(r.frame(0), r.frame(5)))
        with self.assertRaises(ValueError):
            track([[0.5, 0], [0.3, 2]], 0)

    def test_documented_examples(self):
        recipes = (ROOT / "references/motion-recipes.md").read_text()
        scene = json.loads(recipes.split("```json")[1].split("```")[0])
        scene.update(size=self.design)
        r = Renderer(self.p, scene)
        self.assertEqual(r.frame(30).shape, (90, 120, 3))
        example = (ROOT / "references/custom-passes.md").read_text()
        code = (
            example.split("```python")[1].split("```")[0].replace('"shell"', '"flag"')
        )
        script = self.p / "animate.py"
        script.write_text(code)
        self.run_script(script, "--frames", "0,2,5")
        self.assertTrue((self.p / "out/contact.jpg").is_file())


if __name__ == "__main__":
    unittest.main()
