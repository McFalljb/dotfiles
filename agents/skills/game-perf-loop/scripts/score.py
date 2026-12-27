#!/usr/bin/env python3
"""Scoring, gating, hitch-stretch ingestion, memory guardrails, and per-lane attribution.

    score.py score --target target.json --run <run dir> [--baseline <dir>] [--best <dir>] [--net-lines N] [--metrics]
    score.py attribute --before <best/score.json> --after <batch/score.json> --lanes <lanes.json> [--out <attr.json>]

`score` validates every repeat for tour completeness, finite timings, consistent quality/output/pacing,
folds rep-*/summary.json (+ optional frames.csv & bench_report.py report.json) into score.json.
`attribute` deterministically classifies each merged lane as WON, TIE_CLEAN, HITCHHIKER, REGRESSED,
UNRESOLVED, or DUPLICATE_TARGET (exiting 10 unless every lane is WON/TIE_CLEAN).
"""
import argparse
import csv
import glob
import json
import math
import os
import statistics
import sys

THERMAL_RANK = {"nominal": 0, "fair": 1, "serious": 2, "critical": 3}
PASS_STAT_NUM_KEYS = ("draws", "pipelines", "instances", "tris", "dispatches", "workgroups", "pixels")


def load(path):
    with open(path) as f:
        return json.load(f)


def is_finite_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(float(x))


def med(xs):
    xs = [x for x in xs if is_finite_num(x)]
    return statistics.median(xs) if xs else None


def mean(xs):
    xs = [x for x in xs if is_finite_num(x)]
    return sum(xs) / len(xs) if xs else None


def phase(row, names):
    return sum(float(ms) for name, ms in (row.get("top_phases") or []) if name in names and is_finite_num(ms))


def steady_mode_of(cfg):
    mode = cfg.get("steady_mode", "max")
    if mode not in ("sum", "max"):
        raise SystemExit(f"score: unknown score.steady_mode {mode!r} (expected 'sum' or 'max')")
    return mode


def steady_of(row, cfg):
    """Returns (steady, gpu, cpu) or raises ValueError if required timings are missing/non-finite."""
    gpu_w = cfg.get("gpu_weight", 1.0)
    raw_gpu = row.get("gpu_busy_ms")
    raw_cpu = row.get("cpu_frame_ms")
    if gpu_w > 0 and not is_finite_num(raw_gpu):
        raise ValueError("missing or non-finite gpu_busy_ms")
    if not is_finite_num(raw_cpu):
        raise ValueError("missing or non-finite cpu_frame_ms")
    gpu = float(raw_gpu) if is_finite_num(raw_gpu) else 0.0
    cpu = max(0.0, float(raw_cpu) - phase(row, cfg.get("wait_phases") or []))
    w_gpu = gpu_w * gpu
    steady = max(w_gpu, cpu) if steady_mode_of(cfg) == "max" else w_gpu + cpu
    return steady, gpu, cpu


def hitches_per_10k(frames_csv, budget_ms):
    if not os.path.exists(frames_csv):
        return None
    by, n = {}, {}
    with open(frames_csv) as f:
        for r in csv.DictReader(f):
            c = r["cond"]
            n[c] = n.get(c, 0) + 1
            if float(r["dt_ms"]) > budget_ms:
                by[c] = by.get(c, 0) + 1
    return {c: 1e4 * by.get(c, 0) / n[c] for c in n}


def is_uncapped_summary(sm):
    """Return effective uncapped state — prefers observed pacing over requested kinds."""
    meta = sm.get("meta") or {}
    pacing = sm.get("pacing") or meta.get("pacing")
    if isinstance(pacing, str) and pacing:
        return pacing == "uncapped"
    if isinstance(sm.get("uncapped"), bool):
        return sm["uncapped"]
    kinds = meta.get("kinds")
    if isinstance(kinds, str):
        return "uncapped" in kinds.split(":")
    if isinstance(kinds, list):
        return "uncapped" in kinds
    return False


def fold_pass_stages(rows):
    dicts = [r.get("pass_stages") for r in rows if isinstance(r.get("pass_stages"), dict)]
    if not dicts:
        return None
    names = sorted({n for d in dicts for n in d})
    out = {}
    for n in names:
        vs = [d[n].get("vertex") for d in dicts if isinstance(d.get(n), dict) and is_finite_num(d[n].get("vertex"))]
        fs = [d[n].get("fragment") for d in dicts if isinstance(d.get(n), dict) and is_finite_num(d[n].get("fragment"))]
        entry = {}
        if vs:
            entry["vertex"] = round(med(vs), 3)
        if fs:
            entry["fragment"] = round(med(fs), 3)
        if entry:
            out[n] = entry
    return out or None


def fold_pass_stats(rows):
    dicts = [r.get("pass_stats") for r in rows if isinstance(r.get("pass_stats"), dict)]
    if not dicts:
        return None
    names = sorted({n for d in dicts for n in d})
    out = {}
    for n in names:
        entries = [d[n] for d in dicts if isinstance(d.get(n), dict)]
        item = {}
        for k in PASS_STAT_NUM_KEYS:
            vals = [e.get(k) for e in entries if is_finite_num(e.get(k))]
            if vals:
                m = med(vals)
                item[k] = round(m) if k == "pixels" else round(m, 2)
        if item:
            out[n] = item
    return out or None


def _top_hitch_cause(hitch_obj):
    causes = hitch_obj.get("causes") if isinstance(hitch_obj.get("causes"), dict) else {}
    worst = hitch_obj.get("worst") if isinstance(hitch_obj.get("worst"), list) else []
    valid = [(k, v) for k, v in causes.items() if isinstance(v, dict)]
    if valid:
        valid.sort(key=lambda kv: (-(kv[1].get("sum_excess_ms") or 0.0), -(kv[1].get("max_ms") or 0.0), -(kv[1].get("count") or 0), kv[0]))
        top = valid[0][0]
        primary = next((w.get("primary") for w in worst if isinstance(w, dict) and w.get("cause") == top and w.get("primary")), None)
        return top, primary
    if worst and isinstance(worst[0], dict) and worst[0].get("cause"):
        return worst[0].get("cause"), worst[0].get("primary")
    return None, None


def fold_hitch_causes(cause_dicts):
    if not cause_dicts:
        return None
    names = sorted({cn for d in cause_dicts for cn in d if isinstance(d.get(cn), dict)})
    if not names:
        return {}
    out = {}
    for cn in names:
        cnts = [(d.get(cn) or {}).get("count", 0) for d in cause_dicts]
        excesses = [(d.get(cn) or {}).get("sum_excess_ms", 0.0) for d in cause_dicts]
        maxes = [d[cn].get("max_ms") for d in cause_dicts if isinstance(d.get(cn), dict) and is_finite_num(d[cn].get("max_ms"))]
        out[cn] = {"count": round(med(cnts), 2), "max_ms": round(min(maxes), 3) if maxes else None, "sum_excess_ms": round(med(excesses), 3)}
    return out


def fold_segment_hitches(rows):
    h_objs = [r.get("hitches") for r in rows if isinstance(r.get("hitches"), dict)]
    if not h_objs:
        return None
    parsed = [_top_hitch_cause(h) for h in h_objs]
    by_rep = [c for c, _ in parsed]
    non_none = [c for c in by_rep if c is not None]
    primaries = [p for c, p in parsed if c is not None and p]
    folded = fold_hitch_causes([h.get("causes") if isinstance(h.get("causes"), dict) else {} for h in h_objs])
    if not non_none:
        hc, hp = None, None
    elif len(h_objs) == 1 or (len(non_none) == len(h_objs) and len(set(non_none)) == 1):
        hc = non_none[0]
        hp = primaries[0] if (primaries and len(set(primaries)) == 1) else None
    else:
        hc, hp = "unstable", None
    res = {"hitch_causes_by_rep": by_rep, "hitch_causes": folded}
    if hc is not None:
        res["hitch_cause"] = hc
    if hp is not None:
        res["hitch_primary"] = hp
    return res


def extract_resource_metrics(sums):
    """Pull optional RSS (MB), VRAM (MB), and boot time (ms) from summary meta/memory/boot."""
    def grab(keys):
        vals = []
        for s in sums:
            meta = s.get("meta") or {}
            mem = s.get("memory") or {}
            boot = s.get("boot") or {}
            for src in (meta, mem, boot, s):
                if isinstance(src, dict):
                    for k in keys:
                        v = src.get(k)
                        if is_finite_num(v):
                            vals.append(float(v))
                            break
                    else:
                        continue
                    break
        return round(med(vals), 2) if len(vals) == len(sums) else None

    return {
        "rss_mb": grab(("rss_mb", "peak_rss_mb", "ours_mb")),
        "vram_mb": grab(("vram_mb", "peak_vram_mb", "gpu_mem_mb")),
        "boot_ms": grab(("boot_ms", "ready_ms")),
    }


def _stretch_cause_id(st):
    """Stable identifier for a bench_report.py stretch (free of changing millisecond prose)."""
    bound = (st.get("bound") or "unknown").lower()
    if bound in ("cpu_work", "cpu"):
        zs = st.get("zones_excess_ms") or []
        if zs and isinstance(zs[0], (list, tuple)) and zs[0]:
            return str(zs[0][0])
    if bound in ("gpu_wait", "gpu"):
        ps = st.get("passes_excess_ms") or []
        if ps and isinstance(ps[0], (list, tuple)) and ps[0]:
            return str(ps[0][0])
    # Fallback for custom reports with non-prose short cause ids.
    raw_cause = st.get("cause")
    if isinstance(raw_cause, str) and raw_cause and not raw_cause.startswith("unattributed:") and " +" not in raw_cause:
        return raw_cause
    return bound


def read_bench_stretches(rep_paths, limit=8):
    """Ingest real bench_report.py report.json files to surface non-snap hitch stretches."""
    total_reps = len(rep_paths)
    reports_found = 0
    grouped = {}
    for rep_idx, sp in enumerate(rep_paths):
        rp = os.path.join(os.path.dirname(sp), "report.json")
        if not os.path.exists(rp):
            continue
        try:
            rep = load(rp)
        except Exception:
            continue
        reports_found += 1
        per_rep = {}
        for st in rep.get("stretches") or []:
            if not isinstance(st, dict):
                continue
            # Filter out tour teleports (real bench_report.py uses non-empty snap_frames; legacy may use snap=True).
            if st.get("snap_frames") or st.get("snap"):
                continue
            place = f"{st.get('cond', '?')}/{st.get('seg', '?')}"
            bound = st.get("bound") or "unknown"
            cause_id = _stretch_cause_id(st)
            key = (place, bound, cause_id)
            rec = per_rep.setdefault(key, {"peak": 0.0, "excess": 0.0, "triggers": set()})
            if is_finite_num(st.get("peak_ms")):
                rec["peak"] = max(rec["peak"], float(st["peak_ms"]))
            if is_finite_num(st.get("excess_ms")):
                rec["excess"] += float(st["excess_ms"])
            trigs = st.get("triggers")
            if isinstance(trigs, dict):
                rec["triggers"].update(str(k) for k in trigs.keys())
            elif isinstance(trigs, list):
                for tr in trigs:
                    if isinstance(tr, str):
                        rec["triggers"].add(tr)
                    elif isinstance(tr, dict) and tr.get("name"):
                        rec["triggers"].add(str(tr["name"]))
        for key, rec in per_rep.items():
            place, bound, cause_id = key
            entry = grouped.setdefault(key, {"place": place, "bound": bound, "cause": cause_id, "rep_peaks": [], "rep_excess": [], "triggers": set(), "reps": 0})
            entry["rep_peaks"].append(rec["peak"])
            entry["rep_excess"].append(rec["excess"])
            entry["triggers"].update(rec["triggers"])
            entry["reps"] += 1

    if not grouped:
        return [], reports_found

    out = []
    for item in grouped.values():
        # Complete repeat coverage required for reproducibility (missing report never inflates reproducibility).
        reproducible = reports_found == total_reps and item["reps"] == total_reps
        out.append({
            "place": item["place"],
            "bound": item["bound"],
            "cause": item["cause"],
            "reproducible": reproducible,
            "reps": item["reps"],
            "reports_found": reports_found,
            "peak_ms": round(min(item["rep_peaks"]), 2) if item["rep_peaks"] else None,
            "excess_ms": round(med(item["rep_excess"]), 2) if item["rep_excess"] else None,
            "triggers": sorted(item["triggers"])[:5],
        })
    out.sort(key=lambda x: (not x["reproducible"], -(x["excess_ms"] or 0.0), -(x["peak_ms"] or 0.0)))
    return out[:limit], reports_found


def read_cpu_zones(rep_paths):
    """Extract median CPU zone costs across repeats from bench_report.py costs.zones_mean (or costs.zones)."""
    by_zone = {}
    found = 0
    for sp in rep_paths:
        rp = os.path.join(os.path.dirname(sp), "report.json")
        if not os.path.exists(rp):
            continue
        try:
            rep = load(rp)
        except Exception:
            continue
        costs = rep.get("costs")
        if not isinstance(costs, dict):
            continue
        zm = costs.get("zones_mean")
        zd = costs.get("zones")
        parsed = {}
        if isinstance(zm, list):
            for item in zm:
                if isinstance(item, (list, tuple)) and len(item) >= 2 and is_finite_num(item[1]):
                    parsed[str(item[0])] = float(item[1])
        elif isinstance(zd, dict):
            for name, val in zd.items():
                ms = val.get("mean_ms") if isinstance(val, dict) else (val if is_finite_num(val) else None)
                if is_finite_num(ms):
                    parsed[str(name)] = float(ms)
        if not parsed:
            continue
        found += 1
        for name, ms in parsed.items():
            by_zone.setdefault(name, []).append(ms)
    if not found or found != len(rep_paths):
        return {}
    return {k: round(med(v), 3) for k, v in by_zone.items() if len(v) == found}


def read_run(run_dir, cfg, expected_target):
    reps = sorted(glob.glob(os.path.join(run_dir, "rep-*", "summary.json")))
    if not reps:
        raise SystemExit(f"score: no rep-*/summary.json under {run_dir}")
    sums = [load(p) for p in reps]
    integrity_errors = []

    req_conds = list(expected_target.get("conditions") or [])
    req_quality = expected_target.get("quality")
    req_output = expected_target.get("output")
    uncapped_flags = [is_uncapped_summary(sm) for sm in sums]
    if len(set(uncapped_flags)) > 1:
        integrity_errors.append(f"inconsistent uncapped pacing across repeats: {uncapped_flags}")

    for idx, sm in enumerate(sums, 1):
        meta = sm.get("meta") or {}
        if req_quality and sm.get("quality") != req_quality:
            integrity_errors.append(f"rep-{idx}: quality is {sm.get('quality')!r}, expected {req_quality!r}")
        if req_output and meta.get("output") != req_output:
            integrity_errors.append(f"rep-{idx}: output is {meta.get('output')!r}, expected {req_output!r}")
        s_conds = sm.get("conditions") or {}
        for c in req_conds:
            if c not in s_conds:
                integrity_errors.append(f"rep-{idx}: missing requested condition {c!r}")
        if idx > 1:
            if set(s_conds.keys()) != set((sums[0].get("conditions") or {}).keys()):
                integrity_errors.append(f"rep-{idx}: condition set differs from rep-1")
            if set((sm.get("segments") or {}).keys()) != set((sums[0].get("segments") or {}).keys()):
                integrity_errors.append(f"rep-{idx}: segment set differs from rep-1")

    hit = [hitches_per_10k(os.path.join(os.path.dirname(p), "frames.csv"), cfg["budget_ms"]) for p in reps]
    conds = list((sums[0].get("conditions") or {}).keys())
    if not conds:
        integrity_errors.append("no conditions present in summary.json")

    thermal_per_repeat = [
        {"rep": i + 1, "start": (sm.get("meta") or {}).get("thermal_start"), "end": (sm.get("meta") or {}).get("thermal_end")}
        for i, sm in enumerate(sums)
    ]
    stretches, reports_found = read_bench_stretches(reps)
    out = {
        "repeats": len(sums),
        "meta": sums[0].get("meta") or {},
        "quality": sums[0].get("quality"),
        "uncapped": all(uncapped_flags) if uncapped_flags else False,
        "thermal_per_repeat": thermal_per_repeat,
        "warnings": sum(len(s.get("warnings") or []) for s in sums),
        "integrity_errors": integrity_errors,
        "conditions": {},
        "segments": {},
        "passes": {},
        "cpu_zones": read_cpu_zones(reps),
        "per_repeat": [],
        "resources": extract_resource_metrics(sums),
        "hitch_stretches": stretches,
        "reports_found": reports_found,
    }

    for k in sums[0].get("segments", {}):
        rows = [s["segments"][k] for s in sums if k in (s.get("segments") or {})]
        if len(rows) != len(sums):
            integrity_errors.append(f"segment {k!r} missing from one or more repeats")
            continue
        try:
            parts = [steady_of(r, cfg) for r in rows]
        except ValueError as e:
            integrity_errors.append(f"segment {k!r}: {e}")
            continue
        maxes = [float(r["max"]) for r in rows if is_finite_num(r.get("max"))]
        if len(maxes) != len(rows):
            integrity_errors.append(f"segment {k!r}: missing finite max frame time")
            continue
        seg_rec = {
            "cond": rows[0]["cond"],
            "steady": med([p[0] for p in parts]),
            "gpu": med([p[1] for p in parts]),
            "cpu": med([p[2] for p in parts]),
            "pmax": min(maxes),
            "p50": med([r.get("p50") for r in rows]),
            "counts": {n: med([r.get("counts", {}).get(n) for r in rows]) for n in rows[0].get("counts", {})},
        }
        for key_name, fn in (("pass_stages", fold_pass_stages), ("pass_stats", fold_pass_stats)):
            val = fn(rows)
            if val is not None:
                seg_rec[key_name] = val
        hi = fold_segment_hitches(rows)
        if hi is not None:
            seg_rec.update(hi)
        out["segments"][k] = seg_rec

    for c in conds:
        rows = [s["conditions"][c] for s in sums if c in (s.get("conditions") or {})]
        if len(rows) != len(sums):
            integrity_errors.append(f"condition {c!r} missing from one or more repeats")
            continue
        try:
            parts = [steady_of(r, cfg) for r in rows]
        except ValueError as e:
            integrity_errors.append(f"condition {c!r}: {e}")
            continue
        segs = [v for v in out["segments"].values() if v["cond"] == c]
        maxes = [float(r["max"]) for r in rows if is_finite_num(r.get("max"))]
        if not segs and len(maxes) != len(rows):
            integrity_errors.append(f"condition {c!r}: missing finite max frame time")
            continue
        cond_rec = {
            "steady": med([p[0] for p in parts]),
            "gpu": med([p[1] for p in parts]),
            "cpu": med([p[2] for p in parts]),
            "p50": med([r.get("p50") for r in rows]),
            "p99": med([r.get("p99") for r in rows]),
            "pmax": max(s["pmax"] for s in segs) if segs else min(maxes),
            "pmax_first": rows[0].get("max"),
            "hitches": med([h.get(c) for h in hit if h]) if any(hit) else None,
        }
        for key_name, fn in (("pass_stages", fold_pass_stages), ("pass_stats", fold_pass_stats)):
            val = fn(rows)
            if val is not None:
                cond_rec[key_name] = val
        hc_dicts = [r.get("hitch_causes") for r in rows if isinstance(r.get("hitch_causes"), dict)]
        if hc_dicts:
            cond_rec["hitch_causes"] = fold_hitch_causes(hc_dicts)
        out["conditions"][c] = cond_rec
        for name in sorted({n for r in rows for n in (r.get("passes") or {})}):
            vals = [(r.get("passes") or {}).get(name) for r in rows]
            if all(is_finite_num(v) for v in vals):
                out["passes"][f"{c}/{name}"] = med(vals)

    for s in sums:
        cs = s.get("conditions") or {}
        if all(c in cs for c in conds):
            try:
                out["per_repeat"].append({
                    "steady": mean([steady_of(cs[c], cfg)[0] for c in conds]),
                    "p99": mean([cs[c].get("p99") for c in conds]),
                })
            except ValueError:
                pass

    cs = list(out["conditions"].values())
    if cs:
        out["steady"] = mean([c["steady"] for c in cs])
        out["gpu"] = mean([c["gpu"] for c in cs])
        out["cpu"] = mean([c["cpu"] for c in cs])
        out["p50"] = mean([c["p50"] for c in cs])
        out["p99"] = mean([c["p99"] for c in cs])
        out["pmax"] = max(c["pmax"] for c in cs)
        pfirsts = [c["pmax_first"] for c in cs if is_finite_num(c.get("pmax_first"))]
        out["pmax_first"] = max(pfirsts) if pfirsts else None
        hs = [c["hitches"] for c in cs if c["hitches"] is not None]
        out["hitches"] = max(hs) if hs else None
        out["tail"] = (out["p99"] + out["pmax"]) / 2.0 if is_finite_num(out["p99"]) and is_finite_num(out["pmax"]) else None
    else:
        for k in ("steady", "gpu", "cpu", "p50", "p99", "pmax", "pmax_first", "hitches", "tail"):
            out[k] = None
    return out


def index(run, base, w):
    return 100.0 * ((1.0 - w) * run["steady"] / base["steady"] + w * run["tail"] / base["tail"])


def over(now, ref, pct, abs_delta):
    if not (is_finite_num(now) and is_finite_num(ref)) or ref <= 0:
        return False
    return (now - ref) > abs_delta and (now - ref) / ref * 100.0 > pct


def gate_resources(run, ref, label, g, fails, flags):
    rr, br = run.get("resources") or {}, ref.get("resources") or {}
    for metric, unit, fpct, fabs, wpct, wabs in (
        ("rss_mb", "MB", "rss_fail_pct", "rss_fail_mb", "rss_flag_pct", "rss_flag_mb"),
        ("vram_mb", "MB", "vram_fail_pct", "vram_fail_mb", "vram_flag_pct", "vram_flag_mb"),
        ("boot_ms", "ms", "boot_fail_pct", "boot_fail_ms", None, None),
    ):
        now, old = rr.get(metric), br.get(metric)
        if old is not None and now is None:
            fails.append(f"{label}: {metric} telemetry disappeared (baseline had {old:.1f} {unit})")
            continue
        if now is None or old is None or old <= 0:
            continue
        if fpct in g and fabs in g and over(now, old, g[fpct], g[fabs]):
            fails.append(f"{label}: {metric} {old:.1f} -> {now:.1f} {unit}")
        elif wpct and wabs and wpct in g and wabs in g and over(now, old, g[wpct], g[wabs]):
            flags.append(f"{label}: {metric} grew {old:.1f} -> {now:.1f} {unit}")


def gate_against(run, ref, label, g, fails, flags, steady_mode="max"):
    cpu_ratio = g.get("cpu_headroom_ratio")
    cpu_budget = g.get("cpu_budget_ms")
    # Every baseline condition and segment must still be present in candidate.
    for c in ref["conditions"]:
        if c not in run["conditions"]:
            fails.append(f"{label}: baseline condition {c!r} missing from candidate")
    for k in ref["segments"]:
        if k not in run["segments"]:
            fails.append(f"{label}: baseline segment {k!r} missing from candidate")

    for c, v in run["conditions"].items():
        r = ref["conditions"].get(c)
        if not r:
            fails.append(f"{label}: condition {c} missing from reference")
            continue
        if over(v["steady"], r["steady"], g["condition_pct"], g["condition_ms"]):
            fails.append(f"{label}: {c} steady {r['steady']:.2f} -> {v['steady']:.2f} ms")
        if steady_mode == "max" and over(v["cpu"], r["cpu"], g["condition_pct"], g["condition_ms"]):
            over_b = cpu_budget is not None and v["cpu"] > cpu_budget
            over_r = cpu_ratio is not None and v["gpu"] > 0 and v["cpu"] > v["gpu"] * cpu_ratio
            if over_b or over_r:
                fails.append(f"{label}: {c} cpu headroom {r['cpu']:.2f} -> {v['cpu']:.2f} ms (gpu {v['gpu']:.2f} ms)")
            else:
                flags.append(f"{label}: {c} cpu {r['cpu']:.2f} -> {v['cpu']:.2f} ms while GPU-bound (possible DVFS)")
        if over(v["pmax"], r["pmax"], g["pmax_pct"], g["pmax_ms"]):
            fails.append(f"{label}: {c} pmax {r['pmax']:.2f} -> {v['pmax']:.2f} ms")
        if v["hitches"] is not None and r["hitches"] is not None:
            tol = max(g["hitch_add_per_10k"], r["hitches"] * g.get("hitch_pct", 0.0) / 100.0)
            if v["hitches"] - r["hitches"] > tol:
                fails.append(f"{label}: {c} hitches {r['hitches']:.1f} -> {v['hitches']:.1f} per 10k")
    for k, v in run["segments"].items():
        r = ref["segments"].get(k)
        if not r:
            fails.append(f"{label}: segment {k} missing from reference")
            continue
        if over(v["steady"], r["steady"], g["segment_pct"], g["segment_ms"]):
            fails.append(f"{label}: {k} steady {r['steady']:.2f} -> {v['steady']:.2f} ms")
        for n, now in v["counts"].items():
            was = r["counts"].get(n)
            if now is None or was is None or was == 0 or abs(now - was) / abs(was) * 100.0 <= g["counts_pct"]:
                continue
            line = f"{label}: {k} count {n} {was:.0f} -> {now:.0f}"
            if n in g.get("counts_fail", []):
                fails.append(line)
            elif n in g.get("counts_flag", []):
                flags.append(line)
    for k, now in run["passes"].items():
        if over(now, ref["passes"].get(k), g["pass_pct"], g["pass_ms"]):
            line = f"{label}: pass {k} {ref['passes'][k]:.2f} -> {now:.2f} ms"
            (fails if g.get("pass_mode") == "fail" else flags).append(line)
    gate_resources(run, ref, label, g, fails, flags)


def clock_factor(run, ref):
    ratios = [now / ref["passes"][k] for k, now in run["passes"].items() if now and ref["passes"].get(k) and ref["passes"][k] >= 0.05]
    return statistics.median(ratios) if len(ratios) >= 8 else None


def mean_passes(record):
    """Mean ms per GPU pass over the conditions where that pass was observed (never treating missing as 0)."""
    by = {}
    for k, ms in (record.get("passes") or {}).items():
        if is_finite_num(ms) and "/" in k:
            by.setdefault(k.split("/", 1)[1], []).append(float(ms))
    return {name: sum(vals) / len(vals) for name, vals in by.items() if vals}


def pass_conds(record, pass_name):
    """Set of conditions where `pass_name` had a finite reading."""
    out = set()
    for k, ms in (record.get("passes") or {}).items():
        if is_finite_num(ms) and "/" in k:
            cond, pname = k.split("/", 1)
            if pname == pass_name:
                out.add(cond)
    return out


def hotspots(run, n=8):
    if not is_finite_num(run.get("steady")) or run["steady"] <= 0:
        return []
    rows = []
    for name, ms in mean_passes(run).items():
        rows.append({"kind": "gpu pass", "name": name, "ms": round(ms, 3), "share_pct": round(100.0 * ms / run["steady"], 1)})
    rows.append({"kind": "cpu", "name": "cpu work", "ms": round(run["cpu"], 3), "share_pct": round(100.0 * run["cpu"] / run["steady"], 1)})
    rows.sort(key=lambda r: -r["ms"])

    spikes = sorted(run["segments"].items(), key=lambda kv: -(kv[1]["pmax"] - (kv[1]["p50"] or 0)))[:3]
    hitch = []
    for k, v in spikes:
        hr = {"kind": "hitch site", "name": k, "ms": round(v["pmax"], 2), "over_p50_ms": round(v["pmax"] - (v["p50"] or 0), 2)}
        if v.get("hitch_cause"):
            hr["cause"] = v["hitch_cause"]
        hitch.append(hr)
    for st in (run.get("hitch_stretches") or [])[:3]:
        if st.get("reproducible"):
            hitch.append({
                "kind": "hitch stretch",
                "name": st["place"],
                "ms": st.get("peak_ms") or 0.0,
                "excess_ms": st.get("excess_ms"),
                "bound": st.get("bound"),
                "cause": st.get("cause"),
                "triggers": st.get("triggers"),
            })
    return rows[:n] + hitch


def cmd_score(a):
    t = load(a.target)
    cfg, g = t["score"], t["gate"]
    steady_mode = steady_mode_of(cfg)
    run = read_run(a.run, cfg, t)
    fails, flags, invalid = [], [], None
    is_uncapped = bool(run.get("uncapped"))
    s = {
        "session": t["session"],
        "run": os.path.abspath(a.run),
        "repeats": run["repeats"],
        "steady_mode": steady_mode,
        "uncapped": is_uncapped,
        "thermal_per_repeat": run["thermal_per_repeat"],
    }

    if run["integrity_errors"]:
        fails.extend(run["integrity_errors"])
    if run["warnings"]:
        invalid = f"{run['warnings']} unreadable line(s) in bench output"

    max_thermal = cfg.get("max_thermal", "fair")
    max_rank = THERMAL_RANK.get(max_thermal, 1)
    t_bad, t_elev = [], []
    for tr in run["thermal_per_repeat"]:
        worst = max([r for r in (THERMAL_RANK.get(tr.get("start")), THERMAL_RANK.get(tr.get("end"))) if r is not None], default=-1)
        desc = f"rep-{tr['rep']}: {tr.get('start') or '?'}->{tr.get('end') or '?'}"
        if worst > max_rank:
            t_bad.append(desc)
        elif worst >= 1:
            t_elev.append(desc)
    if t_bad:
        invalid = invalid or f"thermal throttling detected ({', '.join(t_bad)}; max_thermal={max_thermal})"

    if run["steady"] is None or run["tail"] is None:
        invalid = invalid or "incomplete tour timings (missing steady or tail metrics)"

    if not a.baseline:
        s.update(mode="baseline", raw=100.0, reported=100.0, best=None, would_keep=(len(fails) == 0 and invalid is None))
        steadies = [r["steady"] for r in run["per_repeat"]]
        s["noise_pct"] = round(100.0 * (max(steadies) - min(steadies)) / 2.0 / run["steady"], 2) if len(steadies) > 1 and run["steady"] else None
        s["deadband_pct"] = max(cfg["deadband_pct"], 2.0 * (s["noise_pct"] or 0.0))
        s["clock_k"] = None
    elif invalid is None:
        base = load(os.path.join(a.baseline, "score.json"))
        base_run, best = base["record"], load(os.path.join(a.best or a.baseline, "score.json"))
        if base.get("steady_mode", "max") != steady_mode:
            fails.append(f"vs baseline: steady_mode differs ({base.get('steady_mode')!r} vs {steady_mode!r})")
        if bool(base.get("uncapped")) != is_uncapped:
            fails.append(f"vs baseline: pacing differs (baseline uncapped={base.get('uncapped')}, run uncapped={is_uncapped})")
        raw = index(run, base_run, cfg["w_tail"])
        band = base["deadband_pct"]
        tie = abs(raw - best["reported"]) <= band / 100.0 * best["reported"]
        adds = tie and a.net_lines > 0
        reported = round(best["reported"] + 0.001, 3) if adds else best["reported"] if tie else round(raw, 3)
        steadies = [r["steady"] for r in run["per_repeat"]]
        cand_noise = round(100.0 * (max(steadies) - min(steadies)) / 2.0 / run["steady"], 2) if len(steadies) > 1 and run["steady"] else None
        s.update(mode="compare", raw=round(raw, 3), best=best["reported"], deadband_pct=band, reported=reported,
                 noise_pct=base.get("noise_pct"), cand_noise_pct=cand_noise, net_lines=a.net_lines)
        s["would_keep"] = False if adds else "tie" if tie else raw < best["reported"]
        spread_lim = max(2.0 * band, cfg.get("max_repeat_spread_pct", 6.0))
        if cand_noise is not None and cand_noise > spread_lim:
            flags.append(f"repeat spread +/-{cand_noise:.2f}% exceeds {spread_lim:.1f}%")
        gate_against(run, base_run, "vs baseline", g, fails, flags, steady_mode=steady_mode)
        if a.best and os.path.abspath(a.best) != os.path.abspath(a.baseline):
            gate_against(run, best["record"], "vs best", g, fails, flags, steady_mode=steady_mode)
        k = clock_factor(run, best["record"])
        s["clock_k"] = round(k, 3) if k else None
        if k and abs(k - 1.0) * 100.0 > cfg["clock_pct"]:
            invalid = invalid or f"all GPU passes shifted together (median ratio {k:.2f}): clock shift or whole-frame change"
    else:
        s.update(mode="compare", raw=None, best=None, deadband_pct=cfg["deadband_pct"], reported=None, would_keep=False, clock_k=None)

    active_res = [k for k, v in run["resources"].items() if v is not None]
    res_status = f"active ({', '.join(active_res)})" if active_res else "inactive (bench emits no rss_mb/vram_mb/boot_ms)"

    hz = t.get("display_hz")
    s["headroom"] = round(run["gpu"] / (1000.0 / hz), 2) if hz and is_finite_num(run.get("gpu")) else None
    if t_elev:
        flags.insert(0, f"thermal state elevated ({', '.join(t_elev)})")
    s.update(
        valid=invalid is None,
        invalid_reason=invalid,
        gates={"fails": fails, "flags": flags},
        parts={k: round(run[k], 3) if is_finite_num(run.get(k)) else None for k in ("steady", "gpu", "cpu", "p50", "p99", "pmax", "pmax_first", "tail", "hitches")},
        resources=run["resources"],
        resource_gates=res_status,
        hitch_stretches=run["hitch_stretches"],
        hotspots=hotspots(run),
        record=run,
    )
    with open(os.path.join(a.run, "score.json"), "w") as f:
        json.dump(s, f, indent=1)

    p = s["parts"]
    if a.metrics and s["valid"]:
        print(f"METRIC score={s['reported']}")
        for k in ("steady", "gpu", "cpu", "p50", "p99", "pmax"):
            print(f"METRIC {k}_ms={p[k]}")
    for h in s["hotspots"][:4]:
        if "share_pct" in h:
            print(f"hotspot  {h['kind']:13} {h['name']:24} {h['ms']:7.2f} ms ({h['share_pct']}%)")
        else:
            cause = f", cause: {h['cause']}" if h.get("cause") else ""
            print(f"hotspot  {h['kind']:13} {h['name']:24} {h['ms']:7.2f} ms{cause}")
    if s["valid"]:
        for line in flags[:2]:
            print(f"FLAG  {line}")
        for line in fails[:3]:
            print(f"GATE  {line}")
    else:
        print(f"MEASUREMENT_INVALID: {invalid}")
    print(f"parts  steady={p['steady']} gpu={p['gpu']} cpu={p['cpu']} p99={p['p99']} pmax={p['pmax']} hitches/10k={p['hitches']} resource_gates={res_status}")
    verdict = "baseline" if s["mode"] == "baseline" else ("tie" if s["would_keep"] == "tie" else "better" if s["would_keep"] else "not-better")
    print(f"SCORE {s['reported']} (raw {s['raw']}, best {s['best']}, deadband {s['deadband_pct']}%): {verdict}; {len(fails)} fail(s), {len(flags)} flag(s)")


def canonical_target_key(kind, name):
    """Normalize target_kind aliases so duplicate lanes cannot bypass duplicate detection."""
    k = (kind or "").lower().strip()
    if k in ("gpu pass", "pass", "gpu"):
        return ("gpu_pass", name)
    if k in ("cpu zone", "zone"):
        return ("cpu_zone", name)
    if k in ("cpu", "cpu work"):
        if name and name not in ("cpu", "cpu work"):
            return ("cpu_zone", name)
        return ("cpu_work", "cpu")
    if k == "segment":
        return ("segment", name)
    if k in ("hitch", "hitch site", "hitch stretch"):
        return ("hitch_site", name)
    if k == "steady":
        return ("steady", "steady")
    return (k, name)


def lookup_target(record, kind, name):
    """Exact metric lookup — never silently falls back to an unrelated aggregate."""
    ck, cname = canonical_target_key(kind, name)
    if ck == "gpu_pass":
        return mean_passes(record).get(cname)
    if ck == "cpu_zone":
        return (record.get("cpu_zones") or {}).get(cname)
    if ck == "cpu_work":
        return record.get("cpu")
    if ck == "segment":
        seg = (record.get("segments") or {}).get(cname)
        return seg.get("steady") if seg else None
    if ck == "hitch_site":
        seg = (record.get("segments") or {}).get(cname)
        return seg.get("pmax") if seg else None
    if ck == "steady":
        return record.get("steady")
    return None


def cmd_attribute(a):
    before = load(a.before)
    after = load(a.after)
    lanes = load(a.lanes)
    brec, arec = before["record"], after["record"]
    deadband = float(before.get("deadband_pct") or 1.5)

    results = []
    any_drop = False
    seen_targets = set()
    for lane in lanes:
        slug = lane["slug"]
        kind = lane.get("target_kind", "gpu pass")
        name = lane["target_name"]
        net_lines = int(lane.get("net_lines", lane.get("net_lines_est", 0)))
        tkey = canonical_target_key(kind, name)
        bval = lookup_target(brec, kind, name)
        aval = lookup_target(arec, kind, name)
        delta_ms = delta_pct = None

        # For GPU passes, require identical condition coverage so dropped telemetry cannot look faster.
        pass_cov_bad = tkey[0] == "gpu_pass" and (pass_conds(brec, tkey[1]) != pass_conds(arec, tkey[1]) or not pass_conds(brec, tkey[1]))

        if tkey in seen_targets:
            verdict = "DUPLICATE_TARGET"
            any_drop = True
        elif pass_cov_bad or not is_finite_num(bval) or not is_finite_num(aval) or bval <= 0:
            verdict = "UNRESOLVED"
            any_drop = True
        else:
            seen_targets.add(tkey)
            delta_ms = round(aval - bval, 3)
            delta_pct = round(100.0 * (aval - bval) / bval, 2)
            is_hitch = kind.lower().startswith("hitch")
            win_pct = 10.0 if is_hitch else max(2.0, deadband)
            win_abs = 1.0 if is_hitch else 0.10
            reg_pct = 10.0 if is_hitch else max(5.0, deadband * 2.0)
            reg_abs = 1.0 if is_hitch else 0.20
            if (bval - aval) >= win_abs and (-delta_pct) >= win_pct:
                verdict = "WON"
            elif (aval - bval) >= reg_abs and delta_pct >= reg_pct:
                verdict = "REGRESSED"
                any_drop = True
            elif net_lines <= 0:
                verdict = "TIE_CLEAN"
            else:
                verdict = "HITCHHIKER"
                any_drop = True
        results.append({
            "slug": slug,
            "target_kind": kind,
            "target_name": name,
            "before_ms": round(bval, 3) if is_finite_num(bval) else None,
            "after_ms": round(aval, 3) if is_finite_num(aval) else None,
            "delta_ms": delta_ms,
            "delta_pct": delta_pct,
            "net_lines": net_lines,
            "verdict": verdict,
        })
        print(f"ATTR  {verdict:16} {slug:20} {kind}:{name}  {bval} -> {aval} ms ({delta_pct}%) net_lines={net_lines}")

    summary = {"all_clean": not any_drop, "lanes": results}
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w") as f:
            json.dump(summary, f, indent=1)
    sys.exit(10 if any_drop else 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    sc = sub.add_parser("score")
    sc.add_argument("--target", required=True)
    sc.add_argument("--run", required=True)
    sc.add_argument("--baseline")
    sc.add_argument("--best")
    sc.add_argument("--net-lines", type=int, default=0)
    sc.add_argument("--metrics", action="store_true")

    at = sub.add_parser("attribute")
    at.add_argument("--before", required=True)
    at.add_argument("--after", required=True)
    at.add_argument("--lanes", required=True)
    at.add_argument("--out")

    a = ap.parse_args()
    cmd_score(a) if a.cmd == "score" else cmd_attribute(a)


if __name__ == "__main__":
    main()
