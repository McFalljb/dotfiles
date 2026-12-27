#!/usr/bin/env python3
"""Split structural scorecard: worker (pure CPU, zero GPU) and coordinator (lock-gated).

    scorecard.py worker --target target.json --worktree <wt> --base <ref> --out <json>
    scorecard.py coordinator --target target.json --worktree <wt> --base <ref> --out <json>

Parallel-safe (uses per-invocation temp files). Coordinator acquires the machine-wide lock
via lock_exec.py and invokes Keel's real `--suite gfx` test flag when graphics files change.
Exit 0 clean, 3 hard anti-cheat or structural failure, 75 lock contention.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SLEEP_PAT = re.compile(r"\b(time\.sleep|sleep\s*\(|std::thread::sleep|os\.sleep)\b")


def run(cmd, cwd=None, timeout=180):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def git_changed(wt, ref):
    rc, out, _ = run(["git", "-C", wt, "diff", "--name-only", ref])
    files = set(out.splitlines()) if rc == 0 else set()
    rc2, out2, _ = run(["git", "-C", wt, "ls-files", "--others", "--exclude-standard"])
    if rc2 == 0:
        files.update(out2.splitlines())
    return sorted(f for f in files if f and not f.startswith((".auto/", ".perf/")))


def git_numstat(wt, ref):
    rc, out, _ = run(["git", "-C", wt, "diff", "--numstat", ref])
    added = deleted = 0
    if rc == 0:
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
                added += int(parts[0])
                deleted += int(parts[1])
    return added, deleted, added - deleted


def check_deleted_instrumentation_and_test_sleeps(wt, ref):
    rc, diff, _ = run(["git", "-C", wt, "diff", "-U0", ref])
    flags = []
    cur = None
    removed_zones = 0
    sleep_hits = []
    if rc == 0:
        for line in diff.splitlines():
            if line.startswith("+++ b/"):
                cur = line[6:]
            elif line.startswith("-") and not line.startswith("---"):
                if "core.zone(" in line or "core.count(" in line or "profile_zone(" in line:
                    removed_zones += 1
            elif line.startswith("+") and not line.startswith("+++") and cur:
                if ("test" in cur.lower()) and SLEEP_PAT.search(line):
                    sleep_hits.append(f"{cur}: {line[1:].strip()[:70]}")
    rc2, untracked, _ = run(["git", "-C", wt, "ls-files", "--others", "--exclude-standard"])
    if rc2 == 0:
        for rel in untracked.splitlines():
            if not rel or rel.startswith((".auto/", ".perf/")) or "test" not in rel.lower():
                continue
            try:
                with open(os.path.join(wt, rel), errors="replace") as f:
                    for row in f:
                        if SLEEP_PAT.search(row):
                            sleep_hits.append(f"{rel}: {row.strip()[:70]}")
                            break
            except OSError:
                pass
    if removed_zones:
        flags.append(f"removed {removed_zones} profiling zone/counter line(s) — verify instrumentation wasn't stripped")
    if sleep_hits:
        flags.append(f"added sleep in test file ({len(sleep_hits)} hit(s)): {sleep_hits[0]}")
    return flags


def find_generated_shader_outputs(wt, changed_files):
    """Locate generated sokol-shdc .odin shader files corresponding to changed files."""
    outs = []
    for f in changed_files:
        full = os.path.join(wt, f)
        if f.endswith(".odin") and os.path.isfile(full):
            try:
                with open(full, errors="replace") as fh:
                    head = fh.read(1024)
                if "sokol-shdc" in head or "shader_desc" in head:
                    outs.append(f)
            except OSError:
                pass
        elif f.endswith(".glsl"):
            stem = os.path.splitext(f)[0]
            for cand in (stem + ".odin", stem + "_shader.odin", stem + "_shd.odin"):
                if os.path.isfile(os.path.join(wt, cand)) and cand not in outs:
                    outs.append(cand)
    return sorted(set(outs))


def cmd_worker(a):
    with open(a.target) as f:
        t = json.load(f)
    wt = os.path.abspath(a.worktree)
    out_dir = os.path.dirname(os.path.abspath(a.out))
    os.makedirs(out_dir, exist_ok=True)

    # Per-invocation temp dir prevents parallel workers in lanes/ from colliding.
    with tempfile.TemporaryDirectory(prefix="scorecard-", dir=out_dir) as tmpd:
        tmp_t_path = os.path.join(tmpd, "target.json")
        with open(tmp_t_path, "w") as f:
            json.dump(dict(t, worktree=wt), f)
        ac_out = os.path.join(tmpd, "anticheat.json")
        ac_rc, _, ac_stderr = run([sys.executable, os.path.join(HERE, "anticheat.py"), "--target", tmp_t_path, "--base", a.base, "--out", ac_out])
        if os.path.exists(ac_out):
            with open(ac_out) as f:
                ac = json.load(f)
        else:
            ac = {"fails": [ac_stderr.strip() or "anticheat failed"], "flags": []}

    added, deleted, net = git_numstat(wt, a.base)
    files = git_changed(wt, a.base)
    flags = list(ac.get("flags") or [])
    fails = list(ac.get("fails") or [])
    flags.extend(check_deleted_instrumentation_and_test_sleeps(wt, a.base))
    if net > 300:
        flags.append(f"net_lines +{net} (>300): trigger simplifier pass during review")

    shader_check = os.path.join(wt, "scripts", "shader-check.py")
    shader_status = "skipped_missing"
    if os.path.exists(shader_check) and any(f.endswith((".glsl", ".odin", ".wgsl", ".metal", ".hlsl", ".slang")) for f in files):
        gen_shd = find_generated_shader_outputs(wt, files)
        if gen_shd:
            rc, sout, serr = run([sys.executable, shader_check, *gen_shd], cwd=wt)
            shader_status = "passed" if rc == 0 else "failed"
            if rc != 0:
                fails.append(f"shader-check.py failed: {(serr or sout).strip()[:200]}")
        else:
            shader_status = "skipped_no_generated_shaders"

    report = {
        "phase": "worker",
        "worktree": wt,
        "base": a.base,
        "files": files,
        "added": added,
        "deleted": deleted,
        "net_lines": net,
        "shader_check": shader_status,
        "gpu_suites": "skipped_gpu",
        "fails": fails,
        "flags": flags,
        "clean": len(fails) == 0 and ac_rc == 0,
    }
    with open(a.out, "w") as f:
        json.dump(report, f, indent=1)
    for fl in flags:
        print(f"FLAG  scorecard: {fl}")
    for fa in fails:
        print(f"GATE  scorecard: {fa}")
    print(f"SCORECARD worker: {'clean' if report['clean'] else 'FAILED'} ({len(files)} files, +{added}/-{deleted} net {net:+d}, {len(flags)} flag(s))")
    sys.exit(0 if report["clean"] else 3)


def cmd_coordinator(a):
    with open(a.target) as f:
        t = json.load(f)
    wt = os.path.abspath(a.worktree)
    lock = t.get("lock", "/tmp/keel-perf.lock")
    wait_s = str((t.get("quiet") or {}).get("wait_s", 900))
    files = git_changed(wt, a.base)
    gfx_changed = any(
        f.endswith((".glsl", ".wgsl", ".metal", ".hlsl", ".slang"))
        or f.startswith(("engine/gfx/", "src/gpu_"))
        for f in files
    )
    fails, flags = [], []
    status = "skipped_unchanged"
    lock_rc = 0

    if gfx_changed:
        if os.path.exists(os.path.join(wt, "build.sh")) and os.path.isdir(os.path.join(wt, "tests", "gfx")):
            rc, sout, serr = run([
                sys.executable, os.path.join(HERE, "lock_exec.py"), lock, wait_s, "--",
                "bash", "-c", "devbox run -- ./build.sh test --suite gfx",
            ], cwd=wt, timeout=int(float(wait_s)) + 240)
            if rc == 75:
                lock_rc = 75
                status = "lock_contention"
            else:
                status = "passed" if rc == 0 else "failed"
                if rc != 0:
                    fails.append(f"test --suite gfx failed: {(serr or sout).strip()[-300:]}")
        else:
            status = "skipped_no_gfx_suite"

    report = {
        "phase": "coordinator",
        "worktree": wt,
        "base": a.base,
        "gfx_changed": gfx_changed,
        "gfx_suite": status,
        "fails": fails,
        "flags": flags,
        "clean": len(fails) == 0 and lock_rc == 0,
    }
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump(report, f, indent=1)
    if lock_rc == 75:
        print("GATE  scorecard(coordinator): machine lock contention (exit 75)")
        sys.exit(75)
    for fa in fails:
        print(f"GATE  scorecard(coordinator): {fa}")
    print(f"SCORECARD coordinator: {'clean' if report['clean'] else 'FAILED'} (gfx_suite={status})")
    sys.exit(0 if report["clean"] else 3)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("worker", "coordinator"):
        p = sub.add_parser(name)
        p.add_argument("--target", required=True)
        p.add_argument("--worktree", required=True)
        p.add_argument("--base", required=True)
        p.add_argument("--out", required=True)
    a = ap.parse_args()
    cmd_worker(a) if a.cmd == "worker" else cmd_coordinator(a)


if __name__ == "__main__":
    main()
