#!/usr/bin/env python3
"""The one scoring and gating instrument both perf skills use (definitions: ../TARGET.md, Score and Gates).

    perf_score.py --target target.json --run <run dir> [--baseline <run dir>] [--best <run dir>]
        [--net-lines N] [--metrics]

<run dir> holds rep-1/, rep-2/, ... each with a summary.json in the summary contract (and frames.csv when the bench
writes one). With no --baseline this run IS the baseline (score 100). Writes <run dir>/score.json and prints a digest
whose last lines are the verdict (run_experiment shows the agent only the last 10 lines). --metrics also prints the
`METRIC name=value` lines pi-autoresearch parses; an invalid measurement prints none (so the run is not logged).
--net-lines is the change's added minus removed lines: within the deadband a change that adds code scores just worse
than the best (never kept), one that removes code scores exactly the best (a tie, kept with keep_on_tie).
Exit 0 whenever score.json was written: the verdict is data (valid, gates.fails), read by checks.sh and the coordinator.
"""
import argparse
import csv
import glob
import json
import os
import statistics
import sys

THERMAL_RANK = {"nominal": 0, "fair": 1, "serious": 2, "critical": 3}
PASS_STAT_NUM_KEYS = ("draws", "pipelines", "instances", "tris", "dispatches", "workgroups", "pixels")


def load(path):
    with open(path) as f:
        return json.load(f)


def med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def phase(row, names):
    return sum(ms for name, ms in (row.get("top_phases") or []) if name in names)


def steady_mode_of(cfg):
    mode = cfg.get("steady_mode", "sum")
    if mode not in ("sum", "max"):
        raise SystemExit(f"perf_score: unknown score.steady_mode {mode!r} (expected 'sum' or 'max')")
    return mode


def steady_of(row, cfg):
    """Steady frame cost: 'max' models pipelined GPU/CPU overlap (immune to CLPC P-core DVFS during gpu wait);
    'sum' adds GPU + CPU work serially (legacy/CPU-only)."""
    gpu = row.get("gpu_busy_ms") or 0.0
    cpu = max(0.0, (row.get("cpu_frame_ms") or 0.0) - phase(row, cfg["wait_phases"]))
    w_gpu = cfg.get("gpu_weight", 1.0) * gpu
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
    if sm.get("uncapped") is True:
        return True
    kinds = (sm.get("meta") or {}).get("kinds")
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
        vs = [d[n].get("vertex") for d in dicts if isinstance(d.get(n), dict) and d[n].get("vertex") is not None]
        fs = [d[n].get("fragment") for d in dicts if isinstance(d.get(n), dict) and d[n].get("fragment") is not None]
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
        if not entries:
            continue
        item = {}
        for k in PASS_STAT_NUM_KEYS:
            vals = [e.get(k) for e in entries if e.get(k) is not None]
            if vals:
                m = med(vals)
                item[k] = round(m) if k == "pixels" else round(m, 2)
        for e in entries:
            if "size" in e and e["size"] is not None:
                item["size"] = e["size"]
                break
        for e in entries:
            if "compute" in e and e["compute"] is not None:
                item["compute"] = bool(e["compute"])
                break
        if item:
            out[n] = item
    return out or None


def _top_hitch_cause(hitch_obj):
    causes = hitch_obj.get("causes") if isinstance(hitch_obj.get("causes"), dict) else {}
    worst = hitch_obj.get("worst") if isinstance(hitch_obj.get("worst"), list) else []
    valid_causes = [(k, v) for k, v in causes.items() if isinstance(v, dict)]
    if valid_causes:
        valid_causes.sort(
            key=lambda kv: (
                -(kv[1].get("sum_excess_ms") or 0.0),
                -(kv[1].get("max_ms") or 0.0),
                -(kv[1].get("count") or 0),
                kv[0],
            )
        )
        top_cause = valid_causes[0][0]
        primary = None
        for w in worst:
            if isinstance(w, dict) and w.get("cause") == top_cause and w.get("primary"):
                primary = w["primary"]
                break
        if primary is None and worst and isinstance(worst[0], dict):
            primary = worst[0].get("primary")
        return top_cause, primary
    if worst and isinstance(worst[0], dict) and worst[0].get("cause"):
        return worst[0].get("cause"), worst[0].get("primary")
    return None, None


def fold_hitch_causes(cause_dicts):
    if not cause_dicts:
        return None
    names = sorted({cn for d in cause_dicts for cn in d if isinstance(d.get(cn), dict)})
    if not names:
        return {}
    folded = {}
    for cn in names:
        cnts = [(d.get(cn) or {}).get("count", 0) for d in cause_dicts]
        excesses = [(d.get(cn) or {}).get("sum_excess_ms", 0.0) for d in cause_dicts]
        maxes = [d[cn].get("max_ms") for d in cause_dicts if isinstance(d.get(cn), dict) and d[cn].get("max_ms") is not None]
        folded[cn] = {
            "count": round(med(cnts), 2),
            "max_ms": round(min(maxes), 3) if maxes else None,
            "sum_excess_ms": round(med(excesses), 3),
        }
    return folded


def fold_segment_hitches(rows):
    h_objs = [r.get("hitches") for r in rows if isinstance(r.get("hitches"), dict)]
    if not h_objs:
        return None
    parsed = [_top_hitch_cause(h) for h in h_objs]
    causes_by_rep = [c for c, _ in parsed]
    non_none_causes = [c for c in causes_by_rep if c is not None]
    non_none_primaries = [p for c, p in parsed if c is not None and p]
    cause_dicts = [h.get("causes") if isinstance(h.get("causes"), dict) else {} for h in h_objs]
    folded_causes = fold_hitch_causes(cause_dicts)

    if not non_none_causes:
        hitch_cause, hitch_primary = None, None
    elif len(h_objs) == 1:
        hitch_cause = non_none_causes[0]
        hitch_primary = non_none_primaries[0] if non_none_primaries else None
    elif len(non_none_causes) == len(h_objs) and len(set(non_none_causes)) == 1:
        hitch_cause = non_none_causes[0]
        hitch_primary = non_none_primaries[0] if (non_none_primaries and len(set(non_none_primaries)) == 1) else None
    else:
        hitch_cause, hitch_primary = "unstable", None

    res = {"hitch_causes_by_rep": causes_by_rep, "hitch_causes": folded_causes}
    if hitch_cause is not None:
        res["hitch_cause"] = hitch_cause
    if hitch_primary is not None:
        res["hitch_primary"] = hitch_primary
    return res


def read_run(run_dir, cfg):
    """One run's repeats folded into one record: medians of the steady parts, the reproducible worst frame."""
    reps = sorted(glob.glob(os.path.join(run_dir, "rep-*", "summary.json")))
    if not reps:
        raise SystemExit(f"perf_score: no rep-*/summary.json under {run_dir}")
    sums = [load(p) for p in reps]
    hit = [hitches_per_10k(os.path.join(os.path.dirname(p), "frames.csv"), cfg["budget_ms"]) for p in reps]
    conds = list(sums[0]["conditions"])
    thermal_per_repeat = [
        {
            "rep": idx + 1,
            "start": (sm.get("meta") or {}).get("thermal_start"),
            "end": (sm.get("meta") or {}).get("thermal_end"),
        }
        for idx, sm in enumerate(sums)
    ]
    out = {"repeats": len(sums), "meta": sums[0].get("meta") or {}, "quality": sums[0].get("quality"),
           "uncapped": any(is_uncapped_summary(sm) for sm in sums),
           "thermal_per_repeat": thermal_per_repeat,
           "warnings": sum(len(s.get("warnings") or []) for s in sums), "conditions": {}, "segments": {}, "passes": {},
           "per_repeat": []}
    for k in sums[0]["segments"]:
        rows = [s["segments"][k] for s in sums if k in s["segments"]]
        parts = [steady_of(r, cfg) for r in rows]
        seg_rec = {
            "cond": rows[0]["cond"], "steady": med([p[0] for p in parts]),
            "gpu": med([p[1] for p in parts]), "cpu": med([p[2] for p in parts]),
            "pmax": min(r["max"] for r in rows),  # a hitch that is real is in every repeat
            "p50": med([r.get("p50") for r in rows]),
            "counts": {n: med([r.get("counts", {}).get(n) for r in rows]) for n in rows[0].get("counts", {})},
        }
        stages = fold_pass_stages(rows)
        if stages is not None:
            seg_rec["pass_stages"] = stages
        stats = fold_pass_stats(rows)
        if stats is not None:
            seg_rec["pass_stats"] = stats
        hitch_info = fold_segment_hitches(rows)
        if hitch_info is not None:
            seg_rec.update(hitch_info)
        out["segments"][k] = seg_rec
    for c in conds:
        rows = [s["conditions"][c] for s in sums]
        parts = [steady_of(r, cfg) for r in rows]
        segs = [v for v in out["segments"].values() if v["cond"] == c]
        cond_rec = {
            "steady": med([p[0] for p in parts]), "gpu": med([p[1] for p in parts]), "cpu": med([p[2] for p in parts]),
            "p50": med([r.get("p50") for r in rows]), "p99": med([r.get("p99") for r in rows]),
            "pmax": max(s["pmax"] for s in segs) if segs else min(r["max"] for r in rows),
            "pmax_first": rows[0].get("max"),  # the first repeat follows the build: the cold path, if anything is
            "hitches": med([h.get(c) for h in hit if h]) if any(hit) else None,
        }
        stages = fold_pass_stages(rows)
        if stages is not None:
            cond_rec["pass_stages"] = stages
        stats = fold_pass_stats(rows)
        if stats is not None:
            cond_rec["pass_stats"] = stats
        hc_dicts = [r.get("hitch_causes") for r in rows if isinstance(r.get("hitch_causes"), dict)]
        if hc_dicts:
            cond_rec["hitch_causes"] = fold_hitch_causes(hc_dicts)
        out["conditions"][c] = cond_rec
        for name in sorted({n for r in rows for n in r.get("passes", {})}):
            out["passes"][f"{c}/{name}"] = med([r["passes"].get(name) for r in rows])
    for s in sums:  # each repeat alone, for the noise between repeats
        cs = s["conditions"]
        out["per_repeat"].append({"steady": mean([steady_of(cs[c], cfg)[0] for c in conds]),
                                  "p99": mean([cs[c].get("p99") for c in conds])})
    cs = out["conditions"].values()
    out["steady"] = mean([c["steady"] for c in cs])
    out["gpu"] = mean([c["gpu"] for c in cs])
    out["cpu"] = mean([c["cpu"] for c in cs])
    out["p50"] = mean([c["p50"] for c in cs])
    out["p99"] = mean([c["p99"] for c in cs])
    out["pmax"] = max(c["pmax"] for c in cs)
    out["pmax_first"] = max(c["pmax_first"] for c in cs)
    hs = [c["hitches"] for c in cs if c["hitches"] is not None]
    out["hitches"] = max(hs) if hs else None
    out["tail"] = (out["p99"] + out["pmax"]) / 2
    return out


def index(run, base, w):
    return 100.0 * ((1 - w) * run["steady"] / base["steady"] + w * run["tail"] / base["tail"])


def over(now, ref, pct, ms):
    """Up by more than pct percent AND more than ms: a small number's noise is not a regression."""
    if now is None or ref is None or ref <= 0:
        return False
    return (now - ref) > ms and (now - ref) / ref * 100 > pct


def gate_against(run, ref, label, g, fails, flags, steady_mode="sum"):
    cpu_ratio = g.get("cpu_headroom_ratio")
    cpu_budget = g.get("cpu_budget_ms")
    for c, v in run["conditions"].items():
        r = ref["conditions"].get(c)
        if not r:
            fails.append(f"{label}: condition {c} missing from the reference")
            continue
        if over(v["steady"], r["steady"], g["condition_pct"], g["condition_ms"]):
            fails.append(f"{label}: {c} steady {r['steady']:.2f} -> {v['steady']:.2f} ms")
        if steady_mode == "max" and over(v["cpu"], r["cpu"], g["condition_pct"], g["condition_ms"]):
            over_budget = cpu_budget is not None and v["cpu"] > cpu_budget
            over_ratio = cpu_ratio is not None and v["gpu"] > 0 and v["cpu"] > v["gpu"] * cpu_ratio
            if over_budget or over_ratio:
                fails.append(f"{label}: {c} cpu headroom {r['cpu']:.2f} -> {v['cpu']:.2f} ms (gpu {v['gpu']:.2f} ms)")
            else:
                flags.append(f"{label}: {c} cpu {r['cpu']:.2f} -> {v['cpu']:.2f} ms while GPU-bound "
                             f"(gpu {v['gpu']:.2f} ms; possible CLPC P-core DVFS)")
        if over(v["pmax"], r["pmax"], g["pmax_pct"], g["pmax_ms"]):
            fails.append(f"{label}: {c} pmax {r['pmax']:.2f} -> {v['pmax']:.2f} ms")
        if v["hitches"] is not None and r["hitches"] is not None:
            hitch_tol = max(g["hitch_add_per_10k"], r["hitches"] * g.get("hitch_pct", 0.0) / 100.0)
            if v["hitches"] - r["hitches"] > hitch_tol:
                fails.append(f"{label}: {c} hitches {r['hitches']:.1f} -> {v['hitches']:.1f} per 10k frames")
    for k, v in run["segments"].items():
        r = ref["segments"].get(k)
        if not r:
            fails.append(f"{label}: segment {k} missing from the reference")
            continue
        if over(v["steady"], r["steady"], g["segment_pct"], g["segment_ms"]):
            fails.append(f"{label}: {k} steady {r['steady']:.2f} -> {v['steady']:.2f} ms")
        for n, now in v["counts"].items():
            was = r["counts"].get(n)
            if now is None or was is None or was == 0 or abs(now - was) / abs(was) * 100 <= g["counts_pct"]:
                continue
            line = f"{label}: {k} count {n} {was:.0f} -> {now:.0f}"
            if n in g["counts_fail"]:
                fails.append(line)
            elif n in g["counts_flag"]:
                flags.append(line)
    for k, now in run["passes"].items():
        if over(now, ref["passes"].get(k), g["pass_pct"], g["pass_ms"]):
            line = f"{label}: pass {k} {ref['passes'][k]:.2f} -> {now:.2f} ms"
            (fails if g["pass_mode"] == "fail" else flags).append(line)


def clock_factor(run, ref):
    """The median pass ratio: a change moves a few passes, the GPU's clock moves them all."""
    ratios = [now / ref["passes"][k] for k, now in run["passes"].items()
              if now and ref["passes"].get(k) and ref["passes"][k] >= 0.05]
    return statistics.median(ratios) if len(ratios) >= 8 else None


def hotspots(run, n=8):
    """Where the time is, most first: GPU passes and hitch sites, each with its share of the steady cost."""
    conds = list(run["conditions"])
    by = {}
    for k, ms in run["passes"].items():
        if ms is not None:
            by.setdefault(k.split("/", 1)[1], []).append(ms)
    rows = []
    for name, v in by.items():
        row = {"kind": "gpu pass", "name": name, "ms": round(sum(v) / len(conds), 3),
               "share_pct": round(100 * sum(v) / len(conds) / run["steady"], 1)}
        # Attach optional Metal stage split and Pass_Log counts across conditions
        v_ms = [c["pass_stages"][name].get("vertex") for c in run["conditions"].values()
                if isinstance(c.get("pass_stages"), dict) and isinstance(c["pass_stages"].get(name), dict)]
        f_ms = [c["pass_stages"][name].get("fragment") for c in run["conditions"].values()
                if isinstance(c.get("pass_stages"), dict) and isinstance(c["pass_stages"].get(name), dict)]
        v_mean, f_mean = mean(v_ms), mean(f_ms)
        if v_mean is not None:
            row["vertex_ms"] = round(v_mean, 3)
        if f_mean is not None:
            row["fragment_ms"] = round(f_mean, 3)
        st_entries = [c["pass_stats"][name] for c in run["conditions"].values()
                      if isinstance(c.get("pass_stats"), dict) and isinstance(c["pass_stats"].get(name), dict)]
        if st_entries:
            for sk in ("draws", "tris", "dispatches", "pixels"):
                sm = mean([e.get(sk) for e in st_entries])
                if sm is not None:
                    row[sk] = round(sm) if sk == "pixels" else round(sm, 1)
        rows.append(row)
    rows.append({"kind": "cpu", "name": "cpu work", "ms": round(run["cpu"], 3),
                 "share_pct": round(100 * run["cpu"] / run["steady"], 1)})
    rows.sort(key=lambda r: -r["ms"])
    spikes = sorted(run["segments"].items(), key=lambda kv: -(kv[1]["pmax"] - (kv[1]["p50"] or 0)))[:3]
    hitch = []
    for k, v in spikes:
        hr = {"kind": "hitch site", "name": k, "ms": round(v["pmax"], 2),
              "over_p50_ms": round(v["pmax"] - (v["p50"] or 0), 2)}
        if v.get("hitch_cause"):
            hr["cause"] = v["hitch_cause"]
        if v.get("hitch_primary"):
            hr["primary"] = v["hitch_primary"]
        if "hitch_causes_by_rep" in v:
            hr["causes_by_rep"] = v["hitch_causes_by_rep"]
        hitch.append(hr)
    return rows[:n] + hitch


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--target", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--baseline")
    ap.add_argument("--best")
    ap.add_argument("--net-lines", type=int, default=0)
    ap.add_argument("--metrics", action="store_true")
    a = ap.parse_args()
    t = load(a.target)
    cfg, g = t["score"], t["gate"]
    steady_mode = steady_mode_of(cfg)
    run = read_run(a.run, cfg)
    fails, flags, invalid = [], [], None
    is_uncapped = bool(run.get("uncapped"))
    s = {"session": t["session"], "run": os.path.abspath(a.run), "repeats": run["repeats"], "steady_mode": steady_mode,
         "uncapped": is_uncapped, "thermal_per_repeat": run["thermal_per_repeat"]}

    meta = run.get("meta") or {}
    if run["quality"] not in (None, t["quality"]) or meta.get("output") not in (None, t["output"]):
        fails.append(f"the run is {run['quality']} at {meta.get('output')}, the target {t['quality']} at {t['output']}")
    for field in ("creature_town", "keel"):
        val = meta.get(field)
        if isinstance(val, str) and "+dirty" in val:
            flags.append(f"dirty tree: meta.{field} is {val}")
    if run["warnings"]:
        invalid = f"{run['warnings']} unreadable line(s) in the bench output"

    max_thermal = cfg.get("max_thermal", "fair")
    max_thermal_rank = THERMAL_RANK.get(max_thermal, 1)
    thermal_bad, thermal_elevated = [], []
    for tr in run["thermal_per_repeat"]:
        st, en = tr.get("start"), tr.get("end")
        r_st = THERMAL_RANK.get(st)
        r_en = THERMAL_RANK.get(en)
        worst_r = max([r for r in (r_st, r_en) if r is not None], default=-1)
        desc = f"rep-{tr['rep']}: {st or '?'}->{en or '?'}"
        if worst_r > max_thermal_rank:
            thermal_bad.append(desc)
        elif worst_r >= 1:
            thermal_elevated.append(desc)
    if thermal_bad:
        invalid = invalid or f"thermal throttling detected across repeats ({', '.join(thermal_bad)}; max_thermal={max_thermal})"

    if not a.baseline:
        s.update(mode="baseline", raw=100.0, reported=100.0, best=None, would_keep=True)
        steadies = [r["steady"] for r in run["per_repeat"]]
        s["noise_pct"] = round(100 * (max(steadies) - min(steadies)) / 2 / run["steady"], 2) if len(steadies) > 1 and run["steady"] > 0 else None
        s["deadband_pct"] = max(cfg["deadband_pct"], 2 * (s["noise_pct"] or 0))
        s["clock_k"] = None
    else:
        base = load(os.path.join(a.baseline, "score.json"))
        base_run, best = base["record"], load(os.path.join(a.best or a.baseline, "score.json"))
        base_meta = base_run.get("meta") or {}
        base_steady_mode = base.get("steady_mode", "sum")
        if base_steady_mode != steady_mode:
            fails.append(f"vs baseline: score.steady_mode differs (baseline {base_steady_mode!r}, run {steady_mode!r})")
        for field in ("kinds", "creature_town"):
            run_val, base_val = meta.get(field), base_meta.get(field)
            if run_val != base_val:
                fails.append(f"vs baseline: meta.{field} differs (baseline {base_val!r}, run {run_val!r})")
        raw = index(run, base_run, cfg["w_tail"])
        band = base["deadband_pct"]
        tie = abs(raw - best["reported"]) <= band / 100 * best["reported"]
        adds = tie and a.net_lines > 0  # no gain past the noise and more code: not worth keeping
        reported = round(best["reported"] + 0.001, 3) if adds else best["reported"] if tie else round(raw, 3)
        steadies = [r["steady"] for r in run["per_repeat"]]
        cand_noise = round(100 * (max(steadies) - min(steadies)) / 2 / run["steady"], 2) if len(steadies) > 1 and run["steady"] > 0 else None
        s.update(mode="compare", raw=round(raw, 3), best=best["reported"], deadband_pct=band, reported=reported,
                 noise_pct=base.get("noise_pct"), cand_noise_pct=cand_noise, net_lines=a.net_lines)
        s["would_keep"] = False if adds else "tie" if tie else raw < best["reported"]
        spread_limit = max(2 * band, cfg.get("max_repeat_spread_pct", 6.0))
        if cand_noise is not None and cand_noise > spread_limit:
            flags.append(f"repeat spread: candidate steady varied +/-{cand_noise:.2f}% across {run['repeats']} repeats "
                         f"(limit {spread_limit:.1f}%)")
        gate_against(run, base_run, "vs baseline", g, fails, flags, steady_mode=steady_mode)
        if a.best and os.path.abspath(a.best) != os.path.abspath(a.baseline):
            gate_against(run, best["record"], "vs best", g, fails, flags, steady_mode=steady_mode)
        k = clock_factor(run, best["record"])
        s["clock_k"] = round(k, 3) if k else None
        if k and abs(k - 1) * 100 > cfg["clock_pct"]:
            invalid = invalid or (f"the GPU's passes all moved together (median pass ratio {k:.2f}): its clock, or a "
                                  f"whole-frame change such as resolution")

    hz = t.get("display_hz")
    s["headroom"] = round(run["gpu"] / (1000.0 / hz), 2) if hz else None
    if (not is_uncapped and s["headroom"] is not None and cfg.get("gpu_weight", 1) > 0
            and s["headroom"] < cfg["min_headroom"]):
        flags.append(f"saturation: GPU busy is {s['headroom']:.2f}x the display period (under {cfg['min_headroom']}): "
                     f"the clock will drop; re-baseline at a larger output")
    if thermal_elevated:
        flags.insert(0, f"thermal state elevated ({', '.join(thermal_elevated)})")
    s.update(valid=invalid is None, invalid_reason=invalid, gates={"fails": fails, "flags": flags},
             parts={k: round(run[k], 3) if run[k] is not None else None
                    for k in ("steady", "gpu", "cpu", "p50", "p99", "pmax", "pmax_first", "tail", "hitches")},
             hotspots=hotspots(run), record=run)
    with open(os.path.join(a.run, "score.json"), "w") as f:
        json.dump(s, f, indent=1)

    p = s["parts"]
    if a.metrics and s["valid"]:
        print(f"METRIC score={s['reported']}")
        print(f"METRIC raw_score={s['raw']}")
        for k in ("steady", "gpu", "cpu", "p50", "p99", "pmax", "pmax_first"):
            print(f"METRIC {k}_ms={p[k]}")
        if p["hitches"] is not None:
            print(f"METRIC hitches_per_10k={round(p['hitches'], 2)}")
        print(f"METRIC gate_fails={len(fails)}")
    for h in s["hotspots"][:3]:  # the digest is 10 lines at most: run_experiment shows the agent no more
        if "share_pct" in h:
            extra = f" ({h['share_pct']}% of steady)"
        else:
            cause_tag = f", cause: {h['cause']}" if h.get("cause") else ""
            extra = f" (+{h['over_p50_ms']} ms over its p50{cause_tag})"
        print(f"hotspot  {h['kind']:10} {h['name']:28} {h['ms']:7.2f} ms{extra}")
    if s["valid"]:
        for line in flags[:2]:
            print(f"FLAG  {line}")
        for line in fails[:3]:
            print(f"GATE  {line}")
    else:
        print(f"MEASUREMENT_INVALID: {invalid}. The tree is untouched: wait for a quiet machine and run it again.")
    steady_expr = f"max(gpu {p['gpu']}, cpu {p['cpu']})" if steady_mode == "max" else f"gpu {p['gpu']} + cpu {p['cpu']}"
    worst_hitch_cause = next((h["cause"] for h in s["hotspots"] if h["kind"] == "hitch site" and h.get("cause")), None)
    hitch_str = f"{p['hitches']} [worst: {worst_hitch_cause}]" if worst_hitch_cause else f"{p['hitches']}"
    print(f"parts  steady {p['steady']} ({steady_expr})  p99 {p['p99']}  pmax {p['pmax']}  "
          f"hitches/10k {hitch_str}  clock_k {s['clock_k']}  headroom {s['headroom']}")
    verdict = "baseline" if s["mode"] == "baseline" else (
        "tie (within the deadband, no code added: keep_on_tie keeps it)" if s["would_keep"] == "tie" else
        "better" if s["would_keep"] else
        "within the deadband and adds code: not kept" if s.get("net_lines", 0) > 0 and s["raw"] <= s["best"] * (1 + s["deadband_pct"] / 100) else "worse")
    print(f"SCORE {s['reported']} (raw {s['raw']}, best {s['best']}, deadband {s['deadband_pct']}%): {verdict}; "
          f"{len(fails)} gate fail(s), {len(flags)} flag(s); detail: {os.path.join(a.run, 'score.json')}")


if __name__ == "__main__":
    main()
