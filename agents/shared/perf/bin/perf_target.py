#!/usr/bin/env python3
"""Resolve the six target settings plus a profile into one target.json (schema: ../TARGET.md).

    perf_target.py resolve --profile <name|path> --repo <main checkout> --worktree <session writer>
        --session <id> --session-dir <dir> [--platform native] [--quality High] [--conditions a,b]
        [--output WxH] [--iterations 24] [--max-hours 12] > target.json
    perf_target.py expand <target.json> <dotted.key> [name=value ...]   # a command with its placeholders filled

Exit 2 on a setting the profile does not take (the message says which it does take).
"""
import argparse
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SHARED = os.path.dirname(HERE)


def die(msg):
    print(f"perf_target: {msg}", file=sys.stderr)
    sys.exit(2)


def fill(text, values):
    """{name} placeholders from values; an unknown one is left as written."""
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), m.group(0))), text)


def placeholders(t, extra=None):
    v = {
        "worktree": t["worktree"], "repo": t["repo"], "companion": t.get("companion") or "",
        "quality": t["quality"], "conditions": ",".join(t["conditions"]), "output": t["output"],
        "platform": t["platform"], "session_dir": t["session_dir"], "shared": t["shared"],
        "views": " ".join(t.get("visual", {}).get("views", [])),
        "hours": " ".join(t.get("visual", {}).get("hours", [])),
    }
    v.update(extra or {})
    return v


def load_models(p, a):
    """Merge shared models.json -> profile models -> CLI --model-* overrides."""
    models = {}
    default_path = os.path.join(SHARED, "models.json")
    if os.path.exists(default_path):
        with open(default_path) as f:
            raw = json.load(f)
        models.update({k: v for k, v in raw.items() if k != "about" and isinstance(v, str)})
    if isinstance(p.get("models"), dict):
        models.update({k: v for k, v in p["models"].items() if isinstance(v, str)})
    for role in ("worker", "researcher", "reviewer", "reviewer_alt", "look_reviewer", "simplifier"):
        val = getattr(a, f"model_{role}", None)
        if val:
            models[role] = val
    return models


def resolve(a):
    path = a.profile if os.path.exists(a.profile) else os.path.join(SHARED, "profiles", a.profile + ".json")
    if not os.path.exists(path):
        die(f"no profile {a.profile} (looked at {path})")
    with open(path) as f:
        p = json.load(f)
    plat = p["platforms"].get(a.platform)
    if plat is None:
        takes = [k for k, v in p["platforms"].items() if v]
        die(f"profile {p['profile']} has no {a.platform} adapter (it takes: {', '.join(takes)}). {p.get(a.platform + '_note', '')}")
    quality = a.quality or p.get("default_quality") or "Ultra"
    if quality not in plat["qualities"]:
        die(f"{a.platform} takes quality {', '.join(plat['qualities'])}, not {quality}")
    conditions = a.conditions.split(",") if a.conditions else plat["conditions"]
    bad = [c for c in conditions if c not in plat["conditions"]]
    if bad:
        die(f"no condition {', '.join(bad)} (of {', '.join(plat['conditions'])})")
    output = a.output or plat["output"]
    if not re.fullmatch(r"\d+x\d+", output):
        die(f"output is WxH, not {output}")
    if a.iterations < 1:
        die("iterations is a count of 1 or more")
    for d in (a.repo, a.worktree):
        if not os.path.isdir(d):
            die(f"{d} is not a directory")
    repo = os.path.abspath(a.repo)
    t = {
        "session": a.session, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "created_s": int(time.time()),
        "profile": p["profile"], "shared": SHARED, "session_dir": os.path.abspath(a.session_dir),
        "repo": repo, "worktree": os.path.abspath(a.worktree), "companion": p.get("companion"),
        "platform": a.platform, "quality": quality, "conditions": conditions, "output": output,
        "iterations": a.iterations, "max_hours": a.max_hours,
        "models": load_models(p, a),
        "lock": p["lock"], "display_hz": p.get("display_hz"),
        "bench": plat["bench"],
        "score": dict(p["score"], gpu_weight=plat.get("gpu_weight", 1.0)),
        "gate": p["gate"], "quiet": p["quiet"], "checks": p["checks"], "visual": p["visual"],
        "protected": p["protected"], "vendor": p["vendor"], "anticheat": p["anticheat"],
        "prior_art": p.get("prior_art", []),
    }
    json.dump(t, sys.stdout, indent=1)
    print()


def expand(a):
    with open(a.target) as f:
        t = json.load(f)
    node = t
    for k in a.key.split("."):
        node = node[k]
    extra = dict(kv.split("=", 1) for kv in a.values)
    print(fill(node, placeholders(t, extra)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("resolve")
    r.add_argument("--profile", required=True)
    r.add_argument("--repo", required=True)
    r.add_argument("--worktree", required=True)
    r.add_argument("--session", required=True)
    r.add_argument("--session-dir", required=True)
    r.add_argument("--platform", default="native", choices=["native", "web"])
    r.add_argument("--quality")
    r.add_argument("--conditions")
    r.add_argument("--output")
    r.add_argument("--iterations", type=int, default=8)
    r.add_argument("--max-hours", type=float, default=4.0)
    r.add_argument("--model-worker")
    r.add_argument("--model-researcher")
    r.add_argument("--model-reviewer")
    r.add_argument("--model-reviewer-alt")
    r.add_argument("--model-look-reviewer")
    r.add_argument("--model-simplifier")
    e = sub.add_parser("expand")
    e.add_argument("target")
    e.add_argument("key")
    e.add_argument("values", nargs="*")
    a = ap.parse_args()
    resolve(a) if a.cmd == "resolve" else expand(a)


if __name__ == "__main__":
    main()
