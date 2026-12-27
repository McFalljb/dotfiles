#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "pillow"]
# ///
"""3-Tier Quality-Bar image analyzer for game-perf-loop.

    imgdiff.py noise <dir_a> <dir_b> --out noise.json [--catastrophic-dssim 0.35]
    imgdiff.py compare <base_dir> <cand_dir> --noise noise.json --out <dir>
        [--mult 3.0] [--dssim-floor 0.008] [--tile-floor 0.06]
        [--shift-floor 0.015] [--catastrophic-dssim 0.35]

Tiers:
- Tier 1 (exit 6, catastrophic): missing/size mismatch, blank/flat collapse,
  NaN/magenta corruption (>5% hot magenta vs <1% in base), or dssim > catastrophic_dssim.
  `noise` also rejects blank/magenta/corrupt baseline calibration captures (exit 6).
- Tier 2 (exit 0, auto-pass): every view within max(mult * noise, floor) for dssim, tile, shift.
- Tier 3 (exit 4, quality-bar review): non-catastrophic visible difference. Uses ONE
  consistent randomized X/Y mapping across all views so overall X/Y verdicts are unambiguous.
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


def load_rgb(path):
    return np.asarray(Image.open(path).convert("RGB")).astype(np.float64)


def luma(rgb):
    return rgb @ np.array([0.2126, 0.7152, 0.0722])


def blocks(gray):
    h, w = gray.shape
    pad_h = (BLOCK - h % BLOCK) % BLOCK
    pad_w = (BLOCK - w % BLOCK) % BLOCK
    if pad_h or pad_w:
        gray = np.pad(gray, ((0, pad_h), (0, pad_w)), mode="edge")
    gh, gw = gray.shape
    return gray.reshape(gh // BLOCK, BLOCK, gw // BLOCK, BLOCK).swapaxes(1, 2).reshape(gh // BLOCK, gw // BLOCK, -1)


def max_tile_dssim(d):
    """Worst 64x64 tile mean dssim, including overlapping bottom/right edge tiles."""
    n = TILE // BLOCK
    bh, bw = d.shape
    if bh <= n and bw <= n:
        return float(d.mean())
    ys = list(range(0, max(1, bh - n + 1), n))
    if bh > n and ys[-1] != bh - n:
        ys.append(bh - n)
    xs = list(range(0, max(1, bw - n + 1), n))
    if bw > n and xs[-1] != bw - n:
        xs.append(bw - n)
    worst = 0.0
    for y in ys:
        y2 = min(bh, y + n)
        for x in xs:
            x2 = min(bw, x + n)
            v = float(d[y:y2, x:x2].mean())
            if v > worst:
                worst = v
    return worst


def magenta_frac(rgb):
    mask = (rgb[..., 0] > 230) & (rgb[..., 1] < 25) & (rgb[..., 2] > 230)
    return float(mask.mean())


def measures(a, b):
    if a.shape != b.shape:
        return None
    la, lb = luma(a), luma(b)
    x, y = blocks(la), blocks(lb)
    mx, my = x.mean(-1), y.mean(-1)
    vx, vy = x.var(-1), y.var(-1)
    cov = ((x - mx[..., None]) * (y - my[..., None])).mean(-1)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    d = 1.0 - ((2 * mx * my + c1) * (2 * cov + c2)) / ((mx ** 2 + my ** 2 + c1) * (vx + vy + c2))
    return {
        "dssim": float(d.mean()),
        "tile": max_tile_dssim(d),
        "shift": float(np.abs(a - b).mean() / 255.0),
        "base_std": float(la.std()),
        "cand_std": float(lb.std()),
        "base_magenta": magenta_frac(a),
        "cand_magenta": magenta_frac(b),
    }


def invalid_single_frame_reason(rgb, label):
    std = float(luma(rgb).std())
    if std < 2.0:
        return f"{label} frame is solid/blank (luma std {std:.2f} < 2.0)"
    mag = magenta_frac(rgb)
    if mag > 0.05:
        return f"{label} frame has NaN/magenta corruption ({mag * 100:.1f}% hot magenta)"
    return None


def catastrophic_reason(m, max_dssim):
    if m is None:
        return "image dimensions changed"
    if m["cand_std"] < 2.0:
        return f"candidate frame is solid/blank (luma std {m['base_std']:.1f} -> {m['cand_std']:.1f})"
    if m["base_std"] >= 10.0 and m["cand_std"] < m["base_std"] * 0.15 and m["dssim"] > 0.15:
        return f"severe contrast/blank collapse (luma std {m['base_std']:.1f} -> {m['cand_std']:.1f}, dssim {m['dssim']:.3f})"
    if m["cand_magenta"] > 0.05 and m["base_magenta"] < 0.01:
        return f"NaN/magenta corruption ({m['cand_magenta'] * 100:.1f}% hot magenta pixels)"
    if m["dssim"] > max_dssim:
        return f"extreme structural collapse (dssim {m['dssim']:.3f} > {max_dssim:.3f})"
    return None


def write_contact_strip(base_arr, cand_arr, diff_arr, out_path, max_panel_w=640):
    h, w = base_arr.shape[:2]
    scale = min(1.0, max_panel_w / float(w))
    pw, ph = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    panels = [
        Image.fromarray(arr.astype(np.uint8)).resize((pw, ph), Image.Resampling.LANCZOS)
        for arr in (base_arr, cand_arr, diff_arr)
    ]
    strip = Image.new("RGB", (pw * 3 + 8, ph), (20, 20, 24))
    strip.paste(panels[0], (0, 0))
    strip.paste(panels[1], (pw + 4, 0))
    strip.paste(panels[2], (pw * 2 + 8, 0))
    strip.save(out_path)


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
    ap.add_argument("--dssim-floor", type=float, default=0.008)
    ap.add_argument("--tile-floor", type=float, default=0.06)
    ap.add_argument("--shift-floor", type=float, default=0.015)
    ap.add_argument("--catastrophic-dssim", type=float, default=0.35)
    a = ap.parse_args()

    names, missing = pairs(a.a, a.b)
    if not names or missing:
        print(f"VISUAL catastrophic: missing captures in {a.b}: {missing}", file=sys.stderr)
        sys.exit(6)

    if a.mode == "noise":
        out = {}
        for n in names:
            ra = load_rgb(os.path.join(a.a, n))
            rb = load_rgb(os.path.join(a.b, n))
            for bad in (invalid_single_frame_reason(ra, f"baseline-a {n}"), invalid_single_frame_reason(rb, f"baseline-b {n}")):
                if bad:
                    print(f"VISUAL catastrophic calibration: {bad}", file=sys.stderr)
                    sys.exit(6)
            m = measures(ra, rb)
            if m is None:
                print(f"VISUAL catastrophic calibration: noise pair {n} has mismatched dimensions", file=sys.stderr)
                sys.exit(6)
            if m["dssim"] > a.catastrophic_dssim:
                print(f"VISUAL catastrophic calibration: noise pair {n} unstable (dssim {m['dssim']:.3f})", file=sys.stderr)
                sys.exit(6)
            out[n] = m
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w") as f:
            json.dump(out, f, indent=1)
        for n, m in out.items():
            print(f"noise  {n:28} dssim {m['dssim']:.4f}  tile {m['tile']:.4f}  shift {m['shift']:.4f}")
        return

    with open(a.noise) as f:
        noise = json.load(f)

    os.makedirs(os.path.join(a.out, "blind"), exist_ok=True)
    floors = {"dssim": a.dssim_floor, "tile": a.tile_floor, "shift": a.shift_floor}
    images, review_list, catastrophic_list = {}, [], []

    # One consistent randomized X/Y mapping for the entire review so overall X/Y verdicts are unambiguous.
    global_order = ["base", "candidate"]
    random.shuffle(global_order)
    views_key = {}

    for n in names:
        base = load_rgb(os.path.join(a.a, n))
        cand = load_rgb(os.path.join(a.b, n))
        m = measures(base, cand)
        cat = catastrophic_reason(m, a.catastrophic_dssim)
        if cat:
            catastrophic_list.append(n)
            images[n] = dict(m or {}, verdict="catastrophic", why=cat)
            continue
        limits = {k: max(a.mult * noise.get(n, {}).get(k, 0.0), floors[k]) for k in floors}
        over = [k for k in floors if m[k] > limits[k]]
        verdict = "review" if over else "same"
        images[n] = dict(m, limits=limits, verdict=verdict, over=over)
        if over:
            review_list.append(n)
            stem = n[:-4]
            diff_arr = np.clip(np.abs(base - cand) * 6.0, 0, 255)
            Image.fromarray(diff_arr.astype(np.uint8)).save(os.path.join(a.out, stem + ".diff.png"))
            write_contact_strip(base, cand, diff_arr, os.path.join(a.out, stem + ".compare.png"))
            for label, which in zip("XY", global_order):
                src = os.path.join(a.a if which == "base" else a.b, n)
                shutil.copy(src, os.path.join(a.out, "blind", f"{stem}.{label}.png"))
            views_key[stem] = {"X": global_order[0], "Y": global_order[1]}

    with open(os.path.join(a.out, "blind", "key.json"), "w") as f:
        json.dump({"order": {"X": global_order[0], "Y": global_order[1]}, "views": views_key}, f, indent=1)

    overall = "catastrophic" if catastrophic_list else "review" if review_list else "same"
    with open(os.path.join(a.out, "compare.json"), "w") as f:
        json.dump(
            {
                "verdict": overall,
                "catastrophic": catastrophic_list,
                "review": review_list,
                "images": images,
            },
            f,
            indent=1,
        )

    for n in catastrophic_list:
        print(f"VISUAL catastrophic  {n:28} {images[n]['why']}")
    for n in review_list:
        m = images[n]
        print(f"VISUAL review        {n:28} dssim {m['dssim']:.4f} tile {m['tile']:.4f} shift {m['shift']:.4f} (over: {', '.join(m['over'])})")
    print(f"VISUAL {overall}: {len(catastrophic_list)} catastrophic, {len(review_list)} for quality-bar review of {len(names)} views ({a.out}/compare.json)")

    if catastrophic_list:
        sys.exit(6)
    if review_list:
        sys.exit(4)
    sys.exit(0)


if __name__ == "__main__":
    main()
