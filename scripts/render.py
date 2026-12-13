#!/usr/bin/env python3
"""Render a layered shot as PNG frames and H.264 MP4. See references/motion-recipes.md.

Time is normalized to [0, 1] for shots and [0, 1) for loops. Coordinates are source pixels.
Use --frames 0,15,30,59 to preview a two-second shot at 30 fps without encoding.
"""
import argparse
import json
import math
import subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

if __package__:
    from .motion import Materials, bloom, diffuse, track
else:
    from motion import Materials, bloom, diffuse, track

TAU = 2 * math.pi


# ------------------------------------------------------------------ helpers
def out_size(W, H, size=None):
    if size:
        return int(size[0]) // 2 * 2, int(size[1]) // 2 * 2
    r = W / H
    if r < 1:
        w, h = 1080, round(1080 / r)
        if h > 1920:
            w, h = round(1920 * r), 1920
    else:
        w, h = round(1080 * r), 1080
        if w > 1920:
            w, h = 1920, round(1920 / r)
    return w // 2 * 2, h // 2 * 2


def h3(m):
    m = np.asarray(m, np.float64)
    return m if m.shape == (3, 3) else np.vstack([m, [0, 0, 1]])


def T(dx, dy):
    return np.array([[1, 0, dx], [0, 1, dy], [0, 0, 1]], np.float64)


def about(px, py, scale=1.0, deg=0.0):
    c, s = math.cos(math.radians(deg)) * scale, math.sin(math.radians(deg)) * scale
    R = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]], np.float64)  # +deg = counter-clockwise on screen
    return T(px, py) @ R @ T(-px, -py)


def warp(img, M3, size):
    return cv2.warpAffine(img, np.float32(M3[:2]), size, flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))


def over(dst, src):
    return src + dst * (1 - src[..., 3:4])


def bbox_of(alpha, thr=0.05):
    ys, xs = np.nonzero(alpha > thr)
    if not len(xs):
        return None
    return xs.min(), ys.min(), xs.max(), ys.max()


def ease_curve(u: float, kind: str = "smoothstep") -> float:
    u = max(0.0, min(1.0, float(u)))
    if kind == "linear":
        return u
    if kind in ("smoothstep", "ease_in_out"):
        return u * u * (3.0 - 2.0 * u)
    if kind == "smootherstep":
        return u * u * u * (u * (u * 6.0 - 15.0) + 10.0)
    if kind in ("ease_out", "cubic_out"):
        return 1.0 - (1.0 - u) ** 3
    if kind in ("ease_in", "cubic_in"):
        return u ** 3
    if kind == "sine_in_out":
        return 0.5 - 0.5 * math.cos(math.pi * u)
    raise ValueError(f"unknown ease curve: {kind!r}")


def load_depth_map(path: Path, size: tuple[int, int]) -> np.ndarray:
    """Load an 8-bit or 16-bit grayscale depth map into canvas-sized float32 [0, 1]."""
    raw = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if raw is None:
        raise FileNotFoundError(f"depth map not found: {path}")
    if raw.ndim == 3:
        raw = cv2.cvtColor(raw, cv2.COLOR_BGR2GRAY)
    denom = 65535.0 if raw.dtype == np.uint16 else 255.0
    d = raw.astype(np.float32) / denom
    if (d.shape[1], d.shape[0]) != size:
        d = cv2.resize(d, size, interpolation=cv2.INTER_LINEAR)
    return np.clip(d, 0.0, 1.0)


# ------------------------------------------------------------------ scene objects
class Piece:
    """A renderable unit: a whole layer or one split box of it (canvas-space premultiplied RGBA)."""

    def __init__(self, img, depth, effects, rumble, pivot, center, shadow, phase, k_map=None):
        self.img, self.depth, self.effects, self.rumble = img, depth, effects, rumble
        self.pivot, self.center, self.phase = pivot, center, phase
        self.k_map = k_map  # optional float32 canvas-space continuous depth field k(x, y)
        self.shadow = None
        if shadow:
            a = cv2.GaussianBlur(img[..., 3], (0, 0), max(0.5, shadow.get("blur", 10)))
            sh = np.zeros_like(img)
            sh[..., 3] = a * shadow.get("opacity", 0.18)
            self.shadow = (sh, shadow)


class Renderer:
    def __init__(self, proj: Path, scene: dict):
        self.proj = proj
        meta = json.loads((proj / "project.json").read_text())
        lj = json.loads((proj / "layers.json").read_text())
        self.W0, self.H0 = meta["design"]
        self.scene = scene
        self.size = out_size(self.W0, self.H0, scene.get("size"))
        self.w, self.h = self.size
        self.S = self.w / self.W0                     # design px -> canvas px
        self.fps = int(scene.get("fps", 30))
        self.dur = float(scene.get("duration", 2.0))
        if self.fps <= 0 or self.dur <= 0 or min(self.size) <= 0:
            raise ValueError("Positive fps, duration and canvas dimensions required")
        self.n = max(1, round(self.fps * self.dur))
        self.loop = bool(scene.get("loop", False))
        raw_cam = scene.get("camera", {})
        cam_mode = raw_cam.get("mode", "orbit" if self.loop else "oneshot")
        if cam_mode == "loop":
            cam_mode = "orbit"
        if cam_mode not in ("orbit", "oneshot"):
            raise ValueError(f"unknown camera.mode: {cam_mode!r}")
        self.cam_mode = cam_mode
        if cam_mode == "orbit":
            cam = {"x": 8, "y": 3.5, "fx": 1, "fy": 2, "phase_y": 0.4, "dolly": 0.012, "dolly_phase": 0.9,
                   "pivot": 0.0, "rumble": 0.0, "rumble_freq": [6, 14]}
        else:
            cam = {"x": 0.0, "y": 0.0, "dolly": 0.0, "dolly_from": 0.0, "ease": "smoothstep",
                   "push": 0.0, "push_from": 0.0, "pivot": 0.0, "rumble": 0.0, "rumble_freq": [6, 14]}
        cam.update(raw_cam)
        self.cam = cam
        self.path = cam.get("path")
        if self.path and cam_mode != "oneshot":
            raise ValueError("camera.path requires a one-shot camera")
        self.depth_scale = float(scene.get("depth_scale", 1.4))
        self.yy, self.xx = np.mgrid[0:self.h, 0:self.w].astype(np.float32)

        self.materials = Materials(proj, self.xx, self.yy, self.S)
        self.focus = scene.get("focus")
        info = {e["name"]: e for e in lj["layers"]}
        self.static = {}                              # name -> canvas image (for fx masks)
        self.layer_depth = {}
        self.pieces = []
        for L in scene["layers"]:
            if L.get("hidden"):
                continue
            e = info[L["name"]]
            rgba = np.asarray(Image.open(proj / e["file"]).convert("RGBA")).astype(np.float32) / 255
            rgba[..., :3] *= rgba[..., 3:4]
            M = h3([[self.S, 0, 0], [0, self.S, 0]]) @ h3(e["matrix"])
            sm = cv2.INTER_AREA if M[0, 0] < 1 else cv2.INTER_CUBIC
            canvas = cv2.warpAffine(rgba, np.float32(M[:2]), self.size, flags=sm,
                                    borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
            canvas = np.clip(canvas, 0, 1)
            canvas[..., :3] = np.minimum(canvas[..., :3], canvas[..., 3:4])
            self.static[L["name"]] = canvas
            depth = float(L.get("depth", 0.5))
            self.layer_depth[L["name"]] = depth
            rumble = float(L.get("rumble", 1.0 if depth >= 0 else 0.3))
            effects = L.get("effects", [])
            first_piece = len(self.pieces)

            # Optional per-pixel continuous depth map: k(x,y) = depth + strength * (k_raw(x,y) - k_med)
            k_map = None
            depth_mode = L.get("depth_mode", "rigid")
            depth_strength = float(L.get("depth_strength", 1.0 if depth_mode == "continuous" else 0.0))
            dfile = L.get("depth_map") or e.get("depth_map")
            if depth_mode == "continuous" and depth_strength > 0 and dfile and (proj / dfile).exists():
                d_norm = load_depth_map(proj / dfile, self.size)
                k_raw = d_norm * self.depth_scale
                p50 = e.get("depth_stats", {}).get("p50")
                if p50 is not None:
                    k_med = float(p50) * self.depth_scale
                else:
                    vis = canvas[..., 3] > 0.5
                    k_med = float(np.median(k_raw[vis])) if vis.any() else float(np.median(k_raw))
                k_map = (depth + depth_strength * (k_raw - k_med)).astype(np.float32)

            splits = L.get("split")
            if splits:
                step = float(L.get("phase_step", 1.7))
                for i, sp in enumerate(splits):
                    box = sp["box"] if isinstance(sp, dict) else sp
                    x0, y0, x1, y1 = [v * self.S for v in box]
                    piece = np.zeros_like(canvas)
                    yi0, yi1 = max(0, int(y0)), min(self.h, int(math.ceil(y1)))
                    xi0, xi1 = max(0, int(x0)), min(self.w, int(math.ceil(x1)))
                    piece[yi0:yi1, xi0:xi1] = canvas[yi0:yi1, xi0:xi1]
                    pv = sp.get("pivot") if isinstance(sp, dict) else None
                    pivot = (pv[0] * self.S, pv[1] * self.S) if pv else ((x0 + x1) / 2, y1)
                    eff = (sp.get("effects") if isinstance(sp, dict) and "effects" in sp else effects)
                    sp_depth = float(sp.get("depth", depth)) if isinstance(sp, dict) else depth
                    self.pieces.append(Piece(piece, sp_depth, eff, rumble, pivot, ((x0 + x1) / 2, (y0 + y1) / 2),
                                             L.get("shadow"), i * step, k_map=k_map))
            else:
                bb = bbox_of(canvas[..., 3]) or (0, 0, self.w - 1, self.h - 1)
                self.pieces.append(Piece(canvas, depth, effects, rumble, ((bb[0] + bb[2]) / 2, bb[3]),
                                         ((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2), L.get("shadow"), 0.0,
                                         k_map=k_map))
            for piece in self.pieces[first_piece:]:
                piece.name = L["name"]
        self.zoom = self._auto_zoom() if scene.get("zoom", "auto") == "auto" else float(scene["zoom"])
        self._fx_setup()

    # ---------------------------------------------------------- camera / effects
    def _oneshot_cam_spec(self):
        c = self.cam
        if "from" in c or "to" in c:
            p0 = c.get("from", [0.0, 0.0])
            p1 = c.get("to", [0.0, 0.0])
            x0, y0 = float(p0[0]), float(p0[1])
            x1, y1 = float(p1[0]), float(p1[1])
        else:
            dr = c["drift"] if "drift" in c else [c.get("x", 0.0), c.get("y", 0.0)]
            dx, dy = float(dr[0]), float(dr[1])
            if c.get("centered", True):
                x0, y0, x1, y1 = -0.5 * dx, -0.5 * dy, 0.5 * dx, 0.5 * dy
            else:
                x0, y0, x1, y1 = 0.0, 0.0, dx, dy
        d0 = float(c.get("dolly_from", 0.0))
        d1 = float(c.get("dolly_to", c.get("dolly", 0.0)))
        z0 = float(c.get("push_from", 0.0))
        z1 = float(c.get("push_to", c.get("push", 0.0)))
        return (x0, y0), (x1, y1), (d0, d1), (z0, z1)

    def _auto_zoom(self):
        c = self.cam
        piv = float(c.get("pivot", 0.0))
        if self.path:
            times = {0.0, 1.0}
            for value in self.path.values():
                if isinstance(value, list):
                    times.update(k[0] for k in value)
            moves = [self.cam_at(t, TAU * t) for t in times]
            max_cx, max_cy, max_dg = (max(abs(m[i]) for m in moves) for i in range(3))
            push_margin = max(0, 1 - min(m[4] for m in moves))
        elif self.cam_mode == "orbit":
            max_cx, max_cy = abs(float(c["x"])), abs(float(c["y"]))
            max_dg = abs(float(c["dolly"]))
            push_margin = 0.0
        else:
            (x0, y0), (x1, y1), (d0, d1), (z0, z1) = self._oneshot_cam_spec()
            max_cx = max(abs(x0), abs(x1))
            max_cy = max(abs(y0), abs(y1))
            max_dg = max(abs(d0), abs(d1))
            push_margin = max(0.0, -min(z0, z1))
        worst_x, worst_y, max_d = 0.0, 0.0, 0.0
        for p in self.pieces:
            a = p.img[..., 3]
            if p.k_map is not None:
                vis = a > 0.05
                if not vis.any():
                    continue
                d_lo, d_hi = float(p.k_map[vis].min()) - piv, float(p.k_map[vis].max()) - piv
                d_abs = max(abs(d_lo), abs(d_hi))
            else:
                d_abs = abs(p.depth - piv)
            max_d = max(max_d, d_abs)
            # Any layer touching the left/right/top/bottom border can expose edges when shifted inward
            if max(a[:, 0].mean(), a[:, -1].mean()) > 0.08:
                worst_x = max(worst_x, d_abs * max_cx)
            if max(a[0].mean(), a[-1].mean()) > 0.08:
                worst_y = max(worst_y, d_abs * max_cy + abs(c.get("rumble", 0)) * abs(p.rumble) * 1.3)
        shift = max(2 * worst_x * self.S / self.w, 2 * worst_y * self.S / self.h)
        dz = max_dg * max_d + push_margin
        if shift == 0.0 and dz == 0.0:
            return 1.0
        return round(1.0 / max(0.5, 1.0 - shift - dz) + 0.008, 4)

    def cam_at(self, t, th):
        c = self.cam
        f1, f2 = c["rumble_freq"]
        rum = c["rumble"] * (math.sin(f1 * th) + 0.4 * math.sin(f2 * th + 1.3))
        if self.path:
            x, y, dolly, push = (track(self.path.get(k, 0), t) for k in ("x", "y", "dolly", "push"))
            return x, y, dolly, rum, max(0.25, 1 + push)
        if self.cam_mode == "orbit":
            return (c["x"] * math.sin(c["fx"] * th),
                    c["y"] * math.sin(c["fy"] * th + c["phase_y"]),
                    c["dolly"] * math.sin(th + c["dolly_phase"]),
                    rum,
                    1.0)
        (x0, y0), (x1, y1), (d0, d1), (z0, z1) = self._oneshot_cam_spec()
        u = ease_curve(t, c.get("ease", "smoothstep"))
        cx = x0 + (x1 - x0) * u
        cy = y0 + (y1 - y0) * u
        dg = d0 + (d1 - d0) * u
        push_scale = max(0.25, 1.0 + z0 + (z1 - z0) * u)
        return cx, cy, dg, rum, push_scale

    def _freq(self, val):
        return int(val) if self.loop else float(val)

    def piece_effects(self, p, t, th):
        S = self.S
        M = np.eye(3)
        bright = 1.0
        warps = []
        for e in p.effects:
            typ = e.get("type")
            f = self._freq(e.get("freq", 1))
            ph = float(e.get("phase", 0)) + p.phase
            if typ == "keyframe":
                pv = self._pivot(e, p, "center")
                M = (T(track(e.get("x", 0), t) * S, track(e.get("y", 0), t) * S)
                     @ about(*pv, track(e.get("scale", 1), t), track(e.get("deg", 0), t)) @ M)
                bright *= track(e.get("brightness", 1), t)
            elif typ == "float":
                M = T(e.get("x", 0) * S * math.sin(f * th + ph), e.get("y", 0) * S * math.sin(f * th + ph + 0.5 * math.pi)) @ M
            elif typ == "drift":
                t0, t1 = float(e.get("start", 0.0)), float(e.get("end", 1.0))
                u = (t - t0) / max(t1 - t0, 1e-6)
                w = ease_curve(u, e.get("ease", "smoothstep"))
                if e.get("centered", True):
                    w -= 0.5
                dx = float(e.get("x", 0.0)) * S * w
                dy = float(e.get("y", 0.0)) * S * w
                sc = 1.0 + float(e.get("scale", 0.0)) * w
                deg = float(e.get("deg", 0.0)) * w
                if sc != 1.0 or deg != 0.0:
                    pv = self._pivot(e, p, "center")
                    M = about(*pv, scale=sc, deg=deg) @ M
                if dx != 0.0 or dy != 0.0:
                    M = T(dx, dy) @ M
                if "bright" in e:
                    bright *= max(0.0, 1.0 + float(e["bright"]) * w)
            elif typ == "bounce":
                hop = -e.get("amp", 1.5) * max(0.0, math.sin(f * th + ph)) ** e.get("sharp", 3)
                M = T(0, hop * S) @ M
            elif typ == "rock":
                pv = self._pivot(e, p, "bottom")
                M = about(*pv, deg=e.get("deg", 0.5) * math.sin(f * th + ph + 0.8)) @ M
            elif typ == "pulse":
                pv = self._pivot(e, p, "center")
                M = about(*pv, scale=1 + e.get("amp", 0.01) * math.sin(f * th + ph)) @ M
            elif typ == "spin":
                pv = self._pivot(e, p, "center")
                turns = self._freq(e.get("turns", 1))
                M = about(*pv, deg=-360.0 * turns * (th / TAU)) @ M
            elif typ == "flicker":
                f2 = self._freq(e.get("freq2", 2 * f + 2))
                bright *= 1 + e.get("amp", 0.04) * math.sin(f * th + ph) + e.get("amp", 0.04) * 0.6 * math.sin(f2 * th + ph + 2.0)
            elif typ in ("breathe", "sway", "flow", "ripple"):
                warps.append(e)
            elif typ not in ("light", "particles", "vapor"):
                raise ValueError(f"Unknown effect on {p.name}: {typ!r}")
        return M, bright, warps

    def piece_transform(self, p, t, th, cx, cy, dg, rum, extra_depth=0.0, extra_off=(0, 0)):
        M, bright, warps = self.piece_effects(p, t, th)
        d = (p.depth + extra_depth) - float(self.cam.get("pivot", 0.0))
        S = self.S
        sc = 1 + dg * d
        P = T((cx * d + extra_off[0]) * S, (cy * d + rum * p.rumble + extra_off[1]) * S) @ about(self.w / 2, self.h / 2, sc)
        return P @ M, bright, warps

    def warp_continuous(self, img, k_map, cx, cy, dg, rum, rumble_mul, extra_depth=0.0, extra_off=(0, 0)):
        """Per-pixel 2.5D depth warp via 5-iteration vectorized inverse lookup."""
        S = self.S
        piv = float(self.cam.get("pivot", 0.0)) - extra_depth
        cx0, cy0 = np.float32(self.w / 2.0), np.float32(self.h / 2.0)
        dx = (self.xx - cx0 - np.float32(extra_off[0] * S)).astype(np.float32)
        dy = (self.yy - cy0 - np.float32((rum * rumble_mul + extra_off[1]) * S)).astype(np.float32)
        wx, wy = self.xx.copy(), self.yy.copy()
        for _ in range(5):
            k = cv2.remap(k_map, wx, wy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            de = k - np.float32(piv)
            sc = np.maximum(np.float32(0.25), np.float32(1.0) + np.float32(dg) * de)
            wx = (cx0 + (dx - np.float32(cx * S) * de) / sc).astype(np.float32)
            wy = (cy0 + (dy - np.float32(cy * S) * de) / sc).astype(np.float32)
        return cv2.remap(img, wx, wy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))

    def _pivot(self, e, p, default):
        pv = e.get("pivot", default)
        if pv == "bottom":
            return p.pivot
        if pv == "center":
            return p.center
        return (pv[0] * self.S, pv[1] * self.S)

    def apply_warps(self, img, warps, th, p):
        S = self.S
        mx, my = self.xx.copy(), self.yy.copy()
        for e in warps:
            f = self._freq(e.get("freq", 1))
            ph = float(e.get("phase", 0)) + p.phase
            if e["type"] in ("flow", "ripple"):
                dx, dy = self.materials.displace(e, th / TAU, f * th + ph)
                mx -= dx
                my -= dy
            elif e["type"] == "breathe":
                py = e.get("pivot_y", p.pivot[1] / S) * S
                fall = e.get("falloff", 250) * S
                wgt = np.clip((py - self.yy) / fall, 0, 1)
                a = e.get("amp", 0.01) * math.sin(f * th + ph)
                my = py + (my - py) / (1 + a * wgt)
            else:  # sway: horizontal displacement inside a soft ellipse, phase lags downward
                cxp, cyp = e["center"][0] * S, e["center"][1] * S
                rx, ry = e.get("radius", [80, 80])[0] * S, e.get("radius", [80, 80])[1] * S
                wgt = np.exp(-(((self.xx - cxp) / rx) ** 2 + ((self.yy - cyp) / ry) ** 2))
                lag = e.get("lag", 0.6) * (self.yy - (cyp - ry)) / ry
                axis = e.get("axis", "x")
                disp = e.get("amp", 2.0) * S * wgt * np.sin(f * th + ph - lag)
                if axis == "x":
                    mx = mx - disp
                else:
                    my = my - disp
        return cv2.remap(img, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))

    # ---------------------------------------------------------- global fx
    def _fx_setup(self):
        self.fx = self.scene.get("fx", [])
        r = np.sqrt(((self.xx - self.w / 2) / (self.w * 0.75)) ** 2 + ((self.yy - self.h / 2) / (self.h * 0.75)) ** 2)
        self.r = np.clip(r, 0, 1)
        self.masks = {}
        for e in self.fx:
            if e["type"] not in ("glow", "sheen", "vignette", "grain", "bloom", "particles"):
                raise ValueError(f"Unknown global effect: {e['type']!r}")
            m = e.get("mask")
            if m and m not in self.masks:
                hole = (1 - self.static[m][..., 3]).astype(np.float32)
                hole = cv2.GaussianBlur(hole, (0, 0), 2)
                bb = bbox_of(hole, 0.5) or (0, 0, self.w - 1, self.h - 1)
                self.masks[m] = (np.dstack([hole] * 4), bb)

    def apply_fx(self, canvas, th, t, cx, cy, dg, rum):
        S = self.S
        for e in self.fx:
            typ = e["type"]
            if typ in ("glow", "sheen"):
                m4, bb = self.masks[e["mask"]]
                d = self.layer_depth[e["mask"]] - float(self.cam.get("pivot", 0.0))
                sc = 1 + dg * d
                P = T(cx * d * S, (cy * d + rum) * S) @ about(self.w / 2, self.h / 2, sc)
                mask = warp(m4, P, self.size)[..., 3]
                if typ == "glow":
                    f = self._freq(e.get("freq", 4))
                    k = 0.5 + 0.5 * math.sin(f * th) * 0.6 + 0.2 * math.sin((2 * f + 2) * th + 2.0)
                    g = cv2.GaussianBlur(mask, (0, 0), e.get("blur", 60) * S / 1.5)
                    canvas[..., :3] += (g * e.get("strength", 0.05) * k)[..., None]
                else:
                    x0, y0, x1, y1 = bb
                    span = (x1 - x0) + 2 * e.get("travel_pad", 200) * S / 1.5
                    u = (t * e.get("speed", 1.6) - 0.3)
                    sx = x0 - e.get("travel_pad", 200) * S / 1.5 + u * span
                    ang = e.get("angle", 0.55)
                    wd = e.get("width", 38) * S / 1.5
                    cyb = (y0 + y1) / 2
                    q = (self.xx - sx) + ang * (self.yy - cyb)
                    band = np.exp(-(q / wd) ** 2) * e.get("strength", 0.16) + \
                        np.exp(-((q - 1.8 * wd) / (wd / 3)) ** 2) * e.get("strength", 0.16) * 0.6
                    canvas[..., :3] += (band * mask)[..., None]
            elif typ == "bloom":
                canvas[..., :3] = bloom(canvas[..., :3], e, t, S)
            elif typ == "particles":
                self.materials.particles(canvas, e, t)
            elif typ == "vignette":
                canvas[..., :3] *= (1 - e.get("amount", 0.18) * self.r ** 2.2)[..., None]
            elif typ == "grain":
                if not hasattr(self, "_grain"):
                    self._grain = np.random.default_rng(e.get("seed", 7)).normal(0, e.get("amount", 0.012),
                                                                                (self.h, self.w)).astype(np.float32)
                canvas[..., :3] += self._grain[..., None]
        return canvas

    def material_pass(self, p, t):
        """Project-specific renderers can override this hook. Return premultiplied float RGBA."""
        img = p.img
        for e in p.effects:
            if e["type"] in ("light", "particles", "vapor"):
                if img is p.img:
                    img = img.copy()
                getattr(self.materials, e["type"])(img, e, t)
        return img

    def defocus(self, layer, depth, t):
        if not self.focus:
            return layer
        distance = abs(track(self.focus["depth"], t) - depth)
        radius = min(self.focus.get("max", 10), distance * self.focus.get("aperture", 6))
        return diffuse(layer, self.S * radius)

    # ---------------------------------------------------------- frame
    def frame(self, i):
        samples = int(self.scene.get("samples", 1))
        shutter = float(self.scene.get("shutter", 0.5))
        if samples < 1 or not 0 <= shutter <= 1:
            raise ValueError("Use samples >= 1 and shutter in [0, 1]")
        energy = None
        for j in range(samples):
            index = i + ((j + 0.5) / samples - 0.5) * shutter
            t = (index / self.n) % 1 if self.loop else min(1, max(0, index / max(1, self.n - 1)))
            rgb = self.sample(t)
            if samples == 1:
                break
            if energy is None:
                energy = rgb * rgb
            else:
                energy += rgb * rgb
        if samples > 1:
            rgb = np.sqrt(energy / samples)
        return (rgb * 255 + 0.5).astype(np.uint8)

    def sample(self, t):
        th = TAU * t
        cx, cy, dg, rum, push_scale = self.cam_at(t, th)
        canvas = np.zeros((self.h, self.w, 4), np.float32)
        for p in self.pieces:
            base = self.material_pass(p, t)
            if p.shadow:
                sh, cfg = p.shadow
                off = cfg.get("offset", [-3, 3])
                if p.k_map is not None:
                    M_eff, _, _ = self.piece_effects(p, t, th)
                    sh_img = warp(sh, M_eff, self.size) if not np.allclose(M_eff, np.eye(3)) else sh
                    sh_layer = self.warp_continuous(sh_img, p.k_map, cx, cy, dg, rum, p.rumble,
                                                    cfg.get("depth", -0.12), off)
                else:
                    M, _, _ = self.piece_transform(p, t, th, cx, cy, dg, rum, cfg.get("depth", -0.12), off)
                    sh_layer = warp(sh, M, self.size)
                canvas = over(canvas, self.defocus(sh_layer, p.depth, t))
            if p.k_map is not None:
                M_eff, bright, warps = self.piece_effects(p, t, th)
                img = self.apply_warps(base, warps, th, p) if warps else base
                if not np.allclose(M_eff, np.eye(3)):
                    img = warp(img, M_eff, self.size)
                layer = self.warp_continuous(img, p.k_map, cx, cy, dg, rum, p.rumble)
            else:
                M, bright, warps = self.piece_transform(p, t, th, cx, cy, dg, rum)
                img = self.apply_warps(base, warps, th, p) if warps else base
                layer = warp(img, M, self.size)
            if bright != 1.0:
                layer[..., :3] *= bright
            canvas = over(canvas, self.defocus(layer, p.depth, t))
        canvas = self.apply_fx(canvas, th, t, cx, cy, dg, rum)
        rgb = np.clip(canvas[..., :3], 0, 1)
        # Overscan stays centered. Anchor only the creative push, keeping the subject framed.
        ax, ay = self.cam.get("anchor", [self.W0 / 2, self.H0 / 2])
        Z = about(self.w / 2, self.h / 2, self.zoom) @ about(ax * self.S, ay * self.S, push_scale)
        rgb = cv2.warpAffine(rgb, np.float32(Z[:2]), self.size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        return rgb


def main(renderer_class=Renderer):
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--scene", default="scene.json")
    ap.add_argument("--frames", help="comma list of frame indices to render (preview)")
    ap.add_argument("--no-video", action="store_true")
    a = ap.parse_args()

    proj = Path(a.project).resolve()
    scene = json.loads((proj / a.scene).read_text())
    R = renderer_class(proj, scene)
    fdir = proj / "frames"
    fdir.mkdir(exist_ok=True)
    if a.frames:
        idx = [((int(x) % R.n) if R.loop else max(0, min(R.n - 1, int(x)))) for x in a.frames.split(",")]
    else:
        idx = list(range(R.n))
    mode = f"{'loop' if R.loop else 'oneshot'}/{R.cam_mode}"
    print(f"canvas {R.w}x{R.h}  {R.fps}fps x {R.n} frames  mode={mode}  zoom={R.zoom}  pieces={len(R.pieces)}")
    for i in idx:
        Image.fromarray(R.frame(i)).save(fdir / f"f{i:03d}.png")

    out = proj / "out"
    out.mkdir(exist_ok=True)
    if a.frames:
        picks = idx
    elif R.loop:
        picks = [0, R.n // 4, R.n // 2, 3 * R.n // 4]
    else:
        picks = [0, round((R.n - 1) / 3), round(2 * (R.n - 1) / 3), R.n - 1]
    ims = [Image.open(fdir / f"f{i:03d}.png") for i in picks]
    tw = 360
    th_ = round(R.h * tw / R.w)
    sheet = Image.new("RGB", (tw * len(ims), th_))
    for k, im in enumerate(ims):
        sheet.paste(im.resize((tw, th_), Image.LANCZOS), (k * tw, 0))
    sheet.save(out / "contact.jpg", quality=88)
    print(f"contact sheet: {out / 'contact.jpg'}")
    if a.frames:
        return

    if R.loop and R.n >= 3:
        f = lambda i: np.asarray(Image.open(fdir / f"f{i:03d}.png")).astype(np.float32)
        seam = np.abs(f(R.n - 1) - f(0)).mean()
        # compare with the two neighbouring steps (motion speed varies over the loop)
        typ = (np.abs(f(R.n - 2) - f(R.n - 1)).mean() + np.abs(f(0) - f(1)).mean()) / 2
        ratio = seam / max(typ, 1e-6)
        print(f"loop seam: last->first {seam:.2f} vs neighbours {typ:.2f}  (ratio {ratio:.2f}; 0.7-1.3 = seamless)"
              + ("" if 0.6 < ratio < 1.4 else "  !! check for non-integer freq / one-shot motion"))

    if not a.no_video:
        mp4 = out / ("loop.mp4" if R.loop else "live.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(R.fps), "-i", str(fdir / "f%03d.png"),
                        "-frames:v", str(R.n), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-preset", "slow",
                        "-movflags", "+faststart", str(mp4)], check=True)
        print(f"video: {mp4}")


if __name__ == "__main__":
    main()
