#!/usr/bin/env python3
"""Step 3 — register generated layers onto the source and write layers.json (+ scene.json draft).

Per layer (plan order = back to front):
  plate / cutout : scale to the design grid, then ECC refinement on pixels that agree with the
                   source (bounded: <=3% shift, <=3% scale, <=1.5 deg), tone-matched to the source.
  extend         : placed by SIFT feature matching against the source (inside the plates'
                   transparent holes when present); falls back to covering the holes. Grown if
                   needed so it covers every hole with a margin for parallax.

Outputs:
  layers/<name>.png       cleaned RGBA at native resolution
  layers.json             {"layers": [{name, kind, file, size, matrix (layer px -> design px), ...}]}
  layers/composite.jpg    source | static recomposite (visual check)
  layers/sheet.jpg        every layer over a checkerboard
  scene.json              animation draft (only if missing; --reset-scene to overwrite)

usage: align.py PROJECT_DIR [--no-refine] [--reset-scene]
"""
import argparse
import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

EMPTY = 16 / 255


def load_rgba(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGBA")).astype(np.float32) / 255


def gray(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(np.ascontiguousarray(rgb[..., :3]), cv2.COLOR_RGB2GRAY)


def h3(m23):
    return np.vstack([np.asarray(m23, np.float64), [0, 0, 1]])


def warp_to_design(rgba, M, W, H):
    pm = rgba.copy()
    pm[..., :3] *= pm[..., 3:4]
    return cv2.warpAffine(pm, np.float32(M), (W, H), flags=cv2.INTER_AREA, borderValue=(0, 0, 0, 0))


# ------------------------------------------------------------------ plate / cutout
def ecc_refine(layer, src_l, alpha):
    """Return (2x3 correction in layer px: layer -> source, info). Identity if rejected."""
    lg, sg = gray(layer), gray(src_l)
    agree = (np.abs(lg - sg) < 0.12) & (alpha > 0.9)
    agree = cv2.erode(agree.astype(np.uint8), np.ones((5, 5), np.uint8))
    info = {"agree_frac": round(float(agree.mean()), 3)}
    if agree.sum() < 0.01 * agree.size:
        info["result"] = "skipped (too few agreeing pixels)"
        return np.eye(2, 3), info
    warp = np.eye(2, 3, dtype=np.float32)
    try:
        cc, warp = cv2.findTransformECC(sg, lg, warp, cv2.MOTION_AFFINE,
                                        (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 100, 1e-5),
                                        agree, 5)
    except cv2.error as e:
        info["result"] = f"skipped (ECC failed: {str(e).splitlines()[-1][:80]})"
        return np.eye(2, 3), info
    # warp maps source px -> layer px; we want layer -> source
    inv = np.linalg.inv(h3(warp))[:2]
    h, w = lg.shape
    sx, sy = math.hypot(inv[0, 0], inv[1, 0]), math.hypot(inv[0, 1], inv[1, 1])
    rot = math.degrees(math.atan2(inv[1, 0], inv[0, 0]))
    tx, ty = inv[0, 2], inv[1, 2]
    info.update(cc=round(float(cc), 4), shift_px=[round(tx, 2), round(ty, 2)], scale=[round(sx, 4), round(sy, 4)],
                rot_deg=round(rot, 3))
    ok = (abs(tx) < 0.03 * w and abs(ty) < 0.03 * h and abs(sx - 1) < 0.03 and abs(sy - 1) < 0.03 and abs(rot) < 1.5)
    if not ok:
        info["result"] = "rejected (correction out of bounds)"
        return np.eye(2, 3), info
    # keep only if it actually reduces the difference on agreeing pixels
    before = np.abs(lg - sg)[agree > 0].mean()
    moved = cv2.warpAffine(sg, np.float32(warp), (w, h), flags=cv2.INTER_LINEAR)  # dst(y) = src(warp^-1 y)
    after = np.abs(lg - moved)[agree > 0].mean()
    info.update(mad_before=round(float(before), 4), mad_after=round(float(after), 4))
    if after >= before:
        info["result"] = "kept identity (no improvement)"
        return np.eye(2, 3), info
    info["result"] = "applied"
    return inv, info


def tone_gain(layer, src_l, alpha, strength):
    lg, sg = gray(layer), gray(src_l)
    m = (alpha > 0.9) & (np.abs(lg - sg) < 0.15)
    if m.sum() < 500 or strength <= 0:
        return [1.0, 1.0, 1.0]
    g = []
    for c in range(3):
        a, b = np.median(layer[..., c][m]), np.median(src_l[..., c][m])
        g.append(float(np.clip(1 + strength * (b / max(a, 1e-3) - 1), 0.85, 1.15)))
    return g


# ------------------------------------------------------------------ extend
def feature_place(layer, source, hole_mask):
    sift = cv2.SIFT_create(nfeatures=6000)
    to8 = lambda x: (np.clip(x, 0, 1) * 255).astype(np.uint8)
    kl, dl = sift.detectAndCompute(to8(gray(layer)), None)
    m = None if hole_mask is None else cv2.dilate(hole_mask.astype(np.uint8) * 255, np.ones((15, 15), np.uint8))
    ks, ds = sift.detectAndCompute(to8(gray(source)), m)
    info = {"kp_layer": len(kl), "kp_source": len(ks)}
    if dl is None or ds is None or len(kl) < 10 or len(ks) < 10:
        return None, {**info, "result": "too few keypoints"}
    matches = cv2.BFMatcher().knnMatch(dl, ds, k=2)
    good = [a for a, *b in matches if b and a.distance < 0.75 * b[0].distance]
    info["good_matches"] = len(good)
    if len(good) < 12:
        return None, {**info, "result": "too few matches"}
    pl = np.float32([kl[g.queryIdx].pt for g in good])
    ps = np.float32([ks[g.trainIdx].pt for g in good])
    M, inl = cv2.estimateAffinePartial2D(pl, ps, method=cv2.RANSAC, ransacReprojThreshold=4.0, maxIters=5000)
    n = int(inl.sum()) if inl is not None else 0
    info["inliers"] = n
    if M is None or n < 12:
        return None, {**info, "result": "RANSAC failed"}
    info["scale"] = round(math.hypot(M[0, 0], M[1, 0]), 4)
    info["result"] = "features"
    return M, info


def ensure_cover(M, size, bbox, margin):
    """Grow M about the bbox centre until the warped layer covers bbox +/- margin."""
    w, h = size
    x0, y0, x1, y1 = bbox[0] - margin, bbox[1] - margin, bbox[2] + margin, bbox[3] + margin
    need = 1.0
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    for _ in range(40):
        T = h3([[need, 0, cx - need * cx], [0, need, cy - need * cy]]) @ h3(M)
        Ti = np.linalg.inv(T)
        pts = np.array([[x0, y0, 1], [x1, y0, 1], [x0, y1, 1], [x1, y1, 1]], np.float64).T
        lp = Ti @ pts
        if lp[0].min() >= 0 and lp[1].min() >= 0 and lp[0].max() <= w - 1 and lp[1].max() <= h - 1:
            return T[:2], round(need, 4)
        need *= 1.02
    return T[:2], round(need, 4)


# ------------------------------------------------------------------ scene draft
def scene_draft(entries, hole_layer):
    cut = [e for e in entries if e["kind"] == "cutout"]
    ext = [e for e in entries if e["kind"] == "extend"]
    layers = []
    ci = 0
    for e in entries:
        L = {"name": e["name"]}
        if e["kind"] == "extend":
            k = ext.index(e)
            L["depth"] = round(-1.2 - 0.4 * (len(ext) - 1 - k), 2)
            L["effects"] = [{"type": "flicker", "amp": 0.04, "freq": 4}]
        elif e["kind"] == "plate":
            L["depth"] = 0.1
        else:
            L["depth"] = round(0.3 + 0.7 * (ci / max(1, len(cut) - 1)), 2) if len(cut) > 1 else 0.8
            L["shadow"] = {"blur": 10, "opacity": 0.18, "offset": [-3, 3]}
            ci += 1
        layers.append(L)
    fx = []
    if hole_layer:
        fx += [{"type": "glow", "mask": hole_layer, "strength": 0.05, "blur": 60, "freq": 4},
               {"type": "sheen", "mask": hole_layer, "strength": 0.16}]
    fx += [{"type": "vignette", "amount": 0.18}, {"type": "grain", "amount": 0.012}]
    return {"fps": 30, "duration": 2.0, "zoom": "auto",
            "camera": {"x": 8, "y": 3.5, "dolly": 0.012, "rumble": 0.0},
            "layers": layers, "fx": fx}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--no-refine", action="store_true")
    ap.add_argument("--reset-scene", action="store_true")
    a = ap.parse_args()

    proj = Path(a.project).resolve()
    meta = json.loads((proj / "project.json").read_text())
    plan = json.loads((proj / "plan.json").read_text())
    W, H = meta["design"]
    source = load_rgba(proj / meta["source"])
    raw_dir, out_dir = proj / "layers" / "raw", proj / "layers"

    def kind_of(L):
        return L.get("kind") or ("cutout" if L.get("transparent") else "plate")

    order = [L["name"] for L in plan["layers"]]
    entries = {}
    hole = np.zeros((H, W), bool)
    hole_layer = None

    # pass 1: plates and cutouts (full-frame registered)
    for L in plan["layers"]:
        k = kind_of(L)
        if k == "extend":
            continue
        f = next(raw_dir.glob(f"{L['name']}.*"), None)
        if not f:
            raise SystemExit(f"missing layers/raw/{L['name']}.* — run gen_layers.py first")
        lay = load_rgba(f)
        lay[..., 3][lay[..., 3] < EMPTY] = 0
        h, w = lay.shape[:2]
        src_l = cv2.resize(source, (w, h), interpolation=cv2.INTER_AREA)
        corr, info = (np.eye(2, 3), {"result": "disabled"}) if (a.no_refine or L.get("align") == "fill") \
            else ecc_refine(lay, src_l, lay[..., 3])
        M = (h3([[W / w, 0, 0], [0, H / h, 0]]) @ h3(corr))[:2]
        g = tone_gain(lay, src_l, lay[..., 3], L.get("tone", 0.5))
        lay[..., :3] = np.clip(lay[..., :3] * np.float32(g), 0, 1)
        Image.fromarray((lay * 255 + 0.5).astype(np.uint8), "RGBA").save(out_dir / f"{L['name']}.png")
        entries[L["name"]] = {"name": L["name"], "kind": k, "file": f"layers/{L['name']}.png", "size": [w, h],
                              "matrix": np.round(M, 6).tolist(), "align": info, "tone": [round(x, 4) for x in g]}
        if k == "plate":
            a_d = warp_to_design(lay, M, W, H)[..., 3]
            hm = a_d < 0.5
            if hm.mean() > 0.002:
                hole |= hm
                hole_layer = hole_layer or L["name"]

    # pass 2: extend layers (feature placement)
    ys, xs = np.nonzero(hole)
    bbox = (xs.min(), ys.min(), xs.max(), ys.max()) if len(xs) else (0, 0, W - 1, H - 1)
    for L in plan["layers"]:
        if kind_of(L) != "extend":
            continue
        f = next(raw_dir.glob(f"{L['name']}.*"), None)
        if not f:
            raise SystemExit(f"missing layers/raw/{L['name']}.*")
        lay = load_rgba(f)
        h, w = lay.shape[:2]
        M, info = (None, {"result": "manual"}) if L.get("align") == "fill" else \
            feature_place(lay, source, hole if len(xs) else None)
        if M is None:
            bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
            s = max(bw / w, bh / h) * 1.1
            cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
            M = np.array([[s, 0, cx - s * w / 2], [0, s, cy - s * h / 2]])
            info["fallback"] = "cover holes"
        margin = L.get("margin", 0.04) * W
        M, grow = ensure_cover(M, (w, h), bbox, margin)
        info["grown"] = grow
        Image.fromarray((lay * 255 + 0.5).astype(np.uint8), "RGBA").save(out_dir / f"{L['name']}.png")
        entries[L["name"]] = {"name": L["name"], "kind": "extend", "file": f"layers/{L['name']}.png",
                              "size": [w, h], "matrix": np.round(M, 6).tolist(), "align": info}

    ordered = [entries[n] for n in order]
    (proj / "layers.json").write_text(json.dumps({"design": [W, H], "holes_from": hole_layer, "layers": ordered},
                                                 indent=2, ensure_ascii=False))

    # static recomposite + per-layer sheet
    comp = np.zeros((H, W, 4), np.float32)
    tiles = []
    for e in ordered:
        lay = load_rgba(proj / e["file"])
        d = warp_to_design(lay, e["matrix"], W, H)
        comp = d + comp * (1 - d[..., 3:4])
        yy_, xx_ = np.indices((H, W))
        chk = (((yy_ // 16) + (xx_ // 16)) % 2)[..., None] * 0.15 + 0.8
        tiles.append(np.clip(d[..., :3] + chk * (1 - d[..., 3:4]), 0, 1))
    side = np.concatenate([source[..., :3], comp[..., :3]], 1)
    Image.fromarray((side * 255).astype(np.uint8)).save(out_dir / "composite.jpg", quality=90)
    th = 360
    tw = int(W * th / H)
    sheet = np.concatenate([cv2.resize(t, (tw, th), interpolation=cv2.INTER_AREA) for t in tiles], 1)
    Image.fromarray((sheet * 255).astype(np.uint8)).save(out_dir / "sheet.jpg", quality=88)
    mad = float(np.abs(comp[..., :3] - source[..., :3]).mean())

    scene_path = proj / "scene.json"
    if a.reset_scene or not scene_path.exists():
        scene_path.write_text(json.dumps(scene_draft(ordered, hole_layer), indent=2, ensure_ascii=False))
        print(f"wrote scene draft: {scene_path}")
    for e in ordered:
        print(f"{e['name']:12s} {e['kind']:7s} align={e['align'].get('result')}"
              + (f" grown={e['align'].get('grown')}" if e['kind'] == 'extend' else "")
              + (f" tone={e.get('tone')}" if e.get('tone') else ""))
    print(f"recomposite MAD vs source: {mad:.4f}  (check layers/composite.jpg and layers/sheet.jpg)")


if __name__ == "__main__":
    main()
