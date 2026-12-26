#!/usr/bin/env python3
"""Unit tests for perf_scorecard.py (worker & coordinator modes) and perf_dossier.sh synthesis."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCORECARD = os.path.join(HERE, "perf_scorecard.py")
DOSSIER = os.path.join(HERE, "perf_dossier.sh")


def git(cwd, *args):
    subprocess.run(["git", "-C", cwd, *args], check=True, capture_output=True, text=True)


def init_repo(path):
    os.makedirs(path, exist_ok=True)
    git(path, "init", "-q")
    git(path, "config", "user.email", "test@example.com")
    git(path, "config", "user.name", "Test User")
    os.makedirs(os.path.join(path, "engine", "world"), exist_ok=True)
    os.makedirs(os.path.join(path, "engine", "gfx", "shaders"), exist_ok=True)
    os.makedirs(os.path.join(path, "scripts"), exist_ok=True)
    with open(os.path.join(path, "engine", "world", "sim.odin"), "w") as f:
        f.write(
            'package world\n'
            'step :: proc() {\n'
            '    core.zone("world_step")\n'
            '    core.zone("moved_zone")\n'
            '    core.count("sim_ticks", 1)\n'
            '}\n'
        )
    with open(os.path.join(path, "engine", "gfx", "shaders", "main.glsl"), "w") as f:
        f.write("// base glsl\n")
    with open(os.path.join(path, "engine", "gfx", "shaders", "main.odin"), "w") as f:
        f.write("package shaders\n")
    with open(os.path.join(path, "engine", "gfx", "shaders", "main_source_metal_macos.bin"), "wb") as f:
        f.write(b"// base metal\0")
    with open(os.path.join(path, "engine", "app_bench.odin"), "w") as f:
        f.write("package app\n")
    git(path, "add", ".")
    git(path, "commit", "-q", "-m", "base")
    return subprocess.run(["git", "-C", path, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


def make_target(path, wt, lock_path):
    t = {
        "session": "test-swarm",
        "quality": "Ultra",
        "output": "2560x1440",
        "worktree": wt,
        "lock": lock_path,
        "quiet": {"wait_s": 5},
        "protected": ["engine/app_bench.odin"],
        "vendor": ["third_party/**"],
        "anticheat": {
            "fail_patterns": [r"\bBENCH\b"],
            "flag_patterns": ["render_scale"],
        },
        "checks": {},
    }
    with open(path, "w") as f:
        json.dump(t, f)


class TestPerfScorecard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, "repo")
        self.base = init_repo(self.repo)
        self.target = os.path.join(self.tmp.name, "target.json")
        self.lock = os.path.join(self.tmp.name, "test.lock")
        make_target(self.target, self.repo, self.lock)

    def tearDown(self):
        self.tmp.cleanup()

    def test_worker_zone_counter_anti_deletion_flag_vs_clean_move(self):
        # Remove world_step & sim_ticks (should FLAG), move moved_zone to another line (should NOT flag),
        # remove an inside-core variable-arg zone(z_var) (should FLAG), ignore commented // core.zone("ignored"),
        # and add an untracked file (should count in net_lines).
        with open(os.path.join(self.repo, "engine", "world", "sim.odin"), "w") as f:
            f.write(
                'package world\n'
                'step :: proc() {\n'
                '    core.zone("world_step")\n'
                '    core.zone("moved_zone")\n'
                '    zone(z_var)\n'
                '    // core.zone("comment_only")\n'
                '    core.count("sim_ticks", 1)\n'
                '}\n'
            )
        git(self.repo, "add", "engine/world/sim.odin")
        git(self.repo, "commit", "-q", "-m", "add var zone")
        base2 = subprocess.run(
            ["git", "-C", self.repo, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip()

        with open(os.path.join(self.repo, "engine", "world", "sim.odin"), "w") as f:
            f.write(
                'package world\n'
                'step :: proc() {\n'
                '    x := strings.count("abc", "a")\n'
                '    core.zone("moved_zone")\n'
                '    _ = x\n'
                '}\n'
            )
        with open(os.path.join(self.repo, "engine", "world", "extra.odin"), "w") as f:
            f.write("package world\n// line 2\n// line 3\n")
        # Session artifact autoresearch.* must be excluded from net_lines
        with open(os.path.join(self.repo, "autoresearch.tmp"), "w") as f:
            f.write("ignored\n" * 10)
        out_json = os.path.join(self.tmp.name, "sc_zones.json")
        proc = subprocess.run(
            [sys.executable, SCORECARD, "worker", "--target", self.target,
             "--worktree", self.repo, "--base", base2, "--out", out_json,
             "--cpu-cmd", "echo cpu-ok"],
            capture_output=True, text=True,
        )
        # Anti-deletion is FLAG-ONLY: MUST exit 0!
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        with open(out_json) as f:
            doc = json.load(f)
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["fails"], [])
        self.assertEqual(doc["cpu_tests"]["status"], "passed")
        # Untracked extra.odin (3 lines) included, autoresearch.tmp excluded: tracked (-2) + untracked (+3) = +1
        self.assertEqual(doc["net_lines"], 1)
        removed_names = {(x["kind"], x["name"]) for x in doc["removed_profiling_calls"]}
        self.assertEqual(removed_names, {("zone", "world_step"), ("zone", "z_var"), ("count", "sim_ticks")})
        self.assertNotIn(("zone", "moved_zone"), removed_names)
        self.assertNotIn(("zone", "comment_only"), removed_names)
        self.assertTrue(any("world_step" in fl and "reviewer justification" in fl for fl in doc["flags"]))
        self.assertTrue(any("z_var" in fl for fl in doc["flags"]))
        self.assertTrue(any("sim_ticks" in fl for fl in doc["flags"]))
        self.assertFalse(any("moved_zone" in fl for fl in doc["flags"]))

    def test_worker_local_fallback_excludes_dev_gpu_suite(self):
        """P1 #2: Local fallback must NOT run dev (which executes Metal gpu-dev tests); only core,world,headless."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("perf_scorecard", SCORECARD)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cmd, suites, gpu_map = mod.resolve_cpu_test_plan(self.repo, {}, explicit_cmd=None, remote_script="/nonexistent/remote-suites.sh")
        self.assertEqual(list(suites), ["core", "world", "headless"])
        self.assertNotIn("dev", suites)
        self.assertIn("--suite core,world,headless", cmd)
        self.assertEqual(gpu_map.get("gfx"), "skipped_gpu")
        self.assertEqual(gpu_map.get("gpu-dev"), "skipped_gpu")
        self.assertEqual(gpu_map.get("gpu-asset"), "skipped_gpu")
        self.assertEqual(gpu_map.get("smoke"), "skipped_gpu")
        self.assertTrue(any("dev" in k and v == "skipped_gpu" for k, v in gpu_map.items()), gpu_map)

    def test_worker_anticheat_hard_fail(self):
        # Touch protected path AND add BENCH fail_pattern
        with open(os.path.join(self.repo, "engine", "app_bench.odin"), "w") as f:
            f.write("package app\nwhen BENCH {}\n")
        out_json = os.path.join(self.tmp.name, "sc_ac.json")
        proc = subprocess.run(
            [sys.executable, SCORECARD, "worker", "--target", self.target,
             "--worktree", self.repo, "--base", self.base, "--out", out_json, "--no-tests"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 3)
        with open(out_json) as f:
            doc = json.load(f)
        self.assertFalse(doc["ok"])
        self.assertFalse(doc["anticheat"]["ok"])
        self.assertTrue(any("protected path" in fm for fm in doc["fails"]))
        self.assertTrue(any("BENCH" in fm for fm in doc["fails"]))

    def test_worker_changed_shader_compiles_fresh_with_shdc_and_hard_gates(self):
        """P1 #1: Must compile gitignored .glsl fresh via sokol-shdc for shader-check.py & metal-stats.py --diff."""
        # Remove tracked .odin / .bin to mirror real keel where outputs are .gitignored!
        os.remove(os.path.join(self.repo, "engine", "gfx", "shaders", "main.odin"))
        os.remove(os.path.join(self.repo, "engine", "gfx", "shaders", "main_source_metal_macos.bin"))
        with open(os.path.join(self.repo, "engine", "gfx", "shaders", "blocks.glsl"), "w") as f:
            f.write("// shared base block\n")
        with open(os.path.join(self.repo, "engine", "gfx", "shaders", "main.glsl"), "w") as f:
            f.write("@include blocks.glsl\n// base glsl\n@program main vs fs\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "real keel shader layout")
        base_shader = subprocess.run(
            ["git", "-C", self.repo, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip()

        # Fake sokol-shdc supporting both -f sokol_odin and -f bare (writes .odin or .metal)
        fake_shdc = os.path.join(self.tmp.name, "fake-shdc")
        with open(fake_shdc, "w") as f:
            f.write(
                "#!/usr/bin/env python3\n"
                "import os, sys\n"
                "args = sys.argv[1:]\n"
                "inp = args[args.index('-i') + 1]\n"
                "out = args[args.index('-o') + 1]\n"
                "fmt = args[args.index('-f') + 1]\n"
                "src = open(inp).read()\n"
                "if 'FAIL_SHDC' in src:\n"
                "    sys.stderr.write('sokol-shdc syntax error\\n')\n"
                "    sys.exit(1)\n"
                "if fmt == 'sokol_odin':\n"
                "    with open(out, 'w') as o:\n"
                "        o.write('// ' + ('FAIL_CHECK' if 'FAIL_CHECK' in src else 'OK') + '\\n')\n"
                "        o.write('main_fs_source_metal_macos := [4]u8 {\\n0x68, 0x69, 0x0a, 0x00,\\n}\\n')\n"
                "        o.write('desc.fragment_func.source = transmute(cstring)&main_fs_source_metal_macos\\n')\n"
                "elif fmt == 'bare':\n"
                "    # Read sibling blocks.glsl too to verify git archive preserved @include!\n"
                "    inc = open(os.path.join(os.path.dirname(inp), 'blocks.glsl')).read()\n"
                "    with open(out + '_main_metal_macos_fs.metal', 'w') as o:\n"
                "        o.write(src + inc)\n"
            )
        os.chmod(fake_shdc, 0o755)

        sc_path = os.path.join(self.repo, "scripts", "shader-check.py")
        with open(sc_path, "w") as f:
            f.write(
                "import os, sys\n"
                "for p in sys.argv[1:]:\n"
                "    t = open(p).read()\n"
                "    if 'FAIL_CHECK' in t:\n"
                "        sys.stderr.write('limit exceeded\\n'); sys.exit(1)\n"
                "    # Verify byte arrays were split into #load('.bin') for real shader-check.py compatibility\n"
                "    assert '#load(\"main.main_fs_source_metal_macos.bin\")' in t, t\n"
                "    assert 'cstring(raw_data(main_fs_source_metal_macos))' in t, t\n"
                "    assert os.path.isfile(os.path.join(os.path.dirname(p), 'main.main_fs_source_metal_macos.bin'))\n"
                "print('shader-check ok')\n"
            )
        ms_path = os.path.join(self.repo, "scripts", "metal-stats.py")
        with open(ms_path, "w") as f:
            f.write(
                "import argparse, glob, json, os, sys\n"
                "ap = argparse.ArgumentParser()\n"
                "ap.add_argument('--native', action='store_true')\n"
                "ap.add_argument('--json', action='store_true')\n"
                "ap.add_argument('--dir', action='append', default=[])\n"
                "ap.add_argument('--diff', nargs=2)\n"
                "ap.add_argument('--out')\n"
                "a = ap.parse_args()\n"
                "if a.diff:\n"
                "    b = json.load(open(a.diff[0])); h = json.load(open(a.diff[1]))\n"
                "    out = {'summary': {'changed': 1, 'added': 0, 'removed': 0, 'unchanged': 0},\n"
                "           'changed': [{'file': 'main', 'entry': 'fs', 'deltas': {'alu_f32': {'base': b['v'], 'head': h['v'], 'delta': h['v'] - b['v']}}}]}\n"
                "else:\n"
                "    metals = glob.glob(os.path.join(a.dir[0], '*.metal'))\n"
                "    assert metals, f'expected .metal in {a.dir[0]}'\n"
                "    txt = open(metals[0]).read()\n"
                "    out = {'v': 25 if 'head block' in txt else 10, 'shaders': []}\n"
                "json.dump(out, open(a.out, 'w'))\n"
            )

        # Case 1: Edit shared @include blocks.glsl -> must discover sibling main.glsl (@program), compile both base & head, pass!
        with open(os.path.join(self.repo, "engine", "gfx", "shaders", "blocks.glsl"), "w") as f:
            f.write("// shared head block\n")
        out_ok = os.path.join(self.tmp.name, "sc_shader_ok.json")
        proc = subprocess.run(
            [sys.executable, SCORECARD, "worker", "--target", self.target,
             "--worktree", self.repo, "--base", base_shader, "--out", out_ok,
             "--shdc", fake_shdc, "--no-tests"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        with open(out_ok) as f:
            doc = json.load(f)
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["shader_check"]["status"], "passed")
        self.assertEqual(doc["shader_diff"]["status"], "ok")
        self.assertTrue(doc["shader_diff"]["report_only"])
        self.assertEqual(doc["shader_diff"]["diff"]["changed"][0]["deltas"]["alu_f32"]["delta"], 15)

        # Case 2: Missing sokol-shdc when .glsl changed -> MUST fail closed (exit 3)!
        out_noshdc = os.path.join(self.tmp.name, "sc_shader_noshdc.json")
        proc_no = subprocess.run(
            [sys.executable, SCORECARD, "worker", "--target", self.target,
             "--worktree", self.repo, "--base", base_shader, "--out", out_noshdc,
             "--shdc", "/nonexistent/sokol-shdc", "--no-tests"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc_no.returncode, 3)

        # Case 3: Failing sokol-shdc -> MUST fail (exit 3)!
        with open(os.path.join(self.repo, "engine", "gfx", "shaders", "main.glsl"), "w") as f:
            f.write("@include blocks.glsl\n// FAIL_SHDC\n@program main vs fs\n")
        out_fshdc = os.path.join(self.tmp.name, "sc_shader_fshdc.json")
        proc_fs = subprocess.run(
            [sys.executable, SCORECARD, "worker", "--target", self.target,
             "--worktree", self.repo, "--base", base_shader, "--out", out_fshdc,
             "--shdc", fake_shdc, "--no-tests"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc_fs.returncode, 3)

        # Case 4: Failing shader-check.py -> MUST fail (exit 3)!
        with open(os.path.join(self.repo, "engine", "gfx", "shaders", "main.glsl"), "w") as f:
            f.write("@include blocks.glsl\n// FAIL_CHECK\n@program main vs fs\n")
        out_fchk = os.path.join(self.tmp.name, "sc_shader_fchk.json")
        proc_fc = subprocess.run(
            [sys.executable, SCORECARD, "worker", "--target", self.target,
             "--worktree", self.repo, "--base", base_shader, "--out", out_fchk,
             "--shdc", fake_shdc, "--no-tests"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc_fc.returncode, 3)

    def test_coordinator_skips_unchanged_and_runs_on_gfx_change(self):
        # Non-gfx change -> skipped_unchanged
        with open(os.path.join(self.repo, "engine", "world", "sim.odin"), "a") as f:
            f.write("// comment\n")
        out_skip = os.path.join(self.tmp.name, "coord_skip.json")
        proc = subprocess.run(
            [sys.executable, SCORECARD, "coordinator", "--target", self.target,
             "--worktree", self.repo, "--base", self.base, "--out", out_skip,
             "--locked", "--gfx-cmd", "exit 9"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0)
        with open(out_skip) as f:
            d1 = json.load(f)
        self.assertEqual(d1["status"], "skipped_unchanged")
        self.assertTrue(d1["ok"])

        # Now change engine/gfx/ file -> runs gfx-cmd and verifies TMPDIR=/tmp
        with open(os.path.join(self.repo, "engine", "gfx", "shaders", "main.glsl"), "a") as f:
            f.write("// change\n")
        out_run = os.path.join(self.tmp.name, "coord_run.json")
        proc2 = subprocess.run(
            [sys.executable, SCORECARD, "coordinator", "--target", self.target,
             "--worktree", self.repo, "--base", self.base, "--out", out_run,
             "--locked", "--gfx-cmd", "test \"$TMPDIR\" = /tmp && echo gfx-passed"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc2.returncode, 0, f"stdout={proc2.stdout}\nstderr={proc2.stderr}")
        with open(out_run) as f:
            d2 = json.load(f)
        self.assertEqual(d2["status"], "passed")
        self.assertIn("engine/gfx/shaders/main.glsl", d2["gfx_changed_files"])
        self.assertIn("gfx-passed", d2["gfx_tests"]["output_tail"])

    def test_included_program_glsl_resolves_to_root_and_inc_and_zone_begin(self):
        # Match keel's lit.glsl -> hair.glsl -> hair_cut.glsl & shells.inc layout where an included file also has @program
        sh_dir = os.path.join(self.repo, "engine", "gfx", "shaders")
        with open(os.path.join(sh_dir, "shells.inc"), "w") as f:
            f.write("vec3 shell_col() { return vec3(1.0); }\n")
        with open(os.path.join(sh_dir, "hair_cut.glsl"), "w") as f:
            f.write("@block hair_cut\nfloat cut() { return 0.5; }\n@end\n")
        with open(os.path.join(sh_dir, "hair.glsl"), "w") as f:
            f.write("@include hair_cut.glsl\n@program hair h_vs h_fs\n")
        with open(os.path.join(sh_dir, "water.glsl"), "w") as f:
            f.write("@program water w_vs w_fs\n")
        with open(os.path.join(sh_dir, "lit.glsl"), "w") as f:
            f.write("@include shells.inc\n@include water.glsl\n@include hair.glsl\n@program lit l_vs l_fs\n")
        game_dir = os.path.join(self.repo, "games", "sandbox", "src", "shaders")
        os.makedirs(game_dir, exist_ok=True)
        with open(os.path.join(game_dir, "grass_meadow.glsl"), "w") as f:
            f.write("@program grass g_vs g_fs\n")
        with open(os.path.join(self.repo, "engine", "gfx", "pass.odin"), "w") as f:
            f.write('package gfx\nfn :: proc() {\n\tcore.zone_begin("main_begin")\n\tcore.zone_end()\n}\n')
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "add include hierarchy and zone_begin")

        sys.path.insert(0, HERE)
        import perf_scorecard as ps
        self.assertEqual(ps.resolve_program_glsls(self.repo, ["engine/gfx/shaders/water.glsl"]), ["engine/gfx/shaders/lit.glsl"])
        self.assertEqual(ps.resolve_program_glsls(self.repo, ["engine/gfx/shaders/hair_cut.glsl"]), ["engine/gfx/shaders/lit.glsl"])
        self.assertEqual(ps.resolve_program_glsls(self.repo, ["engine/gfx/shaders/shells.inc"]), ["engine/gfx/shaders/lit.glsl"])
        self.assertEqual(ps.resolve_program_glsls(self.repo, ["games/sandbox/src/shaders/grass_meadow.glsl"]), [])

        # Editing only a game shader skips standalone shdc without failing closed and adds a flag;
        # removing core.zone_begin(...) is also flagged.
        with open(os.path.join(game_dir, "grass_meadow.glsl"), "a") as f:
            f.write("// tweak\n")
        with open(os.path.join(self.repo, "engine", "gfx", "pass.odin"), "w") as f:
            f.write("package gfx\nfn :: proc() {}\n")
        out_path = os.path.join(self.tmp.name, "inc_sc.json")
        proc = subprocess.run(
            [sys.executable, SCORECARD, "worker", "--target", self.target,
             "--worktree", self.repo, "--base", "HEAD", "--out", out_path, "--no-tests"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        with open(out_path) as f:
            data = json.load(f)
        self.assertEqual(data["shader_check"]["status"], "skipped_game_shaders")
        self.assertTrue(any("game shader" in fl for fl in data["flags"]), data["flags"])
        self.assertTrue(any("main_begin" in fl for fl in data["flags"]), data["flags"])


class TestPerfDossierSynthesis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.target = os.path.join(self.tmp.name, "target.json")
        self.r0 = os.path.join(self.tmp.name, "r0")
        os.makedirs(self.r0, exist_ok=True)
        with open(self.target, "w") as f:
            json.dump({
                "session": "swarm-20261208-ultra",
                "quality": "Ultra",
                "output": "2560x1440",
                "worktree": self.tmp.name,
                "lock": os.path.join(self.tmp.name, "lock"),
                "conditions": ["day_clear", "day_rain"],
            }, f)

    def tearDown(self):
        self.tmp.cleanup()

    def _write_score_fixture(self):
        score = {
            "session": "swarm-20261208-ultra",
            "steady_mode": "max",
            "uncapped": True,
            "valid": True,
            "thermal_per_repeat": [
                {"rep": 1, "start": "nominal", "end": "nominal"},
                {"rep": 2, "start": "nominal", "end": "fair"},
            ],
            "parts": {
                "steady": 11.2, "gpu": 11.2, "cpu": 4.1,
                "p50": 11.1, "p99": 14.5, "pmax": 31.0, "hitches": 12.5,
            },
            "record": {
                "quality": "Ultra",
                "meta": {"output": "2560x1440"},
                "passes": {"day_clear/main": 4.0, "day_rain/main": 4.4, "day_clear/clouds": 2.0, "day_rain/clouds": 2.4},
                "conditions": {
                    "day_clear": {
                        "pass_stages": {"main": {"vertex": 0.8, "fragment": 3.2}, "clouds": {"vertex": 0.1, "fragment": 1.9}},
                        "pass_stats": {
                            "main": {"draws": 42.0, "tris": 45000.0, "dispatches": 0.0, "pixels": 3686400},
                            "clouds": {"draws": 1.0, "tris": 1.0, "dispatches": 16.0, "pixels": 921600},
                        },
                    },
                    "day_rain": {
                        "pass_stages": {"main": {"vertex": 0.9, "fragment": 3.5}, "clouds": {"vertex": 0.1, "fragment": 2.3}},
                        "pass_stats": {
                            "main": {"draws": 44.0, "tris": 47000.0, "dispatches": 0.0, "pixels": 3686400},
                            "clouds": {"draws": 1.0, "tris": 1.0, "dispatches": 16.0, "pixels": 921600},
                        },
                    },
                },
                "segments": {
                    "day_rain/village": {
                        "pmax": 31.0, "p50": 11.5,
                        "hitch_cause": "stream_chunk",
                        "hitch_primary": "chunk spawn",
                        "hitch_causes_by_rep": ["stream_chunk", "stream_chunk"],
                        "hitch_causes": {"stream_chunk": {"count": 3, "max_ms": 31.0, "sum_excess_ms": 40.0}},
                    }
                },
            },
        }
        with open(os.path.join(self.r0, "score.json"), "w") as f:
            json.dump(score, f)

    def test_synthesize_full_dossier_with_metal_stats_and_probe(self):
        self._write_score_fixture()
        with open(os.path.join(self.r0, "metal_stats.json"), "w") as f:
            json.dump({
                "tool_version": 1,
                "arch": "applegpu_g15s",
                "shaders": [
                    {
                        "file": "main_source_metal_macos.bin", "entry": "main_fs", "stage": "fragment",
                        "tex_sample": 14, "alu_f32": 210, "alu_f16": 40, "sfu": 8, "branches": 3,
                        "non_promoted_local_bytes": 0, "native_bytes": 8192,
                    }
                ],
            }, f)
        with open(os.path.join(self.r0, "scale_probe.json"), "w") as f:
            json.dump({
                "ok": True,
                "advisory": True,
                "advisory_note": "scale_ratio is advisory on Apple Silicon TBDR GPUs due to inter-pass overlap.",
                "condition": "day_rain",
                "res_1x": "2560x1440",
                "res_14x": "3584x2016",
                "pixel_ratio": 1.96,
                "gpu_busy_1x_ms": 11.5,
                "gpu_busy_14x_ms": 19.8,
                "gpu_scale_ratio": 1.722,
                "pstate_1x": {"available": True, "always_max": True, "states": [{"state": "Maximum", "pct": 100.0}]},
                "pstate_14x": {"available": True, "always_max": False, "states": [{"state": "Maximum", "pct": 85.0}]},
                "passes": {
                    "main": {"ms_1x": 4.4, "ms_14x": 7.7, "scale_ratio": 1.75},
                    "clouds": {"ms_1x": 2.4, "ms_14x": 4.56, "scale_ratio": 1.9},
                },
            }, f)

        proc = subprocess.run([DOSSIER, self.target, self.r0, "--synthesize-only"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")

        with open(os.path.join(self.r0, "dossier.json")) as f:
            dos = json.load(f)
        main_p = next(p for p in dos["passes"] if p["name"] == "main")
        self.assertEqual(main_p["ms"], 4.2)
        self.assertEqual(main_p["vertex_ms"], 0.85)
        self.assertEqual(main_p["fragment_ms"], 3.35)
        self.assertEqual(main_p["draws"], 43.0)
        self.assertEqual(main_p["pixels"], 3686400)
        self.assertAlmostEqual(main_p["mpx_per_ms"], round(3.6864 / 4.2, 2))
        self.assertEqual(main_p["advisory_scale_ratio"], 1.75)

        self.assertEqual(dos["hitch_sites"][0]["cause"], "stream_chunk")
        self.assertEqual(dos["hitch_sites"][0]["primary"], "chunk spawn")
        self.assertTrue(dos["scale_probe"]["advisory"])
        self.assertEqual(dos["scale_probe"]["pstate_1x_badge"], "PASS (always_max)")
        self.assertEqual(dos["scale_probe"]["pstate_14x_badge"], "WARN (throttled/downclocked)")
        self.assertEqual(dos["metal_stats"]["shader_count"], 1)

        with open(os.path.join(self.r0, "DOSSIER.md")) as f:
            md = f.read()
        self.assertIn("Baseline Diagnostic Dossier (`r0`)", md)
        self.assertIn("`main`", md)
        self.assertIn("stream_chunk", md)
        self.assertIn("PASS (always_max)", md)
        self.assertIn("WARN (throttled/downclocked)", md)
        self.assertIn("Apple Silicon TBDR", md)
        self.assertIn("main_source_metal_macos.bin", md)

    def test_synthesize_degrades_gracefully_without_optional_inputs(self):
        self._write_score_fixture()
        proc = subprocess.run([DOSSIER, self.target, self.r0, "--synthesize-only"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        with open(os.path.join(self.r0, "dossier.json")) as f:
            dos = json.load(f)
        self.assertFalse(dos["metal_stats"]["available"])
        self.assertFalse(dos["scale_probe"]["available"])
        self.assertEqual(dos["scale_probe"]["pstate_1x_badge"], "N/A")
        self.assertTrue(os.path.isfile(os.path.join(self.r0, "DOSSIER.md")))

    def test_pstate_jq_filter_and_empty_states_badge(self):
        """P1 #3: jq must NOT turn always_max=false into null; empty states must render UNKNOWN."""
        import re
        with open(DOSSIER) as f:
            sh = f.read()
        self.assertNotIn(".gpu_pstate.always_max // null", sh, "jq false // null bug still present in perf_dossier.sh")
        m = re.search(r"jq -c '(\{available: true,.*?\})'", sh)
        self.assertIsNotNone(m, "could not find pstate jq filter in perf_dossier.sh")
        jq_expr = m.group(1)

        # Run actual jq filter on throttled (always_max=false, non-empty states) vs empty states
        r_warn = subprocess.run(
            ["jq", "-c", jq_expr],
            input=json.dumps({"gpu_pstate": {"always_max": False, "states": [{"state": "Nominal", "pct": 100.0}]}, "frames": 10}),
            capture_output=True, text=True, check=True,
        )
        p_warn = json.loads(r_warn.stdout)
        self.assertIs(p_warn["always_max"], False)

        r_empty = subprocess.run(
            ["jq", "-c", jq_expr],
            input=json.dumps({"gpu_pstate": {"always_max": False, "states": []}, "frames": 10}),
            capture_output=True, text=True, check=True,
        )
        p_empty = json.loads(r_empty.stdout)
        self.assertIsNone(p_empty["always_max"])

        # Verify synthesis renders WARN for non-empty states + always_max=false and UNKNOWN for empty states
        self._write_score_fixture()
        with open(os.path.join(self.r0, "scale_probe.json"), "w") as f:
            json.dump({
                "ok": True,
                "advisory": True,
                "condition": "day_rain",
                "res_1x": "2560x1440",
                "res_14x": "3584x2016",
                "pixel_ratio": 1.96,
                "gpu_busy_1x_ms": 11.5,
                "gpu_busy_14x_ms": 19.8,
                "gpu_scale_ratio": 1.722,
                "pstate_1x": p_warn,
                "pstate_14x": p_empty,
                "passes": {},
            }, f)
        proc = subprocess.run([DOSSIER, self.target, self.r0, "--synthesize-only"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        with open(os.path.join(self.r0, "dossier.json")) as f:
            dos = json.load(f)
        self.assertEqual(dos["scale_probe"]["pstate_1x_badge"], "WARN (throttled/downclocked)")
        self.assertEqual(dos["scale_probe"]["pstate_14x_badge"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
