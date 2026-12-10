#!/usr/bin/env python3
"""Nano Banana 3 client via the Antigravity CLI (agy) built-in `generate_image` tool.

agy has no image subcommand: its agent delegates to `generate_image` (Google Nano Banana 3,
fixed server-side). This module forces exactly one tool call with exact arguments, then finds
the produced file in agy's brain folder and copies it out, so the result never depends on the
agent copying files correctly.

Python:
    from nb3 import generate
    path = generate(prompt, name="girl", ratio="3:4", images=["src.png"], out="gen", transparent=True)

CLI (same flags as before + retries):
    python3 nb3.py --prompt "..." --name hero --ratio 3:2 [--image ref.png] --out gen [--transparent]

Standard library only (Pillow optional, used for size / alpha checks).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

RATIOS = ["1:1", "2:3", "3:2", "3:4", "4:3", "9:16", "16:9"]
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
BRAIN = Path(os.environ.get("AGY_BRAIN_DIR", Path.home() / ".gemini/antigravity-cli/brain"))
TRANSIENT = ("503", "unavailable", "no capacity", "rate limit", "429", "resource_exhausted",
             "deadline", "timeout", "temporarily")


class NB3Error(RuntimeError):
    pass


def ratio_value(r: str) -> float:
    a, b = r.split(":")
    return int(a) / int(b)


def nearest_ratio(w: int, h: int) -> str:
    return min(RATIOS, key=lambda r: abs(ratio_value(r) - w / h))


def agy_available(agy: str = None) -> bool:
    return shutil.which(agy or os.environ.get("AGY_BIN", "agy")) is not None


def _build_prompt(prompt: str, name: str, ratio: str, inputs: list[Path]) -> str:
    lines = [
        "This is a non-interactive run. Do not ask questions or wait for confirmation.",
        "Call the generate_image tool exactly once (delegate to an image-capable subagent if you do not have it).",
        "Use these arguments and nothing else:",
        "- Prompt: the text between <<< and >>> below, passed VERBATIM, without rewriting, expanding or translating it.",
        f"- ImageName: {name}",
        f'- AspectRatio: "{ratio}"',
    ]
    if inputs:
        lines.append("- ImagePaths: " + json.dumps([str(p) for p in inputs]))
    lines += ["<<<", prompt, ">>>",
              "Do not create, copy, move or modify any files, and do not run shell commands.",
              "When done, report the saved file path and the exact generate_image arguments you used."]
    return "\n".join(lines)


def _find_output(conv_id: str, name: str, started: float) -> Path | None:
    folder = BRAIN / conv_id
    if not folder.is_dir():
        return None
    stem = name.lower().replace("-", "_")
    cands = [p for p in folder.rglob("*")
             if p.is_file() and p.suffix.lower() in IMAGE_EXT and p.stat().st_mtime >= started - 1]
    named = [p for p in cands if p.name.lower().replace("-", "_").startswith(stem)]
    pool = named or cands
    return max(pool, key=lambda p: p.stat().st_mtime) if pool else None


def image_info(path: Path) -> dict | None:
    try:
        from PIL import Image
        with Image.open(path) as im:
            info = {"width": im.width, "height": im.height, "format": im.format, "mode": im.mode}
            if "A" in im.getbands():
                h = im.getchannel("A").histogram()
                n = sum(h)
                info["alpha0"] = round(sum(h[:16]) / n, 4)   # treat alpha<16 as empty
                info["alpha_max"] = max(i for i, c in enumerate(h) if c)
            return info
    except Exception:
        return None


def has_real_transparency(path: Path, min_empty: float = 0.02) -> bool:
    info = image_info(path) or {}
    return info.get("alpha0", 0) >= min_empty and info.get("alpha_max", 0) > 0


def generate_once(prompt: str, name: str, ratio: str, images=(), out: str | os.PathLike = ".",
                  model: str | None = None, timeout: int = 420, agy: str | None = None) -> tuple[Path | None, dict]:
    """One agy call. Returns (saved_path or None, result dict). Never raises on generation failure."""
    agy = agy or os.environ.get("AGY_BIN", "agy")
    if ratio not in RATIOS:
        raise NB3Error(f"ratio must be one of {RATIOS}")
    if not all(c.isalnum() or c in "_-" for c in name):
        raise NB3Error("name may contain only letters, digits, _ and -")
    if shutil.which(agy) is None:
        raise NB3Error(f"agy executable not found: {agy} (install Antigravity CLI and sign in once)")

    out = Path(out).expanduser().resolve()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run = out / f"agy-{stamp}-{name}"
    run.mkdir(parents=True, exist_ok=False)

    work = Path(tempfile.mkdtemp(prefix="agy-image-"))   # empty throwaway workspace
    inputs = []
    for i, src in enumerate(images, 1):
        src = Path(src).expanduser().resolve()
        if not src.is_file():
            raise NB3Error(f"input image not found: {src}")
        dst = work / f"input-{i:02d}{src.suffix.lower()}"
        shutil.copy2(src, dst)
        inputs.append(dst)

    full = _build_prompt(prompt, name, ratio, inputs)
    (run / "prompt.txt").write_text(full, encoding="utf-8")
    cmd = [agy, "--dangerously-skip-permissions", "-p", full, "--output-format", "json"]
    if model:
        cmd += ["--model", model]

    started = time.time()
    try:
        p = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        rc, stdout, stderr = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        rc = "timeout"
        stdout = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        stderr = e.stderr.decode() if isinstance(e.stderr, bytes) else (e.stderr or "")
    elapsed = round(time.time() - started, 1)
    (run / "agy.json").write_text(stdout or "", encoding="utf-8")
    (run / "stderr.log").write_text(stderr or "", encoding="utf-8")

    try:
        resp = json.loads(stdout)
    except Exception:
        resp = {}
    conv = resp.get("conversation_id")
    src = _find_output(conv, name, started) if conv else None
    result = {"exit": rc, "seconds": elapsed, "conversation_id": conv, "status": resp.get("status"),
              "usage": resp.get("usage"), "source": str(src) if src else None, "run_dir": str(run)}
    saved = None
    if src:
        saved = run / f"{name}{src.suffix.lower()}"
        shutil.copy2(src, saved)
        result["output"] = str(saved)
        result["image"] = image_info(saved)
    else:
        text = (str(resp.get("response", "")) + " " + (stderr or "")).lower()
        result["transient"] = rc == "timeout" or any(k in text for k in TRANSIENT)
        result["reason"] = str(resp.get("response", ""))[-600:] or (stderr or "")[-600:]
    (run / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    return saved, result


def generate(prompt: str, name: str, ratio: str = "1:1", images=(), out: str | os.PathLike = ".",
             transparent: bool = False, retries: int = 3, backoff: float = 15.0, log=None, **kw) -> Path:
    """generate_once with retries. Retries on: no image (any reason), or transparent=True but the
    PNG came back opaque. Raises NB3Error after the last attempt."""
    log = log or (lambda m: print(m, file=sys.stderr, flush=True))
    last = {}
    for attempt in range(1, retries + 2):
        path, last = generate_once(prompt, name, ratio, images, out, **kw)
        if path and (not transparent or has_real_transparency(path)):
            log(f"[nb3] {name}: saved {path} ({last['seconds']}s, try {attempt})")
            return path
        why = "opaque output (no alpha)" if path else ("transient: " if last.get("transient") else "") + \
            (last.get("reason") or "no image").strip().splitlines()[-1][:160]
        log(f"[nb3] {name}: try {attempt} failed — {why}")
        if attempt <= retries:
            time.sleep(backoff * attempt)
    raise NB3Error(f"{name}: no usable image after {retries + 1} tries; see {last.get('run_dir')}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--name", default="image")
    ap.add_argument("--ratio", default="1:1", choices=RATIOS)
    ap.add_argument("--image", action="append", default=[], help="reference / edit input (repeatable)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--transparent", action="store_true", help="require a real alpha channel (retry otherwise)")
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--model", help="agy orchestration model; the image model itself is fixed by Google")
    ap.add_argument("--timeout", type=int, default=420)
    a = ap.parse_args()
    try:
        p = generate(a.prompt, a.name, a.ratio, a.image, a.out, transparent=a.transparent,
                     retries=a.retries, model=a.model, timeout=a.timeout)
    except NB3Error as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print(f"Saved: {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
