#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "pillow"]
# ///
"""Do two sets of captures show the same picture, given how much two captures of ONE tree differ?

    perf_imgdiff.py noise <dir a> <dir b> --out noise.json
    perf_imgdiff.py compare <base dir> <candidate dir> --noise noise.json --out <dir>
        [--mult 3] [--dssim-floor 0.002] [--tile-floor 0.02]

Images pair by file name. Per image: dssim (1 - mean SSIM over 8x8 luma blocks), tile (the worst 64x64 tile's dssim: a
local artifact a whole-image mean hides) and shift (mean absolute RGB difference, 0..1: a colour or exposure move).
`noise` records each measure for two captures of the same tree. `compare` calls an image changed when a measure is
over max(mult x its noise, its floor). For each changed image it writes <name>.diff.png (the difference, x8) and a
blind pair blind/<name>.X.png, blind/<name>.Y.png whose order is in blind/key.json (the reviewer is not shown it).
Writes <dir>/compare.json; exit 0 same, 4 changed.
"""
import argparse
import json
import os
import random
import shutil
import sys

import numpy as np
from PIL import Image

BLOCK, TILE = 8, 64
SHIFT_FLOOR = 0.004


def load(path):
    return np.asarray(Image.open(path).convert("RGB")).astype(np.float64)


def blocks(a):
    h, w = a.shape[0] // BLOCK * BLOCK, a.shape[1] // BLOCK * BLOCK
    return a[:h, :w].reshape(h // BLOCK, BLOCK, w // BLOCK, BLOCK).swapaxes(1, 2).reshape(h // BLOCK, w // BLOCK, -1)


def measures(a, b):
    if a.shape != b.shape:
        return None
    luma = lambda x: x @ np.array([0.2126, 0.7152, 0.0722])
    x, y = blocks(luma(a)), blocks(luma(b))
    mx, my = x.mean(-1), y.mean(-1)
    vx, vy = x.var(-1), y.var(-1)
    cov = ((x - mx[..., None]) * (y - my[..., None])).mean(-1)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    d = 1 - ((2 * mx * my + c1) * (2 * cov + c2)) / ((mx ** 2 + my ** 2 + c1) * (vx + vy + c2))
    n = TILE // BLOCK
    th, tw = d.shape[0] // n * n, d.shape[1] // n * n
    tiles = d[:th, :tw].reshape(th // n, n, tw // n, n).mean((1, 3)) if th and tw else d
    return {"dssim": float(d.mean()), "tile": float(tiles.max()), "shift": float(np.abs(a - b).mean() / 255)}


def pairs(da, db):
    names = sorted(n for n in os.listdir(da) if n.lower().endswith(".png"))
    missing = [n for n in names if not os.path.exists(os.path.join(db, n))]
    return names, missing


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("mode", choices=["noise", "compare"])
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--noise")
    ap.add_argument("--out", required=True)
    ap.add_argument("--mult", type=float, default=3.0)
    ap.add_argument("--dssim-floor", type=float, default=0.002)
    ap.add_argument("--tile-floor", type=float, default=0.02)
    a = ap.parse_args()
    names, missing = pairs(a.a, a.b)
    if not names or missing:
        sys.exit(f"perf_imgdiff: no captures in {a.a}, or {a.b} lacks {missing}")
    if a.mode == "noise":
        out = {n: measures(load(os.path.join(a.a, n)), load(os.path.join(a.b, n))) for n in names}
        with open(a.out, "w") as f:
            json.dump(out, f, indent=1)
        for n, m in out.items():
            print(f"noise  {n:28} dssim {m['dssim']:.4f}  tile {m['tile']:.4f}  shift {m['shift']:.4f}")
        return
    with open(a.noise) as f:
        noise = json.load(f)
    os.makedirs(os.path.join(a.out, "blind"), exist_ok=True)
    floors = {"dssim": a.dssim_floor, "tile": a.tile_floor, "shift": SHIFT_FLOOR}
    images, changed, key = {}, [], {}
    for n in names:
        base, cand = load(os.path.join(a.a, n)), load(os.path.join(a.b, n))
        m = measures(base, cand)
        if m is None:
            images[n] = {"verdict": "changed", "why": "the size changed"}
            changed.append(n)
            continue
        limits = {k: max(a.mult * noise.get(n, {}).get(k, 0.0), floors[k]) for k in floors}
        over = [k for k in floors if m[k] > limits[k]]
        images[n] = dict(m, limits=limits, verdict="changed" if over else "same", over=over)
        if over:
            changed.append(n)
            stem = n[:-4]
            Image.fromarray(np.clip(np.abs(base - cand) * 8, 0, 255).astype(np.uint8)).save(os.path.join(a.out, stem + ".diff.png"))
            order = ["base", "candidate"]
            random.shuffle(order)
            for label, which in zip("XY", order):
                shutil.copy(os.path.join(a.a if which == "base" else a.b, n), os.path.join(a.out, "blind", f"{stem}.{label}.png"))
            key[stem] = {"X": order[0], "Y": order[1]}
    with open(os.path.join(a.out, "blind", "key.json"), "w") as f:
        json.dump(key, f, indent=1)
    with open(os.path.join(a.out, "compare.json"), "w") as f:
        json.dump({"verdict": "changed" if changed else "same", "changed": changed, "images": images}, f, indent=1)
    for n, m in images.items():
        if m["verdict"] == "changed":
            print(f"VISUAL changed  {n:28} over: {', '.join(m.get('over', [])) or m.get('why')}")
    print(f"VISUAL {'changed' if changed else 'same'}: {len(changed)} of {len(names)} captures past the noise floor ({a.out}/compare.json)")
    sys.exit(4 if changed else 0)


if __name__ == "__main__":
    main()
