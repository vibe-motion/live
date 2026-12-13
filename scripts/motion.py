"""Time tracks, image-space material effects and deterministic particle systems."""

import itertools
import math

import cv2
import numpy as np


def track(value, t):
    """Scalar or ordered [normalized time, value] keys. Hold the ends and ease between beats."""
    if not isinstance(value, list):
        return float(value)
    if not value or any(len(k) != 2 or not 0 <= k[0] <= 1 for k in value):
        raise ValueError("Expected [[time, value], ...] with time in [0, 1]")
    if any(a[0] >= b[0] for a, b in itertools.pairwise(value)):
        raise ValueError("Key times must increase")
    if t <= value[0][0]:
        return float(value[0][1])
    for (a, x), (b, y) in itertools.pairwise(value):
        if t <= b:
            u = (t - a) / (b - a)
            return x + (y - x) * u * u * (3 - 2 * u)
    return float(value[-1][1])


def diffuse(img, sigma):
    """Bound the blur kernel on large frames. Keep RGBA premultiplied through filtering."""
    if sigma <= 0.05:
        return img
    h, w = img.shape[:2]
    if sigma <= 5:
        return cv2.GaussianBlur(img, (0, 0), sigma)
    reduction = sigma / 5
    small = cv2.resize(
        img,
        (max(1, round(w / reduction)), max(1, round(h / reduction))),
        interpolation=cv2.INTER_AREA,
    )
    return cv2.resize(
        cv2.GaussianBlur(small, (0, 0), 5), (w, h), interpolation=cv2.INTER_LINEAR
    )


def bloom(rgb, cfg, t, scale):
    """Diffuse highlight energy in approximate linear light with a soft shoulder."""
    light = np.maximum(rgb, 0) ** 2
    peak = np.max(light, axis=2)
    hot = np.maximum(peak - cfg.get("threshold", 0.8) ** 2, 0)
    energy = light * (hot / np.maximum(peak, 1e-5))[..., None]
    sigma = cfg.get("radius", 16) * scale
    spill = diffuse(energy, sigma) * 0.7 + diffuse(energy, sigma * 3) * 0.3
    strength = max(0, track(cfg.get("strength", 0.25), t))
    return np.sqrt(light + (1 - np.minimum(1, light)) * (1 - np.exp(-spill * strength)))


class Materials:
    """Evaluate localized fields before camera movement so masks stay attached to the layer."""

    def __init__(self, project, xx, yy, scale):
        self.project, self.x, self.y, self.scale = (
            project,
            xx / scale,
            yy / scale,
            scale,
        )
        self.masks = {}

    def mask(self, e):
        weight = 1.0
        if "mask" in e:
            path = self.project / e["mask"]
            if path not in self.masks:
                m = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
                if m is None:
                    raise FileNotFoundError(f"Cannot load material mask {path}")
                self.masks[path] = cv2.resize(
                    m.astype(np.float32) / 255, self.x.shape[::-1]
                )
            weight = self.masks[path]
        if "radius" in e:
            x, y = e["center"]
            rx, ry = e["radius"]
            weight = weight * np.exp(
                -(((self.x - x) / rx) ** 2 + ((self.y - y) / ry) ** 2)
            )
        return weight

    def displace(self, e, t, phase):
        """Refraction or travelling waves, in design pixels mapped to inverse lookup offsets."""
        amount = track(e.get("amp", 2), t) * self.scale * self.mask(e)
        length = float(e.get("wavelength", 60))
        if length <= 0:
            raise ValueError("wavelength must be positive")
        k = math.tau / length
        if e["type"] == "ripple":
            x, y = e["center"]
            aspect = max(0.05, e.get("aspect", 0.45))
            dx, dy = self.x - x, (self.y - y) / aspect
            r = np.sqrt(dx * dx + dy * dy + 1)
            a = amount * np.sin(k * r - phase) / r
            return a * dx, a * dy * aspect
        angle = math.radians(e.get("angle", 0))
        c, s = math.cos(angle), math.sin(angle)
        u, v = c * self.x + s * self.y, -s * self.x + c * self.y
        wave = np.sin(k * u - phase + 0.55 * np.sin(0.7 * k * v + phase))
        wave += 0.3 * np.sin(k * (1.68 * u + 0.65 * v) - 2 * phase)
        ax, ay = e.get("direction", [0, 1])
        return amount * wave * ax, amount * wave * ay

    def light(self, img, e, t):
        """Soft elliptical exposure or moving colored light, constrained by alpha and matte."""
        x, y = (track(v, t) for v in e["center"])
        angle = math.radians(e.get("angle", 0))
        c, s = math.cos(angle), math.sin(angle)
        dx, dy = self.x - x, self.y - y
        rx, ry = e.get("width", [80, 250])
        falloff = np.exp(
            -(((c * dx + s * dy) / rx) ** 2 + ((c * dy - s * dx) / ry) ** 2)
        )
        power = falloff * self.mask(e) * track(e.get("strength", 0.3), t)
        color = np.float32(e.get("color", [1, 0.8, 0.55]))
        rgb = img[..., :3]
        # Bound positive light by available headroom. Negative values darken in place.
        headroom = np.maximum(img[..., 3:4] - rgb, 0)
        rgb += headroom * (1 - np.exp(-np.maximum(power, 0)[..., None] * color))
        rgb *= np.exp(np.minimum(power, 0)[..., None] * color)

    def particles(self, img, e, t):
        """Soft particles born at a point or across a field. Same instant, same pixels on seek."""
        rng = np.random.default_rng(e.get("seed", 7))
        count = int(e.get("count", 60))
        h, w = self.x.shape
        S = self.scale
        x0, y0, x1, y1 = e.get("box", [0, 0, w / S, h / S])
        x = rng.uniform(x0, x1, count)
        y = rng.uniform(y0, y1, count)
        age = (rng.random(count) + t * e.get("cycles", 1)) % 1
        phase = rng.random(count) * math.tau
        dx, dy = e.get("travel", [0, 120])
        ax, ay = e.get("gravity", [0, 0])
        spread = e.get("spread", 0)
        x += age * (dx + rng.normal(0, spread, count) + 0.5 * ax * age)
        x += e.get("curl", 8) * np.sin(age * math.tau + phase) * np.sqrt(age)
        y += age * (dy * rng.uniform(0.8, 1.2, count) + 0.5 * ay * age)
        radius = (
            rng.uniform(*e.get("size", [0.8, 2.5]), count)
            * S
            * (1 + age * e.get("grow", 0))
        )
        opacity = track(e.get("opacity", 0.7), t) * rng.uniform(0.5, 1, count)
        opacity *= np.sin(math.pi * age) ** 2
        color = np.float32(e.get("color", [1, 1, 1]))
        for px, py, r, alpha in zip(x * S, y * S, radius, opacity):
            if alpha < 0.001 or r <= 0:
                continue
            r = max(0.4, r)
            left, right = max(0, int(px - 3 * r)), min(w, math.ceil(px + 3 * r))
            top, bottom = max(0, int(py - 3 * r)), min(h, math.ceil(py + 3 * r))
            if left >= right or top >= bottom:
                continue
            u = (np.arange(left, right, dtype=np.float32) - px) / r
            v = (np.arange(top, bottom, dtype=np.float32) - py) / r
            a = (min(alpha, 1) * np.exp(-0.5 * (u**2 + v[:, None] ** 2)))[..., None]
            tile = img[top:bottom, left:right]
            tile *= 1 - a
            tile[..., :3] += color * a
            tile[..., 3:4] += a

    def vapor(self, img, e, t):
        """Advect a noisy, widening plume from a fixed source along a curved path."""
        x, y = e["origin"]
        length, drift = e.get("rise", 180), e.get("drift", 85)
        width, spread = e.get("width", 8), e.get("spread", 40)
        if min(length, width) <= 0 or spread < 0:
            raise ValueError(
                "Vapor needs positive rise and width and nonnegative spread"
            )
        phase = math.tau * (t * e.get("cycles", 1) + e.get("phase", 0))
        pad = 4 * (width + spread)
        left = max(0, int((x + min(drift, 0) - pad) * self.scale))
        right = min(img.shape[1], math.ceil((x + max(drift, 0) + pad) * self.scale))
        top = max(0, int((y - length) * self.scale))
        bottom = min(img.shape[0], math.ceil(y * self.scale))
        if right <= left or bottom <= top:
            return
        box = np.s_[top:bottom, left:right]
        height = np.clip((y - self.y[box]) / length, 0, 1)
        # Wind bends the plume gradually. Two spatial frequencies break up the silhouette.
        along = height * 8 - phase
        wind = drift * height**1.35
        radius = width + spread * height
        off = (self.x[box] - x - wind) / radius
        bend = np.sin(along + 0.7 * np.cos(2 * along + off))
        a = off - (0.16 + height) * bend
        b = along + 0.65 * np.sin(a * 2 + along)
        noise = (
            np.sin(3 * a + b)
            + 0.55 * np.sin(7 * a - 2 * b + np.sin(4 * b))
            + 0.3 * np.sin(12 * a + 7 * b)
            + 0.16 * np.sin(19 * a - 13 * b)
        )
        density = np.exp(-0.75 * (a + 0.27 * noise) ** 2) * (1 + 0.45 * noise)
        density *= (1 - np.exp(-height * 18)) * (1 - height) ** 1.65
        alpha = (1 - np.exp(-track(e.get("opacity", 0.55), t) * density))[..., None]
        tile = img[box]
        tile *= 1 - alpha
        tile[..., :3] += np.float32(e.get("color", [1, 0.96, 0.9])) * alpha
        tile[..., 3:4] += alpha
