#!/usr/bin/env python3
"""Unit tests for perf_score.py metadata validation, +dirty flagging, and CLI contract."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PERF_SCORE = os.path.join(HERE, "perf_score.py")


def make_target(path):
    target = {
        "session": "test-session",
        "quality": "Ultra",
        "output": "1920x1080",
        "display_hz": 60,
        "score": {
            "w_tail": 0.3,
            "gpu_weight": 1.0,
            "wait_phases": ["gpu_wait"],
            "budget_ms": 16.67,
            "deadband_pct": 1.5,
            "clock_pct": 5.0,
            "min_headroom": 0.5,
        },
        "gate": {
            "condition_pct": 5.0,
            "condition_ms": 0.5,
            "segment_pct": 5.0,
            "segment_ms": 0.5,
            "pmax_pct": 15.0,
            "pmax_ms": 2.0,
            "hitch_add_per_10k": 5.0,
            "hitch_pct": 10.0,
            "counts_pct": 5.0,
            "counts_fail": ["draws"],
            "counts_flag": ["tris"],
            "pass_pct": 10.0,
            "pass_ms": 0.5,
            "pass_mode": "flag",
        },
    }
    with open(path, "w") as f:
        json.dump(target, f)


def make_run(run_dir, *, gpu_ms=10.0, cpu_ms=4.0, p50=12.0, p99=14.0, pmax=15.0, meta=None, quality="Ultra"):
    os.makedirs(os.path.join(run_dir, "rep-1"), exist_ok=True)
    os.makedirs(os.path.join(run_dir, "rep-2"), exist_ok=True)
    run_meta = {"output": "1920x1080"}
    if meta:
        run_meta.update(meta)
    passes = {f"pass_{i}": gpu_ms / 10.0 for i in range(10)}
    summary = {
        "quality": quality,
        "meta": run_meta,
        "warnings": [],
        "conditions": {
            "clear": {
                "gpu_busy_ms": gpu_ms,
                "cpu_frame_ms": cpu_ms,
                "p50": p50,
                "p99": p99,
                "max": pmax,
                "passes": passes,
                "top_phases": [],
            }
        },
        "segments": {
            "clear/plaza": {
                "cond": "clear",
                "gpu_busy_ms": gpu_ms,
                "cpu_frame_ms": cpu_ms,
                "p50": p50,
                "max": pmax,
                "top_phases": [],
                "counts": {"draws": 100, "tris": 50000},
            }
        },
    }
    for rep in ("rep-1", "rep-2"):
        with open(os.path.join(run_dir, rep, "summary.json"), "w") as f:
            json.dump(summary, f)


class TestPerfScore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.target = os.path.join(self.tmp.name, "target.json")
        make_target(self.target)

    def tearDown(self):
        self.tmp.cleanup()

    def run_score(self, run_dir, baseline=None, best=None, net_lines=0, metrics=False):
        cmd = [sys.executable, PERF_SCORE, "--target", self.target, "--run", run_dir, "--net-lines", str(net_lines)]
        if baseline:
            cmd += ["--baseline", baseline]
        if best:
            cmd += ["--best", best]
        if metrics:
            cmd.append("--metrics")
        proc = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, f"stderr: {proc.stderr}\nstdout: {proc.stdout}")
        with open(os.path.join(run_dir, "score.json")) as f:
            score = json.load(f)
        digest_lines = [line for line in proc.stdout.splitlines() if not line.startswith("METRIC ")]
        self.assertLessEqual(len(digest_lines), 10, f"digest exceeded 10 lines:\n{proc.stdout}")
        return score, proc.stdout

    def test_baseline_mode_clean(self):
        base_dir = os.path.join(self.tmp.name, "base")
        make_run(base_dir, meta={"kinds": ["gpu", "cpu"], "creature_town": "abc123", "keel": "def456"})
        score, out = self.run_score(base_dir)
        self.assertEqual(score["mode"], "baseline")
        self.assertEqual(score["raw"], 100.0)
        self.assertEqual(score["reported"], 100.0)
        self.assertTrue(score["valid"])
        self.assertTrue(score["would_keep"])
        self.assertEqual(score["gates"]["fails"], [])
        self.assertEqual(score["gates"]["flags"], [])
        for key in ("session", "run", "repeats", "mode", "raw", "reported", "best", "would_keep",
                    "noise_pct", "deadband_pct", "clock_k", "headroom", "valid", "invalid_reason",
                    "gates", "parts", "hotspots", "record"):
            self.assertIn(key, score)
        self.assertIn("SCORE 100.0", out)

    def test_clean_compare_legacy_missing_metadata(self):
        """Legacy synthetic tests omitting kinds and creature_town on both sides must not spuriously fail."""
        base_dir = os.path.join(self.tmp.name, "base")
        cand_dir = os.path.join(self.tmp.name, "cand")
        make_run(base_dir, gpu_ms=10.0)
        make_run(cand_dir, gpu_ms=9.0, cpu_ms=3.5, p99=13.0, pmax=14.0)
        # Keep passes mostly unchanged except one pass so clock_k stays near 1.0
        for rep in ("rep-1", "rep-2"):
            p = os.path.join(cand_dir, rep, "summary.json")
            with open(p) as f:
                s = json.load(f)
            s["conditions"]["clear"]["passes"] = {f"pass_{i}": 1.0 for i in range(10)}
            s["conditions"]["clear"]["passes"]["pass_0"] = 0.2
            with open(p, "w") as f:
                json.dump(s, f)
        self.run_score(base_dir)
        score, _ = self.run_score(cand_dir, baseline=base_dir)
        self.assertEqual(score["mode"], "compare")
        self.assertTrue(score["valid"])
        self.assertTrue(score["would_keep"])
        self.assertEqual(score["gates"]["fails"], [])
        self.assertEqual(score["gates"]["flags"], [])

    def test_matching_metadata_no_fail(self):
        base_dir = os.path.join(self.tmp.name, "base")
        cand_dir = os.path.join(self.tmp.name, "cand")
        meta = {"kinds": ["island", "town"], "creature_town": "ct-sha-1", "keel": "keel-sha-1"}
        make_run(base_dir, meta=meta)
        make_run(cand_dir, meta=meta)
        self.run_score(base_dir)
        score, _ = self.run_score(cand_dir, baseline=base_dir)
        self.assertTrue(score["valid"])
        self.assertEqual(score["gates"]["fails"], [])
        self.assertEqual(score["gates"]["flags"], [])

    def test_mismatched_kinds_fails(self):
        cases = [
            ("both_present_different", {"kinds": ["a", "b"]}, {"kinds": ["a", "c"]}),
            ("baseline_present_run_missing", {"kinds": ["a", "b"]}, {}),
            ("baseline_missing_run_present", {}, {"kinds": ["a", "b"]}),
        ]
        for name, base_meta, cand_meta in cases:
            with self.subTest(name):
                base_dir = os.path.join(self.tmp.name, f"base_{name}")
                cand_dir = os.path.join(self.tmp.name, f"cand_{name}")
                make_run(base_dir, meta=base_meta)
                make_run(cand_dir, meta=cand_meta)
                self.run_score(base_dir)
                score, out = self.run_score(cand_dir, baseline=base_dir)
                self.assertTrue(score["valid"])
                self.assertTrue(
                    any("meta.kinds" in msg for msg in score["gates"]["fails"]),
                    f"expected meta.kinds fail, got {score['gates']['fails']}",
                )
                self.assertIn("GATE  ", out)

    def test_mismatched_creature_town_fails(self):
        cases = [
            ("both_present_different", {"creature_town": "sha1"}, {"creature_town": "sha2"}),
            ("baseline_present_run_missing", {"creature_town": "sha1"}, {}),
            ("baseline_missing_run_present", {}, {"creature_town": "sha1"}),
        ]
        for name, base_meta, cand_meta in cases:
            with self.subTest(name):
                base_dir = os.path.join(self.tmp.name, f"base_ct_{name}")
                cand_dir = os.path.join(self.tmp.name, f"cand_ct_{name}")
                make_run(base_dir, meta=base_meta)
                make_run(cand_dir, meta=cand_meta)
                self.run_score(base_dir)
                score, out = self.run_score(cand_dir, baseline=base_dir)
                self.assertTrue(score["valid"])
                self.assertTrue(
                    any("meta.creature_town" in msg for msg in score["gates"]["fails"]),
                    f"expected meta.creature_town fail, got {score['gates']['fails']}",
                )
                self.assertIn("GATE  ", out)

    def test_dirty_flag_baseline_and_compare(self):
        # Baseline with dirty creature_town
        base_ct = os.path.join(self.tmp.name, "base_dirty_ct")
        make_run(base_ct, meta={"creature_town": "abc123+dirty", "keel": "def456"})
        score, out = self.run_score(base_ct)
        self.assertEqual(score["gates"]["fails"], [])
        self.assertTrue(any("creature_town" in f and "+dirty" in f for f in score["gates"]["flags"]))
        self.assertIn("FLAG  ", out)

        # Baseline with dirty keel
        base_keel = os.path.join(self.tmp.name, "base_dirty_keel")
        make_run(base_keel, meta={"creature_town": "abc123", "keel": "def456+dirty"})
        score, _ = self.run_score(base_keel)
        self.assertEqual(score["gates"]["fails"], [])
        self.assertTrue(any("keel" in f and "+dirty" in f for f in score["gates"]["flags"]))

        # Compare mode with clean baseline and dirty keel -> flag, no fail
        clean_base = os.path.join(self.tmp.name, "clean_base")
        dirty_keel_cand = os.path.join(self.tmp.name, "dirty_keel_cand")
        make_run(clean_base, meta={"kinds": ["a"], "creature_town": "ct1", "keel": "k1"})
        make_run(dirty_keel_cand, meta={"kinds": ["a"], "creature_town": "ct1", "keel": "k2+dirty"})
        self.run_score(clean_base)
        score, _ = self.run_score(dirty_keel_cand, baseline=clean_base)
        self.assertEqual(score["gates"]["fails"], [])
        self.assertTrue(any("keel" in f and "+dirty" in f for f in score["gates"]["flags"]))

        # Compare mode with clean baseline and dirty creature_town -> BOTH flag and fail
        dirty_ct_cand = os.path.join(self.tmp.name, "dirty_ct_cand")
        make_run(dirty_ct_cand, meta={"kinds": ["a"], "creature_town": "ct1+dirty", "keel": "k2+dirty"})
        score, _ = self.run_score(dirty_ct_cand, baseline=clean_base)
        self.assertTrue(any("meta.creature_town" in f for f in score["gates"]["fails"]))
        self.assertTrue(any("creature_town" in f and "+dirty" in f for f in score["gates"]["flags"]))
        self.assertTrue(any("keel" in f and "+dirty" in f for f in score["gates"]["flags"]))

    def test_steady_mode_max_ignores_clpc_downclock_and_guards_headroom(self):
        with open(self.target) as f:
            t = json.load(f)
        t["score"]["steady_mode"] = "max"
        t["gate"]["cpu_headroom_ratio"] = 0.75
        with open(self.target, "w") as f:
            json.dump(t, f)

        base_dir = os.path.join(self.tmp.name, "max_base")
        make_run(base_dir, gpu_ms=12.0, cpu_ms=2.4, p50=13.0, p99=16.0, pmax=18.0)
        b_score, b_out = self.run_score(base_dir)
        self.assertEqual(b_score["steady_mode"], "max")
        self.assertEqual(b_score["parts"]["steady"], 12.0)
        self.assertIn("max(gpu 12.0, cpu 2.4)", b_out)

        # Case 1: Faster GPU + CLPC P-core downclock (cpu 2.4 -> 4.3 ms, ratio 0.39 < 0.75) -> 0 fails, CLPC flag, better score
        clpc_dir = os.path.join(self.tmp.name, "max_clpc")
        make_run(clpc_dir, gpu_ms=11.0, cpu_ms=4.3, p50=10.0, p99=14.0, pmax=16.0)
        for rep in ("rep-1", "rep-2"):
            p = os.path.join(clpc_dir, rep, "summary.json")
            with open(p) as f:
                s = json.load(f)
            s["conditions"]["clear"]["passes"] = {f"pass_{i}": 1.2 for i in range(10)}
            s["conditions"]["clear"]["passes"]["pass_0"] = 0.2
            with open(p, "w") as f:
                json.dump(s, f)
        c_score, _ = self.run_score(clpc_dir, baseline=base_dir)
        self.assertTrue(c_score["valid"])
        self.assertTrue(c_score["would_keep"])
        self.assertEqual(c_score["parts"]["steady"], 11.0)
        self.assertEqual(c_score["gates"]["fails"], [])
        self.assertTrue(any("CLPC" in fl for fl in c_score["gates"]["flags"]), c_score["gates"]["flags"])

        # Case 2: Massive CPU regression eating headroom (cpu 2.4 -> 9.0 ms under gpu 11.0 ms, ratio 0.82 > 0.75) -> FAIL
        headroom_dir = os.path.join(self.tmp.name, "max_headroom")
        make_run(headroom_dir, gpu_ms=11.0, cpu_ms=9.0, p50=11.0, p99=14.0, pmax=16.0)
        for rep in ("rep-1", "rep-2"):
            p = os.path.join(headroom_dir, rep, "summary.json")
            with open(p) as f:
                s = json.load(f)
            s["conditions"]["clear"]["passes"] = {f"pass_{i}": 1.2 for i in range(10)}
            s["conditions"]["clear"]["passes"]["pass_0"] = 0.2
            with open(p, "w") as f:
                json.dump(s, f)
        h_score, _ = self.run_score(headroom_dir, baseline=base_dir)
        self.assertTrue(any("cpu headroom" in f for f in h_score["gates"]["fails"]), h_score["gates"]["fails"])

        # Case 3: CPU-bound bottleneck (cpu 13.5 > gpu 11.0) -> steady rises to 13.5 and fails steady gate
        cpu_bound_dir = os.path.join(self.tmp.name, "max_cpu_bound")
        make_run(cpu_bound_dir, gpu_ms=11.0, cpu_ms=13.5, p50=13.5, p99=15.0, pmax=17.0)
        for rep in ("rep-1", "rep-2"):
            p = os.path.join(cpu_bound_dir, rep, "summary.json")
            with open(p) as f:
                s = json.load(f)
            s["conditions"]["clear"]["passes"] = {f"pass_{i}": 1.2 for i in range(10)}
            s["conditions"]["clear"]["passes"]["pass_0"] = 0.2
            with open(p, "w") as f:
                json.dump(s, f)
        cb_score, _ = self.run_score(cpu_bound_dir, baseline=base_dir)
        self.assertEqual(cb_score["parts"]["steady"], 13.5)
        self.assertTrue(any("steady 12.00 -> 13.50" in f for f in cb_score["gates"]["fails"]), cb_score["gates"]["fails"])

    def test_steady_mode_mismatch_fails(self):
        base_dir = os.path.join(self.tmp.name, "sum_base")
        make_run(base_dir, gpu_ms=10.0, cpu_ms=4.0)
        self.run_score(base_dir)  # baseline uses default steady_mode='sum'

        with open(self.target) as f:
            t = json.load(f)
        t["score"]["steady_mode"] = "max"
        with open(self.target, "w") as f:
            json.dump(t, f)

        cand_dir = os.path.join(self.tmp.name, "max_cand")
        make_run(cand_dir, gpu_ms=10.0, cpu_ms=4.0)
        score, _ = self.run_score(cand_dir, baseline=base_dir)
        self.assertTrue(any("score.steady_mode" in f for f in score["gates"]["fails"]), score["gates"]["fails"])

    def test_thermal_invalidation_checks_all_repeats(self):
        # rep-1 nominal, rep-2 hits serious -> MUST invalidate (checks all repeats, not just rep-1)
        run_dir = os.path.join(self.tmp.name, "therm_serious")
        make_run(run_dir, meta={"thermal_start": "nominal", "thermal_end": "nominal"})
        p2 = os.path.join(run_dir, "rep-2", "summary.json")
        with open(p2) as f:
            s2 = json.load(f)
        s2["meta"]["thermal_start"] = "nominal"
        s2["meta"]["thermal_end"] = "serious"
        with open(p2, "w") as f:
            json.dump(s2, f)

        score, out = self.run_score(run_dir, metrics=True)
        self.assertFalse(score["valid"])
        self.assertIn("thermal", score["invalid_reason"])
        self.assertIn("rep-2", score["invalid_reason"])
        self.assertEqual(len(score["thermal_per_repeat"]), 2)
        self.assertEqual(score["thermal_per_repeat"][1]["end"], "serious")
        self.assertIn("MEASUREMENT_INVALID", out)
        self.assertNotIn("METRIC ", out)

        # Custom max_thermal='nominal' invalidates on fair
        with open(self.target) as f:
            t = json.load(f)
        t["score"]["max_thermal"] = "nominal"
        with open(self.target, "w") as f:
            json.dump(t, f)
        fair_dir = os.path.join(self.tmp.name, "therm_fair_strict")
        make_run(fair_dir, meta={"thermal_start": "nominal", "thermal_end": "fair"})
        f_score, _ = self.run_score(fair_dir)
        self.assertFalse(f_score["valid"])
        self.assertIn("max_thermal=nominal", f_score["invalid_reason"])

    def test_thermal_fair_flag_prioritized_first(self):
        # Multiple other flags present + nominal->fair on rep-2: thermal flag MUST be flags[0]
        run_dir = os.path.join(self.tmp.name, "therm_fair_prio")
        make_run(run_dir, gpu_ms=2.0, meta={"creature_town": "ct+dirty", "keel": "k+dirty",
                                            "thermal_start": "nominal", "thermal_end": "nominal"})
        p2 = os.path.join(run_dir, "rep-2", "summary.json")
        with open(p2) as f:
            s2 = json.load(f)
        s2["meta"]["thermal_start"] = "nominal"
        s2["meta"]["thermal_end"] = "fair"
        with open(p2, "w") as f:
            json.dump(s2, f)

        score, out = self.run_score(run_dir)
        self.assertTrue(score["valid"])
        self.assertGreaterEqual(len(score["gates"]["flags"]), 3)
        self.assertIn("thermal", score["gates"]["flags"][0])
        self.assertIn("rep-2", score["gates"]["flags"][0])
        flag_lines = [line for line in out.splitlines() if line.startswith("FLAG  ")]
        self.assertEqual(len(flag_lines), 2)
        self.assertIn("thermal", flag_lines[0])

    def test_cand_noise_pct_compare_flag_never_invalidates(self):
        base_dir = os.path.join(self.tmp.name, "spread_base")
        cand_dir = os.path.join(self.tmp.name, "spread_cand")
        make_run(base_dir, gpu_ms=10.0, cpu_ms=4.0)
        make_run(cand_dir, gpu_ms=10.0, cpu_ms=4.0)
        # Rep-1 steady = 12.0, Rep-2 steady = 16.0 -> mean 14.0, half-range = 2.0 -> 14.29% (> 6.0%)
        for rep, gpu_v in (("rep-1", 8.0), ("rep-2", 12.0)):
            p = os.path.join(cand_dir, rep, "summary.json")
            with open(p) as f:
                s = json.load(f)
            s["conditions"]["clear"]["gpu_busy_ms"] = gpu_v
            s["segments"]["clear/plaza"]["gpu_busy_ms"] = gpu_v
            # Keep passes matching baseline so clock_k stays 1.0
            s["conditions"]["clear"]["passes"] = {f"pass_{i}": 1.0 for i in range(10)}
            with open(p, "w") as f:
                json.dump(s, f)
        self.run_score(base_dir)
        score, out = self.run_score(cand_dir, baseline=base_dir)
        self.assertTrue(score["valid"])  # MUST NEVER hard-invalidate
        self.assertIsNotNone(score["cand_noise_pct"])
        self.assertGreater(score["cand_noise_pct"], 6.0)
        self.assertTrue(any("repeat spread" in fl for fl in score["gates"]["flags"]), score["gates"]["flags"])
        self.assertIn("FLAG  ", out)

    def test_uncapped_suppresses_vsync_headroom_flag(self):
        # Display-paced with gpu=2.0 ms at 60 Hz (headroom=0.12 < 0.5) -> saturation flag
        capped_dir = os.path.join(self.tmp.name, "capped_low_gpu")
        make_run(capped_dir, gpu_ms=2.0, cpu_ms=2.0)
        c_score, _ = self.run_score(capped_dir)
        self.assertFalse(c_score["uncapped"])
        self.assertEqual(c_score["headroom"], 0.12)
        self.assertTrue(any("saturation" in fl for fl in c_score["gates"]["flags"]))

        # Uncapped via top-level summary.uncapped == True -> NO saturation flag, numeric headroom preserved
        uncap1 = os.path.join(self.tmp.name, "uncapped_flag")
        make_run(uncap1, gpu_ms=2.0, cpu_ms=2.0)
        for rep in ("rep-1", "rep-2"):
            p = os.path.join(uncap1, rep, "summary.json")
            with open(p) as f:
                s = json.load(f)
            s["uncapped"] = True
            with open(p, "w") as f:
                json.dump(s, f)
        u1_score, _ = self.run_score(uncap1)
        self.assertTrue(u1_score["uncapped"])
        self.assertEqual(u1_score["headroom"], 0.12)
        self.assertFalse(any("saturation" in fl for fl in u1_score["gates"]["flags"]))

        # Uncapped via meta.kinds containing ':uncapped' -> NO saturation flag
        uncap2 = os.path.join(self.tmp.name, "uncapped_kinds")
        make_run(uncap2, gpu_ms=2.0, cpu_ms=2.0, meta={"kinds": "slice_tour:Ultra:day_clear:uncapped"})
        u2_score, _ = self.run_score(uncap2)
        self.assertTrue(u2_score["uncapped"])
        self.assertFalse(any("saturation" in fl for fl in u2_score["gates"]["flags"]))

    def test_hitch_attribution_reproducible_vs_unstable_and_probe(self):
        # Reproducible across 2 repeats
        repro_dir = os.path.join(self.tmp.name, "hitch_repro")
        make_run(repro_dir, p50=12.0, pmax=34.2)
        for rep, max_ms, excess in (("rep-1", 34.2, 41.8), ("rep-2", 31.0, 38.0)):
            p = os.path.join(repro_dir, rep, "summary.json")
            with open(p) as f:
                s = json.load(f)
            s["segments"]["clear/plaza"]["hitches"] = {
                "budget_ms": 16.667, "frames": 420, "over_budget": 5,
                "causes": {
                    "stream_chunk": {"count": 3, "max_ms": max_ms, "sum_excess_ms": excess},
                    "pso_compile": {"count": 2, "max_ms": 22.1, "sum_excess_ms": 10.9},
                },
                "worst": [{"prof_frame": 100, "raw_gap_ms": max_ms, "cause": "stream_chunk", "primary": "chunk spawn"}],
            }
            with open(p, "w") as f:
                json.dump(s, f)
        r_score, r_out = self.run_score(repro_dir)
        seg = r_score["record"]["segments"]["clear/plaza"]
        self.assertEqual(seg["hitch_cause"], "stream_chunk")
        self.assertEqual(seg["hitch_primary"], "chunk spawn")
        self.assertEqual(seg["hitch_causes_by_rep"], ["stream_chunk", "stream_chunk"])
        self.assertEqual(seg["hitch_causes"]["stream_chunk"]["max_ms"], 31.0)
        hitch_hs = [h for h in r_score["hotspots"] if h["kind"] == "hitch site"]
        self.assertEqual(hitch_hs[0]["cause"], "stream_chunk")
        self.assertEqual(hitch_hs[0]["primary"], "chunk spawn")
        self.assertIn("[worst: stream_chunk]", r_out)

        # Unstable when repeats disagree
        unst_dir = os.path.join(self.tmp.name, "hitch_unstable")
        make_run(unst_dir, p50=12.0, pmax=30.0)
        for rep, cause in (("rep-1", "stream_chunk"), ("rep-2", "pso_compile")):
            p = os.path.join(unst_dir, rep, "summary.json")
            with open(p) as f:
                s = json.load(f)
            s["segments"]["clear/plaza"]["hitches"] = {
                "budget_ms": 16.667, "frames": 420, "over_budget": 1,
                "causes": {cause: {"count": 1, "max_ms": 30.0, "sum_excess_ms": 13.3}},
                "worst": [{"prof_frame": 50, "raw_gap_ms": 30.0, "cause": cause, "primary": cause}],
            }
            with open(p, "w") as f:
                json.dump(s, f)
        u_score, u_out = self.run_score(unst_dir)
        self.assertEqual(u_score["record"]["segments"]["clear/plaza"]["hitch_cause"], "unstable")
        self.assertEqual(u_score["record"]["segments"]["clear/plaza"]["hitch_causes_by_rep"],
                         ["stream_chunk", "pso_compile"])
        self.assertIn("[worst: unstable]", u_out)

        # Single repeat (--probe): uses that repeat's cause directly
        probe_dir = os.path.join(self.tmp.name, "hitch_probe")
        make_run(probe_dir, p50=12.0, pmax=28.0)
        os.remove(os.path.join(probe_dir, "rep-2", "summary.json"))
        p1 = os.path.join(probe_dir, "rep-1", "summary.json")
        with open(p1) as f:
            s1 = json.load(f)
        s1["segments"]["clear/plaza"]["hitches"] = {
            "budget_ms": 16.667, "frames": 200, "over_budget": 1,
            "causes": {"gpu_alloc": {"count": 1, "max_ms": 28.0, "sum_excess_ms": 11.3}},
            "worst": [{"prof_frame": 10, "raw_gap_ms": 28.0, "cause": "gpu_alloc", "primary": "r.prepare"}],
        }
        with open(p1, "w") as f:
            json.dump(s1, f)
        p_score, _ = self.run_score(probe_dir)
        self.assertEqual(p_score["record"]["segments"]["clear/plaza"]["hitch_cause"], "gpu_alloc")
        self.assertEqual(p_score["record"]["segments"]["clear/plaza"]["hitch_primary"], "r.prepare")

    def test_pass_stages_and_pass_stats_folding_and_hotspots(self):
        run_dir = os.path.join(self.tmp.name, "stages_stats")
        make_run(run_dir, gpu_ms=10.0, cpu_ms=4.0)
        for rep, v_ms, f_ms, draws in (("rep-1", 0.8, 3.2, 40.0), ("rep-2", 1.0, 3.6, 44.0)):
            p = os.path.join(run_dir, rep, "summary.json")
            with open(p) as f:
                s = json.load(f)
            s["conditions"]["clear"]["passes"]["pass_0"] = 4.2
            s["conditions"]["clear"]["pass_stages"] = {"pass_0": {"vertex": v_ms, "fragment": f_ms}}
            s["conditions"]["clear"]["pass_stats"] = {
                "pass_0": {
                    "draws": draws, "pipelines": 6.0, "instances": 1200.0, "tris": 45000.0,
                    "dispatches": 0.0, "workgroups": 0.0, "pixels": 3686400, "size": [2560, 1440], "compute": False,
                }
            }
            s["segments"]["clear/plaza"]["pass_stages"] = {"pass_0": {"vertex": v_ms, "fragment": f_ms}}
            s["segments"]["clear/plaza"]["pass_stats"] = s["conditions"]["clear"]["pass_stats"]
            with open(p, "w") as f:
                json.dump(s, f)
        score, _ = self.run_score(run_dir)
        c_st = score["record"]["conditions"]["clear"]["pass_stages"]["pass_0"]
        self.assertEqual(c_st, {"vertex": 0.9, "fragment": 3.4})
        c_ps = score["record"]["conditions"]["clear"]["pass_stats"]["pass_0"]
        self.assertEqual(c_ps["draws"], 42.0)
        self.assertEqual(c_ps["pixels"], 3686400)
        self.assertFalse(c_ps["compute"])
        hs0 = next(h for h in score["hotspots"] if h["name"] == "pass_0")
        self.assertEqual(hs0["vertex_ms"], 0.9)
        self.assertEqual(hs0["fragment_ms"], 3.4)
        self.assertEqual(hs0["draws"], 42.0)
        self.assertEqual(hs0["tris"], 45000.0)
        self.assertEqual(hs0["pixels"], 3686400)

    def test_digest_strict_10_line_invariant_under_max_flags_and_fails(self):
        base_dir = os.path.join(self.tmp.name, "max_base_10")
        cand_dir = os.path.join(self.tmp.name, "max_cand_10")
        make_run(base_dir, gpu_ms=10.0, cpu_ms=4.0, meta={"kinds": "k1", "creature_town": "ct1"})
        make_run(cand_dir, gpu_ms=13.0, cpu_ms=6.0, pmax=35.0,
                 meta={"kinds": "k2", "creature_town": "ct2+dirty", "keel": "k+dirty",
                       "thermal_start": "nominal", "thermal_end": "fair"})
        for rep, gpu_v in (("rep-1", 10.0), ("rep-2", 16.0)):
            p = os.path.join(cand_dir, rep, "summary.json")
            with open(p) as f:
                s = json.load(f)
            s["conditions"]["clear"]["gpu_busy_ms"] = gpu_v
            s["conditions"]["clear"]["passes"] = {f"pass_{i}": 1.0 for i in range(10)}
            s["conditions"]["clear"]["passes"]["pass_0"] = 3.0
            s["segments"]["clear/plaza"]["counts"]["draws"] = 500
            s["segments"]["clear/plaza"]["hitches"] = {
                "budget_ms": 16.67, "frames": 300, "over_budget": 4,
                "causes": {"stream_chunk": {"count": 4, "max_ms": 35.0, "sum_excess_ms": 50.0}},
                "worst": [{"prof_frame": 1, "raw_gap_ms": 35.0, "cause": "stream_chunk", "primary": "chunk spawn"}],
            }
            with open(p, "w") as f:
                json.dump(s, f)
        self.run_score(base_dir)
        score, out = self.run_score(cand_dir, baseline=base_dir, metrics=True)
        self.assertTrue(score["valid"])
        self.assertGreaterEqual(len(score["gates"]["flags"]), 4)
        self.assertGreaterEqual(len(score["gates"]["fails"]), 4)
        digest = [l for l in out.splitlines() if not l.startswith("METRIC ")]
        metrics = [l for l in out.splitlines() if l.startswith("METRIC ")]
        self.assertEqual(len(digest), 10, f"expected capped 10-line digest:\n{out}")
        self.assertGreater(len(metrics), 0)
        self.assertIn("[worst: stream_chunk]", out)


if __name__ == "__main__":
    unittest.main()
