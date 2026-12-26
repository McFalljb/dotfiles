#!/usr/bin/env python3
"""Split structural scorecard for perf-swarm (PR 4D).

Two modes keep GPU contention strictly out of worker lanes:

  1) Pure-CPU worker scorecard (ZERO GPU usage, run in Step 6/7 per lane):
       perf_scorecard.py worker --target <target.json> --worktree <wt> --base <ref> --out <json>
           [--cpu-cmd <cmd>] [--shdc <path>] [--no-tests]

     Checks:
       - net_lines (`git diff --numstat <ref>` plus untracked non-session files, excluding .auto/ and autoresearch.*)
       - perf_anticheat.py (hard fail on exit 3)
       - fresh sokol-shdc compile + shader-check.py (hard gate) + report-only metal-stats.py --diff when .glsl changed
       - profiling zone/counter anti-deletion check (FLAG-ONLY: removed core.zone/core.count/zone/count not re-added)
       - CPU-only test suites (remote-suites.sh runs core/world/dev/headless on Linux; local fallback runs
         core/world/headless and marks gfx, gpu-dev, gpu-asset, smoke, and dev (local GPU tests) as "skipped_gpu")

  2) Coordinator lock-gated Metal structural check (run in Step 8 under target.lock before GPU verdict):
       perf_scorecard.py coordinator --target <target.json> --worktree <wt> --base <ref> --out <json>
           [--locked] [--gfx-cmd <cmd>]

     Checks whether .glsl or engine/gfx/ changed since <ref>; if so, runs tests/gfx under target.lock
     (with TMPDIR=/tmp); otherwise records "skipped_unchanged".

Exit: 0 on pass (including flags), 3 on hard failure (anticheat / sokol-shdc / shader-check / test failure),
      75 on lock timeout.
"""
import argparse
import glob
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ANTICHEAT = os.path.join(HERE, "perf_anticheat.py")
SESSION_PREFIXES = (".auto/", "autoresearch.")
GPU_SUITES = ("gfx", "gpu-dev", "gpu-asset", "smoke")
REMOTE_CPU_SUITES = ("core", "world", "dev", "headless")
LOCAL_CPU_SUITES = ("core", "world", "headless")
RE_PROF_CALL = re.compile(r'(?<![.\w])(?:core\.)?(zone_begin|zone|count)\s*\(\s*([^,\)\n]+)')
RE_GAME_SHADER = re.compile(r'^(?:games|templates)/[^/]+/src/shaders/')
RE_PROGRAM = re.compile(r'^\s*@program\b', re.M)
RE_INCLUDE = re.compile(r'^\s*@include\s+(\S+)', re.M)
RE_BYTE_ARRAY = re.compile(r'^(\w+) := \[(\d+)\]u8 \{\n\Z')
RE_HEX_LINE = re.compile(r'^[ \t]*(?:0x[0-9a-fA-F]{2},?[ \t]*)*\n\Z')


def git(wt, *args, check=True):
    r = subprocess.run(["git", "-C", wt, *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def changed_files_since(wt, ref):
    tracked = git(wt, "diff", "--name-only", ref).splitlines()
    untracked = git(wt, "ls-files", "--others", "--exclude-standard").splitlines()
    all_files = sorted({p.strip() for p in tracked + untracked if p.strip() and not p.startswith(SESSION_PREFIXES)})
    return all_files


def diff_numstat(wt, ref):
    added = 0
    removed = 0
    out = git(wt, "diff", "--numstat", ref, "--", ".", ":(exclude).auto", ":(exclude)autoresearch.*")
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        a_s, r_s = parts[0], parts[1]
        if a_s.isdigit():
            added += int(a_s)
        if r_s.isdigit():
            removed += int(r_s)
    untracked = [
        p.strip()
        for p in git(wt, "ls-files", "--others", "--exclude-standard").splitlines()
        if p.strip() and not p.strip().startswith(SESSION_PREFIXES)
    ]
    for rel in untracked:
        full = os.path.join(wt, rel)
        try:
            with open(full, "rb") as f:
                raw = f.read()
            if b"\x00" not in raw:
                added += len(raw.splitlines())
        except OSError:
            pass
    return {"added": added, "removed": removed, "net_lines": added - removed}


def _strip_line_comment(line):
    """Strip trailing // comment outside double quotes."""
    in_quote = False
    esc = False
    for i, ch in enumerate(line):
        if esc:
            esc = False
            continue
        if ch == "\\" and in_quote:
            esc = True
        elif ch == '"':
            in_quote = not in_quote
        elif not in_quote and ch == "/" and i + 1 < len(line) and line[i + 1] == "/":
            return line[:i]
    return line


def _norm_prof_arg(raw):
    s = raw.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        return s[1:-1]
    return s


def scan_removed_prof_calls(wt, ref):
    """Flag-only anti-deletion check for core.zone/core.count and in-core zone/count calls.

    Catches string-literal and variable-arg calls while ignoring // comment lines and unrelated pkg.count(...) calls.
    Returns (removed_items, flags) for calls removed and not re-added in the same diff.
    """
    diff_text = git(wt, "diff", "-U0", ref, "--", ".", ":(exclude).auto", ":(exclude)autoresearch.*")
    cur_file = None
    removed = []  # list of (kind, name, file)
    added_keys = set()  # set of (kind, name)

    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            cur_file = line[6:] if line.startswith("+++ b/") else None
            continue
        if line.startswith("--- "):
            continue
        if line.startswith("+") and not line.startswith("+++"):
            body = line[1:]
            if body.lstrip().startswith("//"):
                continue
            code = _strip_line_comment(body)
            for kind, raw_arg in RE_PROF_CALL.findall(code):
                added_keys.add((kind, _norm_prof_arg(raw_arg)))
        elif line.startswith("-") and not line.startswith("---"):
            body = line[1:]
            if body.lstrip().startswith("//"):
                continue
            code = _strip_line_comment(body)
            for kind, raw_arg in RE_PROF_CALL.findall(code):
                removed.append((kind, _norm_prof_arg(raw_arg), cur_file or "<unknown>"))

    seen = set()
    deleted = []
    flags = []
    for kind, name, path in removed:
        key = (kind, name)
        if key in added_keys or key in seen:
            continue
        seen.add(key)
        deleted.append({"kind": kind, "name": name, "file": path})
        flags.append(
            f"removed profiling {kind} {name!r} in {path} (requires reviewer justification if pass was not deleted)"
        )
    return deleted, flags


def is_gfx_or_shader(path):
    return is_shader_source(path) or path.startswith("engine/gfx/")


def find_shdc(wt, override=None):
    if override:
        return override if os.path.isfile(override) and os.access(override, os.X_OK) else None
    sysname, machine = platform.system(), platform.machine()
    if sysname == "Linux" and machine == "x86_64":
        sub = "linux"
    elif sysname == "Linux" and machine in ("aarch64", "arm64"):
        sub = "linux_arm64"
    else:
        sub = "osx_arm64"
    cand = os.path.join(wt, "third_party", "sokol-tools-bin", "bin", sub, "sokol-shdc")
    return cand if os.path.isfile(cand) and os.access(cand, os.X_OK) else None


def split_odin_shader_bins(odin_path, stem):
    """Extract inline sokol-shdc `[N]u8 { 0x.. }` byte arrays into `<stem>.<name>.bin` + `#load(...)`
    matching keel/build.sh `shader_bins()` so `scripts/shader-check.py` accepts fresh `sokol-shdc` outputs."""
    d = os.path.dirname(odin_path)
    with open(odin_path, encoding="utf-8", errors="replace") as f:
        src_lines = f.readlines()

    out_lines = []
    names = set()
    i = 0
    n_lines = len(src_lines)
    while i < n_lines:
        line = src_lines[i]
        m = RE_BYTE_ARRAY.match(line)
        if m:
            name, want_len = m.group(1), int(m.group(2))
            raw = []
            j = i + 1
            closed = False
            ok = True
            while j < n_lines:
                l = src_lines[j]
                if l == "}\n" or l == "}":
                    closed = True
                    j += 1
                    break
                if not RE_HEX_LINE.match(l if l.endswith("\n") else l + "\n"):
                    ok = False
                    break
                raw.append(l)
                j += 1
            if closed and ok and raw:
                hex_str = re.sub(r"[^0-9a-fA-F]", "", "".join(raw).replace("0x", "").replace("0X", ""))
                blob = bytes.fromhex(hex_str)
                if len(blob) == want_len:
                    bin_name = f"{stem}.{name}.bin"
                    with open(os.path.join(d, bin_name), "wb") as bf:
                        bf.write(blob)
                    names.add(name)
                    out_lines.append(f'{name} := #load("{bin_name}")\n')
                    i = j
                    continue
        out_lines.append(line)
        i += 1

    if names:
        rewritten = []
        for l in out_lines:
            if "transmute(cstring)&" in l:
                l = re.sub(
                    r"transmute\(cstring\)&(\w+)",
                    lambda mm: f"cstring(raw_data({mm.group(1)}))" if mm.group(1) in names else mm.group(0),
                    l,
                )
            rewritten.append(l)
        with open(odin_path, "w", encoding="utf-8") as f:
            f.writelines(rewritten)


def is_shader_source(rel):
    return rel.endswith(".glsl") or (rel.endswith(".inc") and "/shaders/" in f"/{rel}")


def is_game_shader(rel):
    return bool(RE_GAME_SHADER.match(rel))


def resolve_program_glsls(wt, changed_shaders):
    """Map changed shader files (.glsl / .inc) to root @program .glsl files, matching keel/build.sh:862-864:
    any file @include'd by a sibling .glsl (even if it declares @program, like water.glsl inside lit.glsl) is
    compiled only via its top-level root includer(s), never standalone."""
    programs = set()
    by_dir = {}
    for rel in changed_shaders:
        if is_game_shader(rel):
            continue
        by_dir.setdefault(os.path.dirname(rel), []).append(rel)

    for d, rels in sorted(by_dir.items()):
        abs_d = os.path.join(wt, d) if d else wt
        entries = []
        included_names = set()
        by_rel = {}
        for p in sorted(glob.glob(os.path.join(abs_d, "*.glsl"))):
            rel_p = os.path.relpath(p, wt)
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    txt = f.read()
            except OSError:
                continue
            incs = {os.path.basename(x) for x in RE_INCLUDE.findall(txt)}
            included_names |= incs
            item = (rel_p, os.path.basename(rel_p), bool(RE_PROGRAM.search(txt)), incs)
            entries.append(item)
            by_rel[rel_p] = item

        queue = set()
        seen = set()
        for rel in rels:
            base = os.path.basename(rel)
            item = by_rel.get(rel)
            if item is not None and base not in included_names and item[2]:
                programs.add(rel)
            else:
                queue.add(base)

        while queue - seen:
            cur = sorted(queue - seen)[0]
            seen.add(cur)
            for rel_p, base_p, has_prog, incs in entries:
                if cur in incs:
                    if base_p in included_names:
                        queue.add(base_p)
                    elif has_prog:
                        programs.add(rel_p)
                    else:
                        queue.add(base_p)

    return sorted(programs)


def _extract_git_dirs(wt, ref, rel_dirs, dest_dir):
    dirs = sorted({d for d in rel_dirs if d})
    if not dirs:
        return False
    r = subprocess.run(["git", "-C", wt, "archive", ref, "--", *dirs], capture_output=True)
    if r.returncode != 0 or not r.stdout:
        return False
    os.makedirs(dest_dir, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(r.stdout), mode="r:*") as tf:
        for member in tf.getmembers():
            # Safe extraction inside dest_dir
            norm = os.path.normpath(member.name)
            if norm.startswith("..") or os.path.isabs(norm):
                continue
            target = os.path.join(dest_dir, norm)
            if member.isdir():
                os.makedirs(target, exist_ok=True)
            elif member.isfile():
                os.makedirs(os.path.dirname(target), exist_ok=True)
                src_f = tf.extractfile(member)
                if src_f is not None:
                    with open(target, "wb") as out_f:
                        shutil.copyfileobj(src_f, out_f)
    return True


def run_anticheat(target_doc, wt, ref, tmp_dir):
    t_copy = dict(target_doc)
    t_copy["worktree"] = wt
    t_path = os.path.join(tmp_dir, "target.json")
    out_path = os.path.join(tmp_dir, "anticheat.json")
    with open(t_path, "w") as f:
        json.dump(t_copy, f)
    proc = subprocess.run(
        [sys.executable, ANTICHEAT, "--target", t_path, "--base", ref, "--out", out_path],
        capture_output=True, text=True,
    )
    data = {"files": [], "vendor": [], "fails": [], "flags": []}
    if os.path.exists(out_path):
        with open(out_path) as f:
            data = json.load(f)
    elif proc.returncode != 0:
        data["fails"].append(f"perf_anticheat exited {proc.returncode}: {(proc.stderr or proc.stdout).strip()[:200]}")
    data["ok"] = proc.returncode == 0 and not data.get("fails")
    data["exit_code"] = proc.returncode
    return data


def run_shader_checks(wt, ref, changed_files, tmp_dir, shdc_override=None):
    changed_glsl = [p for p in changed_files if is_shader_source(p)]
    if not changed_glsl:
        return (
            {"status": "skipped_unchanged", "ok": True, "changed_shaders": []},
            {"status": "skipped_unchanged", "report_only": True, "changed_shaders": []},
        )

    game_shaders = [p for p in changed_glsl if is_game_shader(p)]
    engine_shaders = [p for p in changed_glsl if not is_game_shader(p)]
    programs = resolve_program_glsls(wt, engine_shaders)
    shdc = find_shdc(wt, shdc_override)

    # 1) Fresh sokol-shdc compile + shader-check.py (HARD GATE — never silently pass when engine shaders changed!)
    sc_res = {"changed_shaders": changed_glsl, "program_shaders": programs, "ok": False}
    if game_shaders:
        sc_res["skipped_game_shaders"] = game_shaders
    if not engine_shaders:
        sc_res["status"] = "skipped_game_shaders"
        sc_res["ok"] = True
        return sc_res, {
            "status": "skipped_game_shaders",
            "report_only": True,
            "changed_shaders": changed_glsl,
            "skipped_game_shaders": game_shaders,
        }
    if not shdc:
        sc_res["status"] = "failed"
        sc_res["error"] = "sokol-shdc not found (cannot validate changed .glsl shaders)"
        return sc_res, {"status": "unavailable", "report_only": True, "changed_shaders": changed_glsl,
                        "error": "sokol-shdc not found"}

    sc_script = os.path.join(wt, "scripts", "shader-check.py")
    if not programs:
        sc_res["status"] = "skipped_no_programs"
        sc_res["ok"] = True
    elif not os.path.isfile(sc_script):
        sc_res["status"] = "failed"
        sc_res["error"] = f"shader-check.py not found at {sc_script}"
    else:
        head_odin_dir = os.path.join(tmp_dir, "head_odin")
        os.makedirs(head_odin_dir, exist_ok=True)
        odin_outs = []
        compile_err = None
        for idx, rel in enumerate(programs):
            stem = os.path.splitext(os.path.basename(rel))[0]
            sub_dir = os.path.join(head_odin_dir, f"s{idx}")
            os.makedirs(sub_dir, exist_ok=True)
            odin_out = os.path.join(sub_dir, f"{stem}.odin")
            r = subprocess.run(
                [shdc, "-i", os.path.join(wt, rel), "-o", odin_out,
                 "-l", "metal_macos:wgsl:hlsl5:glsl430", "-f", "sokol_odin", "--no-log-cmdline"],
                capture_output=True, text=True, cwd=wt,
            )
            if r.returncode != 0 or not os.path.isfile(odin_out):
                compile_err = {
                    "shader": rel,
                    "exit_code": r.returncode,
                    "output_tail": "\n".join((r.stdout + "\n" + r.stderr).strip().splitlines()[-15:]),
                }
                break
            split_odin_shader_bins(odin_out, stem)
            odin_outs.append(odin_out)

        if compile_err:
            sc_res["status"] = "failed"
            sc_res["ok"] = False
            sc_res["exit_code"] = compile_err["exit_code"]
            sc_res["error"] = f"sokol-shdc failed on {compile_err['shader']}"
            sc_res["output_tail"] = compile_err["output_tail"]
        else:
            r = subprocess.run([sys.executable, "-I", sc_script, *odin_outs], capture_output=True, text=True, cwd=wt)
            sc_res["status"] = "passed" if r.returncode == 0 else "failed"
            sc_res["ok"] = r.returncode == 0
            sc_res["exit_code"] = r.returncode
            sc_res["checked_shaders"] = programs
            if r.returncode != 0:
                sc_res["output_tail"] = "\n".join((r.stdout + "\n" + r.stderr).strip().splitlines()[-15:])

    # 2) Fresh sokol-shdc -f bare Metal compile + metal-stats.py --diff (REPORT-ONLY, never a hard fail)
    ms_script = os.path.join(wt, "scripts", "metal-stats.py")
    diff_res = {"changed_shaders": changed_glsl, "program_shaders": programs, "report_only": True}
    if not programs:
        diff_res["status"] = "skipped_no_programs"
        return sc_res, diff_res
    if not os.path.isfile(ms_script):
        diff_res["status"] = "skipped_missing_script"
        return sc_res, diff_res

    base_src_dir = os.path.join(tmp_dir, "base_src")
    base_metal_dir = os.path.join(tmp_dir, "base_metal")
    head_metal_dir = os.path.join(tmp_dir, "head_metal")
    os.makedirs(base_metal_dir, exist_ok=True)
    os.makedirs(head_metal_dir, exist_ok=True)

    _extract_git_dirs(wt, ref, [os.path.dirname(rel) for rel in programs], base_src_dir)

    base_compiled = 0
    head_compiled = 0
    compile_warnings = []
    for idx, rel in enumerate(programs):
        stem = os.path.splitext(os.path.basename(rel))[0]
        # Avoid filename collision if two directories share a stem
        out_prefix = stem if sum(os.path.splitext(os.path.basename(p))[0] == stem for p in programs) == 1 else f"{stem}_{idx}"
        base_in = os.path.join(base_src_dir, rel)
        if os.path.isfile(base_in):
            rb = subprocess.run(
                [shdc, "-i", base_in, "-o", os.path.join(base_metal_dir, out_prefix),
                 "-l", "metal_macos", "-f", "bare", "--no-log-cmdline"],
                capture_output=True, text=True, cwd=base_src_dir,
            )
            if rb.returncode == 0:
                base_compiled += 1
            else:
                compile_warnings.append(f"base bare compile failed for {rel}")
        head_in = os.path.join(wt, rel)
        if os.path.isfile(head_in):
            rh = subprocess.run(
                [shdc, "-i", head_in, "-o", os.path.join(head_metal_dir, out_prefix),
                 "-l", "metal_macos", "-f", "bare", "--no-log-cmdline"],
                capture_output=True, text=True, cwd=wt,
            )
            if rh.returncode == 0:
                head_compiled += 1
            else:
                compile_warnings.append(f"head bare compile failed for {rel}")

    if compile_warnings:
        diff_res["warnings"] = compile_warnings

    def analyze_metal_dir(dir_path, out_json):
        metals = glob.glob(os.path.join(dir_path, "*.metal"))
        if not metals:
            with open(out_json, "w") as f:
                json.dump({"tool_version": 1, "arch": None, "shaders": []}, f)
            return True, None
        last_err = None
        for extra in (["--native"], []):
            r = subprocess.run(
                [sys.executable, ms_script, *extra, "--json", "--dir", dir_path, "--out", out_json],
                capture_output=True, text=True, cwd=wt,
            )
            if r.returncode == 0 and os.path.isfile(out_json):
                return True, None
            last_err = (r.stderr or r.stdout).strip()[:200]
        return False, last_err

    if base_compiled == 0 and head_compiled == 0:
        diff_res["status"] = "unavailable"
        diff_res["error"] = "no bare Metal outputs compiled"
        return sc_res, diff_res

    base_json = os.path.join(tmp_dir, "base_metal.json")
    head_json = os.path.join(tmp_dir, "head_metal.json")
    diff_json = os.path.join(tmp_dir, "diff_metal.json")
    ok_b, err_b = analyze_metal_dir(base_metal_dir, base_json)
    ok_h, err_h = analyze_metal_dir(head_metal_dir, head_json)
    if ok_b and ok_h:
        rd = subprocess.run(
            [sys.executable, ms_script, "--diff", base_json, head_json, "--json", "--out", diff_json],
            capture_output=True, text=True, cwd=wt,
        )
        if rd.returncode == 0 and os.path.isfile(diff_json):
            with open(diff_json) as f:
                diff_res["diff"] = json.load(f)
            diff_res["status"] = "ok"
        else:
            diff_res["status"] = "unavailable"
            diff_res["error"] = (rd.stderr or rd.stdout).strip()[:200]
    else:
        diff_res["status"] = "unavailable"
        diff_res["error"] = err_b or err_h or "metal-stats failed"

    return sc_res, diff_res


def resolve_cpu_test_plan(wt, target, explicit_cmd=None, remote_script="/tmp/grid-scripts/remote-suites.sh"):
    """Select GPU-free CPU test command, suite list, and skipped GPU suites map.

    Local fallback excludes `dev` because `build.sh --suite dev` executes Metal `gpu-dev` device tests.
    """
    gpu_map = {s: "skipped_gpu" for s in GPU_SUITES}
    if explicit_cmd:
        return explicit_cmd, LOCAL_CPU_SUITES, gpu_map
    if isinstance(target.get("checks"), dict) and target["checks"].get("cpu_test_cmd"):
        return target["checks"]["cpu_test_cmd"].replace("{worktree}", wt), LOCAL_CPU_SUITES, gpu_map
    if remote_script and os.path.isfile(remote_script) and os.access(remote_script, os.X_OK):
        return f"{remote_script} {wt} {' '.join(REMOTE_CPU_SUITES)}", REMOTE_CPU_SUITES, gpu_map
    gpu_map["dev (local GPU tests)"] = "skipped_gpu"
    return f"TMPDIR=/tmp devbox run -- ./build.sh test --suite {','.join(LOCAL_CPU_SUITES)}", LOCAL_CPU_SUITES, gpu_map


def run_shell(cmd, cwd, extra_env=None):
    env = dict(os.environ)
    env.setdefault("TMPDIR", "/tmp")
    if extra_env:
        env.update(extra_env)
    t0 = time.monotonic()
    r = subprocess.run(["bash", "-c", cmd], cwd=cwd, env=env, capture_output=True, text=True)
    dt = round(time.monotonic() - t0, 2)
    combined = (r.stdout + "\n" + r.stderr).strip().splitlines()
    return {
        "cmd": cmd,
        "ok": r.returncode == 0,
        "exit_code": r.returncode,
        "seconds": dt,
        "output_tail": "\n".join(combined[-25:]),
    }


def cmd_worker(a):
    with open(a.target) as f:
        target = json.load(f)
    wt = os.path.abspath(a.worktree)
    ref = a.base
    changed = changed_files_since(wt, ref)
    lines_info = diff_numstat(wt, ref)
    removed_prof, prof_flags = scan_removed_prof_calls(wt, ref)

    with tempfile.TemporaryDirectory(prefix="perf-scorecard-") as tmp:
        ac = run_anticheat(target, wt, ref, tmp)
        sc_res, ms_diff = run_shader_checks(wt, ref, changed, tmp, shdc_override=a.shdc)

    cpu_cmd, suites, gpu_suites = resolve_cpu_test_plan(wt, target, explicit_cmd=a.cpu_cmd)

    if a.no_tests:
        cpu_tests = {"status": "skipped_no_tests", "ok": True, "suites": list(suites)}
    else:
        tr = run_shell(cpu_cmd, cwd=wt, extra_env={"TMPDIR": "/tmp"})
        cpu_tests = dict(tr, status="passed" if tr["ok"] else "failed", suites=list(suites))

    fails = []
    flags = []
    for f_msg in ac.get("fails") or []:
        fails.append(f"anticheat: {f_msg}")
    for fl_msg in ac.get("flags") or []:
        flags.append(f"anticheat: {fl_msg}")
    flags.extend(prof_flags)

    if not sc_res.get("ok", True):
        detail = sc_res.get("error") or f"exit {sc_res.get('exit_code')}"
        fails.append(f"shader-check failed ({detail})")
    if sc_res.get("skipped_game_shaders"):
        flags.append(f"game shader(s) require build.sh validation: {', '.join(sc_res['skipped_game_shaders'])}")
    if sc_res.get("status") == "skipped_no_programs":
        flags.append(f"changed shader(s) resolved to no root @program: {', '.join(sc_res.get('changed_shaders') or [])}")
    if not cpu_tests.get("ok", True):
        fails.append(f"cpu tests failed (exit {cpu_tests.get('exit_code')})")

    result = {
        "mode": "worker",
        "worktree": wt,
        "base": ref,
        "ok": len(fails) == 0,
        "net_lines": lines_info["net_lines"],
        "diff_lines": lines_info,
        "changed_files": changed,
        "anticheat": ac,
        "shader_check": sc_res,
        "shader_diff": ms_diff,
        "removed_profiling_calls": removed_prof,
        "cpu_tests": cpu_tests,
        "gpu_suites": gpu_suites,
        "fails": fails,
        "flags": flags,
    }
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w") as f:
            json.dump(result, f, indent=2)
            f.write("\n")

    for fl in flags:
        print(f"FLAG  scorecard: {fl}")
    for fm in fails:
        print(f"FAIL  scorecard: {fm}")
    print(
        f"SCORECARD worker {'PASS' if result['ok'] else 'FAIL'}: "
        f"net_lines={result['net_lines']:+d}, files={len(changed)}, "
        f"cpu_tests={cpu_tests['status']}, gpu_suites=skipped_gpu, "
        f"shader_diff={ms_diff['status']}, fails={len(fails)}, flags={len(flags)}"
    )
    sys.exit(0 if result["ok"] else 3)


def cmd_coordinator(a):
    with open(a.target) as f:
        target = json.load(f)
    wt = os.path.abspath(a.worktree)
    ref = a.base

    lock = target.get("lock")
    if not a.locked and lock and shutil.which("lockf"):
        wait_s = str((target.get("quiet") or {}).get("wait_s", 900))
        reexec = [
            "lockf", "-k", "-t", wait_s, lock,
            sys.executable, os.path.abspath(__file__),
            "coordinator", "--target", os.path.abspath(a.target),
            "--worktree", wt, "--base", ref, "--locked",
        ]
        if a.out:
            reexec += ["--out", os.path.abspath(a.out)]
        if a.gfx_cmd:
            reexec += ["--gfx-cmd", a.gfx_cmd]
        r = subprocess.run(reexec)
        code = 75 if r.returncode == 73 else r.returncode
        sys.exit(code)

    changed = changed_files_since(wt, ref)
    gfx_changed = [p for p in changed if is_gfx_or_shader(p)]
    fails, flags = [], []

    if not gfx_changed:
        result = {
            "mode": "coordinator",
            "worktree": wt,
            "base": ref,
            "ok": True,
            "status": "skipped_unchanged",
            "gfx_changed_files": [],
            "fails": [],
            "flags": [],
        }
    else:
        gfx_cmd = a.gfx_cmd
        if not gfx_cmd and isinstance(target.get("checks"), dict) and target["checks"].get("gfx_test_cmd"):
            gfx_cmd = target["checks"]["gfx_test_cmd"].replace("{worktree}", wt)
        if not gfx_cmd:
            gfx_cmd = "TMPDIR=/tmp devbox run -- ./build.sh test --suite gfx"
        tr = run_shell(gfx_cmd, cwd=wt, extra_env={"TMPDIR": "/tmp"})
        if not tr["ok"]:
            fails.append(f"tests/gfx failed (exit {tr['exit_code']})")
        result = {
            "mode": "coordinator",
            "worktree": wt,
            "base": ref,
            "ok": tr["ok"],
            "status": "passed" if tr["ok"] else "failed",
            "gfx_changed_files": gfx_changed,
            "gfx_tests": tr,
            "fails": fails,
            "flags": flags,
        }

    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w") as f:
            json.dump(result, f, indent=2)
            f.write("\n")

    for fm in fails:
        print(f"FAIL  scorecard-coordinator: {fm}")
    print(
        f"SCORECARD coordinator {'PASS' if result['ok'] else 'FAIL'}: "
        f"status={result['status']}, gfx_changed={len(gfx_changed)}"
    )
    sys.exit(0 if result["ok"] else 3)


def main():
    ap = argparse.ArgumentParser(description="Split structural scorecard (worker CPU-only + coordinator Metal gfx check).")
    sub = ap.add_subparsers(dest="mode", required=True)

    w = sub.add_parser("worker", help="Pure-CPU worker scorecard (ZERO GPU usage).")
    w.add_argument("--target", required=True)
    w.add_argument("--worktree", required=True)
    w.add_argument("--base", required=True)
    w.add_argument("--out")
    w.add_argument("--cpu-cmd", help="Override CPU-only test command.")
    w.add_argument("--shdc", help="Override sokol-shdc binary path (for testing).")
    w.add_argument("--no-tests", action="store_true", help="Skip running CPU test suites (for fast static checks/unit tests).")

    c = sub.add_parser("coordinator", help="Coordinator lock-gated Metal tests/gfx check.")
    c.add_argument("--target", required=True)
    c.add_argument("--worktree", required=True)
    c.add_argument("--base", required=True)
    c.add_argument("--out")
    c.add_argument("--locked", action="store_true", help="Caller already holds target.lock.")
    c.add_argument("--gfx-cmd", help="Override Metal gfx test command.")

    a = ap.parse_args()
    if a.mode == "worker":
        cmd_worker(a)
    else:
        cmd_coordinator(a)


if __name__ == "__main__":
    main()
