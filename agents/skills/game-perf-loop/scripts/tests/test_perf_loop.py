#!/usr/bin/env python3
"""Fast (<4s) contract tests pinning every guardrail & edge case in game-perf-loop."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run_cmd(cmd, cwd=None, env=None):
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)


def make_git_repo(path):
    os.makedirs(path, exist_ok=True)
    run_cmd(["git", "init", "-q"], cwd=path)
    run_cmd(["git", "config", "user.email", "test@example.com"], cwd=path)
    run_cmd(["git", "config", "user.name", "Test"], cwd=path)
    with open(os.path.join(path, "main.odin"), "w") as f:
        f.write("package main\nmain :: proc() {}\n")
    os.makedirs(os.path.join(path, "bench"), exist_ok=True)
    with open(os.path.join(path, "bench", "tunables.json"), "w") as f:
        f.write('{"lod": 1}\n')
    run_cmd(["git", "add", "-A"], cwd=path)
    run_cmd(["git", "commit", "-q", "-m", "init"], cwd=path)
    return run_cmd(["git", "rev-parse", "HEAD"], cwd=path).stdout.strip()


def write_summary(rep_dir, gpu, cpu, p50, p99, pmax, passes, rss_mb=500.0, vram_mb=300.0, boot_ms=1000.0, thermal="nominal", include_gpu=True, extra_conds=None):
    os.makedirs(rep_dir, exist_ok=True)
    meta = {
        "output": "2560x1440",
        "kinds": "slice_tour:Ultra:day_clear:uncapped",
        "thermal_start": thermal,
        "thermal_end": thermal,
    }
    if rss_mb is not None:
        meta["rss_mb"] = rss_mb
    if vram_mb is not None:
        meta["vram_mb"] = vram_mb
    if boot_ms is not None:
        meta["boot_ms"] = boot_ms
    cond_row = {
        "cpu_frame_ms": cpu + 1.0,
        "top_phases": [["gpu wait", 1.0]],
        "p50": p50,
        "p99": p99,
        "max": pmax,
        "passes": passes,
    }
    seg_row = {
        "cond": "day_clear",
        "cpu_frame_ms": cpu + 1.0,
        "top_phases": [["gpu wait", 1.0]],
        "p50": p50,
        "max": pmax,
        "counts": {"draws": 400, "grass_blades": 100000},
    }
    if include_gpu:
        cond_row["gpu_busy_ms"] = gpu
        seg_row["gpu_busy_ms"] = gpu
    conds = {"day_clear": cond_row}
    if extra_conds:
        conds.update(extra_conds)
    sm = {
        "quality": "Ultra",
        "uncapped": True,
        "meta": meta,
        "conditions": conds,
        "segments": {"day_clear/village": seg_row},
    }
    with open(os.path.join(rep_dir, "summary.json"), "w") as f:
        json.dump(sm, f)


class TargetTests(unittest.TestCase):
    def test_auto_discovers_repo_profile_and_validates_companion_and_conditions(self):
        with tempfile.TemporaryDirectory() as td:
            repo = os.path.join(td, "mygame")
            keel = os.path.join(td, "keel")
            wt = os.path.join(td, "mygame-wt")
            sess = os.path.join(td, "sess")
            os.makedirs(os.path.join(repo, "bench"))
            os.makedirs(keel)
            os.makedirs(wt)
            os.makedirs(sess)
            tpl_path = os.path.join(os.path.dirname(SCRIPTS), "config", "profiles", "keel-game-template.json")
            with open(tpl_path) as f:
                tpl = json.load(f)
            with open(os.path.join(repo, "bench", "perf-profile.json"), "w") as f:
                json.dump(tpl, f)

            # Fails closed when companion is unresolved
            p_miss = run_cmd([
                sys.executable, os.path.join(SCRIPTS, "target.py"), "resolve",
                "--repo", repo, "--worktree", wt, "--session", "s1", "--session-dir", sess,
            ])
            self.assertEqual(p_miss.returncode, 2)

            # Succeeds with --companion and accepts template snow condition
            p = run_cmd([
                sys.executable, os.path.join(SCRIPTS, "target.py"), "resolve",
                "--repo", repo, "--worktree", wt, "--companion", keel,
                "--session", "s1", "--session-dir", sess,
                "--conditions", "day_clear,day_snow", "--rounds", "5", "--max-lanes", "3",
            ])
            self.assertEqual(p.returncode, 0, p.stderr)
            out = json.loads(p.stdout)
            self.assertEqual(out["conditions"], ["day_clear", "day_snow"])
            self.assertEqual(out["rounds"], 5)
            self.assertEqual(out["max_lanes"], 3)

            # Built-in creature-town profile rejects unsupported day_snow until bench.lua adds it
            p_ct = run_cmd([
                sys.executable, os.path.join(SCRIPTS, "target.py"), "resolve",
                "--profile", "creature-town-game", "--repo", repo, "--worktree", wt, "--companion", keel,
                "--session", "s1", "--session-dir", sess, "--conditions", "day_clear,day_snow",
            ])
            self.assertEqual(p_ct.returncode, 2)


class AnticheatAndLockTests(unittest.TestCase):
    def test_anticheat_and_missing_gate_sums_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            repo = os.path.join(td, "repo")
            base = make_git_repo(repo)
            tpath = os.path.join(td, "target.json")
            with open(tpath, "w") as f:
                json.dump({
                    "worktree": repo,
                    "protected": ["**/tunables.json"],
                    "vendor": ["third_party/**"],
                    "anticheat": {"fail_patterns": ["is_bench"], "flag_patterns": ["lod_bias"]},
                }, f)

            # Missing gate.sha256 fails closed (exit 3)
            p_miss = run_cmd([
                sys.executable, os.path.join(SCRIPTS, "anticheat.py"),
                "--target", tpath, "--base", base, "--gate-sums", os.path.join(td, "missing.sha256"),
            ])
            self.assertEqual(p_miss.returncode, 3)

            # Quality lever -> flag only (exit 0)
            with open(os.path.join(repo, "main.odin"), "a") as f:
                f.write("// adjust lod_bias slightly\n")
            p = run_cmd([sys.executable, os.path.join(SCRIPTS, "anticheat.py"), "--target", tpath, "--base", base])
            self.assertEqual(p.returncode, 0)
            self.assertIn("FLAG", p.stdout)

            # Bench-aware pattern -> hard fail (exit 3)
            with open(os.path.join(repo, "main.odin"), "a") as f:
                f.write("if is_bench { return }\n")
            p2 = run_cmd([sys.executable, os.path.join(SCRIPTS, "anticheat.py"), "--target", tpath, "--base", base])
            self.assertEqual(p2.returncode, 3)

            # Protected file edit -> hard fail (exit 3)
            run_cmd(["git", "checkout", "--", "main.odin"], cwd=repo)
            with open(os.path.join(repo, "bench", "tunables.json"), "w") as f:
                f.write('{"lod": 0}\n')
            p3 = run_cmd([sys.executable, os.path.join(SCRIPTS, "anticheat.py"), "--target", tpath, "--base", base])
            self.assertEqual(p3.returncode, 3)

    def test_lock_exec_returns_75_on_contention(self):
        with tempfile.TemporaryDirectory() as td:
            lock = os.path.join(td, "perf.lock")
            holder = subprocess.Popen(
                [
                    sys.executable, os.path.join(SCRIPTS, "lock_exec.py"), lock, "2", "--",
                    sys.executable, "-c", "import sys; print('LOCKED', flush=True); sys.stdin.read()",
                ],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            try:
                self.assertEqual(holder.stdout.readline().strip(), "LOCKED")
                p = run_cmd([sys.executable, os.path.join(SCRIPTS, "lock_exec.py"), lock, "0.02", "--", "true"])
                self.assertEqual(p.returncode, 75, p.stdout + p.stderr)
            finally:
                holder.stdin.close()
                holder.stdout.close()
                holder.stderr.close()
                holder.wait(timeout=5)


class ScoreAndAttributionTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.tpath = os.path.join(self.td.name, "target.json")
        with open(self.tpath, "w") as f:
            json.dump({
                "session": "test-s1",
                "profile": "test-prof",
                "quality": "Ultra",
                "conditions": ["day_clear"],
                "output": "2560x1440",
                "display_hz": 120,
                "score": {
                    "steady_mode": "max", "w_tail": 0.3, "budget_ms": 20.0,
                    "deadband_pct": 1.5, "clock_pct": 6.0, "min_headroom": 1.1,
                    "max_thermal": "fair", "max_repeat_spread_pct": 6.0,
                    "wait_phases": ["gpu wait"], "gpu_weight": 1.0,
                },
                "gate": {
                    "condition_pct": 5.0, "condition_ms": 0.25,
                    "segment_pct": 8.0, "segment_ms": 0.4,
                    "cpu_headroom_ratio": 0.75,
                    "pmax_pct": 10.0, "pmax_ms": 1.0,
                    "hitch_add_per_10k": 25, "hitch_pct": 25.0,
                    "pass_mode": "flag", "pass_pct": 5.0, "pass_ms": 0.25,
                    "rss_flag_pct": 5.0, "rss_flag_mb": 50.0,
                    "rss_fail_pct": 15.0, "rss_fail_mb": 150.0,
                    "vram_flag_pct": 5.0, "vram_flag_mb": 64.0,
                    "vram_fail_pct": 15.0, "vram_fail_mb": 192.0,
                    "boot_fail_pct": 15.0, "boot_fail_ms": 500.0,
                    "counts_fail": [], "counts_flag": ["draws"], "counts_pct": 2.0,
                },
            }, f)

    def tearDown(self):
        self.td.cleanup()

    def test_real_bench_report_shape_completeness_and_strict_attribution(self):
        r0 = os.path.join(self.td.name, "r0")
        for i, delta in ((1, 14.2), (2, 15.8)):
            rep = os.path.join(r0, f"rep-{i}")
            write_summary(rep, gpu=10.0, cpu=5.0, p50=10.0, p99=12.0, pmax=25.0,
                          passes={"shadow": 3.0, "water": 2.5, "foliage": 2.0, "sky": 0.5})
            # Real bench_report.py shape: snap_frames list, prose cause with changing ms, zones_excess_ms, triggers dict.
            with open(os.path.join(rep, "report.json"), "w") as f:
                json.dump({
                    "costs": {"zones_mean": [["world", 2.4], ["render", 1.8]]},
                    "stretches": [
                        {
                            "cond": "day_clear", "seg": "village", "bound": "cpu_work",
                            "cause": f"chunk_upload +{delta:.2f} ms (chunk_loads 4)",
                            "peak_ms": 25.0 + i, "excess_ms": delta,
                            "snap_frames": [], "zones_excess_ms": [["chunk_upload", delta]],
                            "passes_excess_ms": [], "triggers": {"chunk_loads": 4},
                        },
                        {
                            "cond": "day_clear", "seg": "village", "bound": "outside",
                            "cause": "snap (the tour put the player on along the route); outside +30.00 ms",
                            "peak_ms": 40.0, "excess_ms": 30.0,
                            "snap_frames": [101], "zones_excess_ms": [], "passes_excess_ms": [], "triggers": {},
                        },
                    ],
                }, f)
        p0 = run_cmd([sys.executable, os.path.join(SCRIPTS, "score.py"), "score", "--target", self.tpath, "--run", r0])
        self.assertEqual(p0.returncode, 0, p0.stderr)
        with open(os.path.join(r0, "score.json")) as f:
            s0 = json.load(f)
        self.assertEqual(len(s0["hitch_stretches"]), 1)
        self.assertTrue(s0["hitch_stretches"][0]["reproducible"])
        self.assertEqual(s0["hitch_stretches"][0]["cause"], "chunk_upload")
        self.assertEqual(s0["record"]["cpu_zones"]["world"], 2.4)

        # Effective meta.pacing="background" overrides requested ":uncapped" in kinds!
        r_pace = os.path.join(self.td.name, "r_pace")
        write_summary(os.path.join(r_pace, "rep-1"), gpu=9.0, cpu=5.0, p50=9.0, p99=11.0, pmax=15.0, passes={"shadow": 2.0})
        with open(os.path.join(r_pace, "rep-1", "summary.json")) as f:
            sp = json.load(f)
        sp["meta"]["pacing"] = "background"
        with open(os.path.join(r_pace, "rep-1", "summary.json"), "w") as f:
            json.dump(sp, f)
        run_cmd([sys.executable, os.path.join(SCRIPTS, "score.py"), "score", "--target", self.tpath, "--run", r_pace, "--baseline", r0])
        with open(os.path.join(r_pace, "score.json")) as f:
            s_pace = json.load(f)
        self.assertFalse(s_pace["uncapped"])
        self.assertTrue(any("pacing differs" in x for x in s_pace["gates"]["fails"]), s_pace["gates"]["fails"])

        # Missing gpu_busy_ms fails closed (not treated as 0.0!)
        r_bad = os.path.join(self.td.name, "r_bad")
        write_summary(os.path.join(r_bad, "rep-1"), gpu=10.0, cpu=5.0, p50=10.0, p99=12.0, pmax=25.0,
                      passes={"shadow": 3.0}, include_gpu=False)
        run_cmd([sys.executable, os.path.join(SCRIPTS, "score.py"), "score", "--target", self.tpath, "--run", r_bad, "--baseline", r0])
        with open(os.path.join(r_bad, "score.json")) as f:
            sb = json.load(f)
        self.assertFalse(sb["valid"])
        self.assertTrue(any("gpu_busy_ms" in x for x in sb["gates"]["fails"]), sb["gates"]["fails"])

        # Disappearing RSS telemetry fails closed
        r1 = os.path.join(self.td.name, "r1")
        for i in (1, 2):
            write_summary(os.path.join(r1, f"rep-{i}"), gpu=8.8, cpu=5.0, p50=8.8, p99=10.5, pmax=15.0,
                          passes={"shadow": 1.9, "water": 2.5, "foliage": 2.0, "sky": 0.5}, rss_mb=None)
        run_cmd([sys.executable, os.path.join(SCRIPTS, "score.py"), "score", "--target", self.tpath, "--run", r1, "--baseline", r0, "--best", r0])
        with open(os.path.join(r1, "score.json")) as f:
            s1 = json.load(f)
        self.assertTrue(any("rss_mb telemetry disappeared" in x for x in s1["gates"]["fails"]), s1["gates"]["fails"])

        # Attribution rejects UNRESOLVED missing pass & DUPLICATE_TARGET (never exits 0!)
        lanes = os.path.join(self.td.name, "lanes.json")
        with open(lanes, "w") as f:
            json.dump([
                {"slug": "shadow-cull", "target_kind": "gpu pass", "target_name": "shadow", "net_lines": 40},
                {"slug": "shadow-dup", "target_kind": "pass", "target_name": "shadow", "net_lines": 5},
                {"slug": "ghost-pass", "target_kind": "gpu pass", "target_name": "nonexistent", "net_lines": 0},
                {"slug": "missing-hitch", "target_kind": "hitch site", "target_name": "day_clear/nowhere", "net_lines": 0},
            ], f)
        attr_out = os.path.join(self.td.name, "attr.json")
        pa = run_cmd([sys.executable, os.path.join(SCRIPTS, "score.py"), "attribute",
                      "--before", os.path.join(r0, "score.json"),
                      "--after", os.path.join(r1, "score.json"),
                      "--lanes", lanes, "--out", attr_out])
        self.assertEqual(pa.returncode, 10)
        with open(attr_out) as f:
            attr_data = json.load(f)
        self.assertFalse(attr_data["all_clean"])
        by_slug = {x["slug"]: x["verdict"] for x in attr_data["lanes"]}
        self.assertEqual(by_slug, {
            "shadow-cull": "WON",
            "shadow-dup": "DUPLICATE_TARGET",
            "ghost-pass": "UNRESOLVED",
            "missing-hitch": "UNRESOLVED",
        })


class ImgdiffAndVisualGateTests(unittest.TestCase):
    def test_edge_tiles_black_calibration_rejection_and_bound_approvals(self):
        with tempfile.TemporaryDirectory() as td:
            # 320x208 (height % 64 == 16): a 40x16 black strip in the bottom 16 rows stays under global
            # dssim_floor (0.008) and shift_floor (0.015), proving overlapping edge tiles catch it!
            gen = """
import os, sys, numpy as np
from PIL import Image
d = sys.argv[1]
rng = np.random.default_rng(7)
h, w = 208, 320
yy, xx = np.mgrid[0:h, 0:w]
base = np.stack([(xx * 2) % 256, (yy * 3) % 256, ((xx + yy)) % 256], axis=-1).astype(np.float64)
base = np.clip(base + rng.normal(0, 14, base.shape), 0, 255)
def save(sub, arr):
    p = os.path.join(d, sub)
    os.makedirs(p, exist_ok=True)
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(os.path.join(p, "village-1300-clear.png"))
save("base", base)
save("base_b", base + rng.normal(0, 0.4, base.shape))
save("tiny", base + rng.normal(0, 0.8, base.shape))
edge_bad = base.copy()
edge_bad[192:208, 0:32] = 0
save("edge_bad", edge_bad)
save("black_a", np.zeros_like(base))
save("black_b", np.zeros_like(base))
"""
            gp = run_cmd(["uv", "run", "--with", "numpy", "--with", "pillow", "python3", "-c", gen, td])
            self.assertEqual(gp.returncode, 0, gp.stderr)

            imgdiff = os.path.join(SCRIPTS, "imgdiff.py")
            # Rejects identical black baseline calibration (exit 6)!
            p_bad_cal = run_cmd([imgdiff, "noise", os.path.join(td, "black_a"), os.path.join(td, "black_b"), "--out", os.path.join(td, "bad_noise.json")])
            self.assertEqual(p_bad_cal.returncode, 6)

            noise = os.path.join(td, "noise.json")
            self.assertEqual(run_cmd([imgdiff, "noise", os.path.join(td, "base"), os.path.join(td, "base_b"), "--out", noise]).returncode, 0)
            self.assertEqual(run_cmd([imgdiff, "compare", os.path.join(td, "base"), os.path.join(td, "tiny"), "--noise", noise, "--out", os.path.join(td, "out_tiny")]).returncode, 0)

            # Bottom-edge localized defect MUST trigger exit 4 specifically via tile (not global dssim/shift!)
            out_edge = os.path.join(td, "out_edge")
            p_edge = run_cmd([imgdiff, "compare", os.path.join(td, "base"), os.path.join(td, "edge_bad"), "--noise", noise, "--out", out_edge])
            self.assertEqual(p_edge.returncode, 4, p_edge.stdout + p_edge.stderr)
            with open(os.path.join(out_edge, "compare.json")) as f:
                cmp_edge = json.load(f)
            self.assertEqual(cmp_edge["images"]["village-1300-clear.png"]["over"], ["tile"])

            # visual.sh binds approval to exact treehash + shots_digest and refuses post-check tree edits!
            repo = os.path.join(td, "vrepo")
            make_git_repo(repo)
            sess = os.path.join(td, "vsess")
            os.makedirs(os.path.join(sess, "visual", "base"))
            run_dir = os.path.join(sess, "runs", "r1")
            os.makedirs(os.path.join(run_dir, "shots"))
            shutil.copy(os.path.join(td, "base", "village-1300-clear.png"), os.path.join(sess, "visual", "base", "village-1300-clear.png"))
            shutil.copy(noise, os.path.join(sess, "visual", "noise.json"))
            shutil.copy(os.path.join(td, "edge_bad", "village-1300-clear.png"), os.path.join(run_dir, "shots", "village-1300-clear.png"))
            # Pretend check already ran and wrote compare.json + evidence.json
            shutil.copytree(out_edge, os.path.join(run_dir, "visual"))
            vsh = os.path.join(SCRIPTS, "visual.sh")
            tpath = os.path.join(sess, "target.json")
            with open(tpath, "w") as f:
                json.dump({
                    "session_dir": sess, "worktree": repo, "lock": os.path.join(td, "lock"),
                    "quiet": {"wait_s": 5},
                    "visual": {"mode": "quality-bar", "noise_mult": 3.0, "dssim_floor": 0.008, "tile_floor": 0.06, "shift_floor": 0.015, "catastrophic_dssim": 0.35},
                }, f)
            th = run_cmd([vsh, "treehash", tpath]).stdout.strip()
            # Compute digests via python matching visual.sh
            import hashlib
            def ddig(d):
                h = hashlib.sha256()
                for n in sorted(os.listdir(d)):
                    if n.endswith(".png"):
                        with open(os.path.join(d, n), "rb") as fh:
                            h.update(n.encode() + b"\0" + fh.read() + b"\0")
                return h.hexdigest()
            with open(os.path.join(run_dir, "visual", "evidence.json"), "w") as f:
                json.dump({"tree": th, "ref_digest": ddig(os.path.join(sess, "visual", "base")), "shots_digest": ddig(os.path.join(run_dir, "shots"))}, f)

            # Mutate tree AFTER evidence -> approve MUST refuse!
            with open(os.path.join(repo, "main.odin"), "a") as f:
                f.write("// edited after capture\n")
            p_refuse = run_cmd([vsh, "approve", tpath, run_dir, "acceptable-minor", "m", "note"])
            self.assertNotEqual(p_refuse.returncode, 0)

            # Restore tree -> approve succeeds & --reuse-shots exits 0 without reshuffling key.json!
            run_cmd(["git", "checkout", "--", "main.odin"], cwd=repo)
            with open(os.path.join(run_dir, "visual", "blind", "key.json")) as f:
                key_before = f.read()
            self.assertEqual(run_cmd([vsh, "approve", tpath, run_dir, "acceptable-minor", "m", "ok"]).returncode, 0)
            c2 = run_cmd([vsh, "check", tpath, run_dir, "--reuse-shots"])
            self.assertEqual(c2.returncode, 0, c2.stdout + c2.stderr)
            with open(os.path.join(run_dir, "visual", "blind", "key.json")) as f:
                self.assertEqual(f.read(), key_before)


class ScorecardTests(unittest.TestCase):
    def test_worker_scorecard_flags_untracked_test_sleeps(self):
        with tempfile.TemporaryDirectory() as td:
            repo = os.path.join(td, "srepo")
            base = make_git_repo(repo)
            os.makedirs(os.path.join(repo, "tests"))
            with open(os.path.join(repo, "tests", "foo_test.py"), "w") as f:
                f.write("import time\ntime.sleep(5)\n")
            tpath = os.path.join(td, "target.json")
            with open(tpath, "w") as f:
                json.dump({
                    "worktree": repo, "protected": ["**/tunables.json"], "vendor": [],
                    "anticheat": {"fail_patterns": ["is_bench"], "flag_patterns": []},
                }, f)
            out = os.path.join(td, "sc.json")
            p = run_cmd([sys.executable, os.path.join(SCRIPTS, "scorecard.py"), "worker",
                         "--target", tpath, "--worktree", repo, "--base", base, "--out", out])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            with open(out) as f:
                sc = json.load(f)
            self.assertTrue(sc["clean"])
            self.assertTrue(any("sleep" in fl for fl in sc["flags"]), sc["flags"])


if __name__ == "__main__":
    unittest.main()
