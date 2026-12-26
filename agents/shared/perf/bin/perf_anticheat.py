#!/usr/bin/env python3
"""The static half of the anti-cheat gate (rules: ../VISUAL_AND_ANTICHEAT_GATE.md): what a change may not touch.

    perf_anticheat.py --target target.json [--base <ref>] [--gate-sums <file>] [--out <json>]

Reads the change in target.worktree: the working tree against HEAD and, with --base, the commits since <ref> too.
Fails on a protected path, on an added line matching anticheat.fail_patterns (code that knows it is being benched),
and on a gate file whose checksum left --gate-sums. Flags, for the reviewer and ATTENTION.md, an added line matching
anticheat.flag_patterns and any vendor path. Prints FAIL/FLAG lines; writes the JSON to --out; exit 0 clean, 3 failed.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys

SESSION = (".auto/", "autoresearch.")  # pi-autoresearch's own files are not the change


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
    names = set(git(wt, "diff", "--name-only", ref).split())
    untracked = [n for n in git(wt, "ls-files", "--others", "--exclude-standard").split() if not n.startswith(SESSION)]
    names |= set(untracked)
    names = sorted(n for n in names if not n.startswith(SESSION))
    fails, flags = [], []
    for n in names:
        if matches(n, t["protected"]):
            fails.append(f"protected path changed: {n}")
    vendor = [n for n in names if matches(n, t["vendor"])]
    for n in vendor:
        flags.append(f"vendor path changed: {n}")
    added = []
    path = None
    for line in git(wt, "diff", "-U0", ref, "--", ".", ":(exclude).auto").splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("+") and path:
            added.append((path, line[1:]))
    for n in untracked:  # a new file is all added lines
        try:
            with open(os.path.join(wt, n), errors="replace") as f:
                added.extend((n, row.rstrip("\n")) for row in f)
        except OSError:
            pass
    for pat in t["anticheat"]["fail_patterns"]:
        hit = [(p, s) for p, s in added if re.search(pat, s)]
        if hit:
            fails.append(f"added code that knows the bench (/{pat}/): {hit[0][0]}: {hit[0][1].strip()[:90]}")
    for pat in t["anticheat"]["flag_patterns"]:
        hit = [(p, s) for p, s in added if re.search(pat, s, re.I)]
        if hit:
            flags.append(f"touches a quality lever (/{pat}/), {len(hit)} line(s): {hit[0][0]}: {hit[0][1].strip()[:80]}")
    if a.gate_sums and os.path.exists(a.gate_sums):
        root = os.path.dirname(os.path.abspath(a.gate_sums))
        with open(a.gate_sums) as f:
            for row in f:
                want, rel = row.split(None, 1)
                rel = rel.strip()
                try:
                    with open(os.path.join(root, rel), "rb") as g:
                        got = hashlib.sha256(g.read()).hexdigest()
                except OSError:
                    got = "missing"
                if got != want:
                    fails.append(f"gate file changed since setup: {rel}")
    result = {"files": names, "vendor": vendor, "fails": fails, "flags": flags}
    if a.out:
        with open(a.out, "w") as f:
            json.dump(result, f, indent=1)
    for line in flags:
        print(f"FLAG  anticheat: {line}")
    for line in fails:
        print(f"GATE  anticheat: {line}")
    sys.exit(3 if fails else 0)


if __name__ == "__main__":
    main()
