#!/usr/bin/env python3
"""Static anti-cheat gate for game-perf-loop.

    anticheat.py --target target.json [--base <ref>] [--gate-sums <file>] [--out <json>]

Inspects modified and untracked files in target.worktree (since --base or HEAD):
- FAILS (exit 3) on protected paths, bench-aware fail_patterns, missing --gate-sums file,
  or drifted gate checksums.
- FLAGS (exit 0 with warnings) quality-lever flag_patterns and vendor path edits.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys

SESSION_PREFIXES = (".auto/", ".perf/")


def git(wt, *args):
    return subprocess.run(["git", "-C", wt, *args], capture_output=True, text=True, check=True).stdout


def matches(path, globs):
    return any(fnmatch.fnmatch(path, g) or fnmatch.fnmatch(path, g.replace("**/", "")) for g in globs)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--target", required=True)
    ap.add_argument("--base")
    ap.add_argument("--gate-sums")
    ap.add_argument("--out")
    a = ap.parse_args()

    with open(a.target) as f:
        t = json.load(f)
    wt = t["worktree"]
    ref = a.base or "HEAD"

    changed = set(git(wt, "diff", "--name-only", ref).splitlines())
    untracked = [
        n for n in git(wt, "ls-files", "--others", "--exclude-standard").splitlines()
        if n and not n.startswith(SESSION_PREFIXES)
    ]
    names = sorted(n for n in (changed | set(untracked)) if n and not n.startswith(SESSION_PREFIXES))

    fails, flags = [], []
    for n in names:
        if matches(n, t.get("protected") or []):
            fails.append(f"protected path changed: {n}")

    vendor = [n for n in names if matches(n, t.get("vendor") or [])]
    for n in vendor:
        flags.append(f"vendor path changed: {n}")

    added = []
    cur_path = None
    for line in git(wt, "diff", "-U0", ref, "--", ".").splitlines():
        if line.startswith("+++ "):
            cur_path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("+") and not line.startswith("+++") and cur_path and not cur_path.startswith(SESSION_PREFIXES):
            added.append((cur_path, line[1:]))

    for n in untracked:
        try:
            with open(os.path.join(wt, n), errors="replace") as f:
                added.extend((n, row.rstrip("\n")) for row in f)
        except OSError:
            pass

    ac = t.get("anticheat") or {}
    for pat in ac.get("fail_patterns") or []:
        hit = [(p, s) for p, s in added if re.search(pat, s)]
        if hit:
            fails.append(f"added bench-aware code (/{pat}/): {hit[0][0]}: {hit[0][1].strip()[:90]}")

    for pat in ac.get("flag_patterns") or []:
        hit = [(p, s) for p, s in added if re.search(pat, s, re.I)]
        if hit:
            flags.append(f"touches quality lever (/{pat}/), {len(hit)} line(s): {hit[0][0]}: {hit[0][1].strip()[:80]}")

    if a.gate_sums:
        if not os.path.exists(a.gate_sums):
            fails.append(f"gate checksum manifest missing: {a.gate_sums}")
        else:
            root = os.path.dirname(os.path.abspath(a.gate_sums))
            checked = 0
            with open(a.gate_sums) as f:
                for row in f:
                    row = row.strip()
                    if not row:
                        continue
                    want, rel = row.split(None, 1)
                    rel = rel.strip()
                    checked += 1
                    try:
                        with open(os.path.join(root, rel), "rb") as g:
                            got = hashlib.sha256(g.read()).hexdigest()
                    except OSError:
                        got = "missing"
                    if got != want:
                        fails.append(f"gate file changed since setup: {rel}")
            if checked == 0:
                fails.append(f"gate checksum manifest is empty: {a.gate_sums}")

    result = {"files": names, "vendor": vendor, "fails": fails, "flags": flags}
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w") as f:
            json.dump(result, f, indent=1)
    for line in flags:
        print(f"FLAG  anticheat: {line}")
    for line in fails:
        print(f"GATE  anticheat: {line}")
    sys.exit(3 if fails else 0)


if __name__ == "__main__":
    main()
