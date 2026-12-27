#!/usr/bin/env python3
"""Resolve profile + CLI overrides into one target.json for game-perf-loop.

    target.py resolve --repo <main checkout> --worktree <integration wt>
        --session <id> --session-dir <dir> [--profile <name|path>]
        [--companion <dir>] [--platform native] [--quality Ultra]
        [--conditions a,b] [--output WxH] [--rounds 3] [--max-lanes 4]
        [--max-hours 4] [--target-steady-ms 8.0] [--model-<role> <spec>] > target.json

    target.py expand <target.json> <dotted.key> [name=value ...]

Auto-discovers <repo>/bench/perf-profile.json when --profile is omitted.
Exit 2 on invalid or unsupported settings.
"""
import argparse
import json
import os
import re
import sys
import time

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPTS_DIR)
CONFIG_DIR = os.path.join(SKILL_DIR, "config")
PROFILES_DIR = os.path.join(CONFIG_DIR, "profiles")


def die(msg):
    print(f"target: {msg}", file=sys.stderr)
    sys.exit(2)


def fill(text, values):
    """Replace {name} placeholders from values; unknown placeholders stay intact."""
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), m.group(0))), text)


def placeholders(t, extra=None):
    vis = t.get("visual") or {}
    slots = vis.get("slots") or []
    hours = vis.get("hours") or [s.split(":", 1)[0] for s in slots]
    mode = t.get("mode", "game")
    iso_keel = t.get("isolated_keel") or (t["worktree"] if mode == "engine" else (t.get("companion") or ""))
    iso_game = t.get("isolated_game") or (t["worktree"] if mode == "game" else (t.get("companion") or ""))
    v = {
        "worktree": t["worktree"],
        "repo": t["repo"],
        "companion": t.get("companion") or "",
        "isolated_keel": iso_keel,
        "isolated_game": iso_game,
        "quality": t["quality"],
        "conditions": ",".join(t["conditions"]),
        "output": t["output"],
        "platform": t["platform"],
        "session_dir": t["session_dir"],
        "skill_dir": t["skill_dir"],
        "scripts": t["scripts"],
        "config": t["config"],
        "scene": vis.get("scene") or "slice",
        "views": " ".join(vis.get("views") or []),
        "slots": " ".join(slots),
        "hours": " ".join(hours),
    }
    v.update(extra or {})
    return v


def load_models(p, a):
    """Merge config/models.json -> profile.models -> CLI --model-* overrides."""
    models = {}
    default_path = os.path.join(CONFIG_DIR, "models.json")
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


def find_profile(profile_arg, repo):
    if profile_arg:
        if os.path.exists(profile_arg):
            return os.path.abspath(profile_arg)
        named = os.path.join(PROFILES_DIR, profile_arg if profile_arg.endswith(".json") else profile_arg + ".json")
        if os.path.exists(named):
            return named
        die(f"no profile {profile_arg!r} (checked path and {named})")
    repo_default = os.path.join(repo, "bench", "perf-profile.json")
    if os.path.exists(repo_default):
        return os.path.abspath(repo_default)
    base = os.path.basename(os.path.abspath(repo)).lower()
    if base == "keel":
        cand = os.path.join(PROFILES_DIR, "keel-creature-town-engine.json")
        if os.path.exists(cand):
            return cand
    if base == "creature-town":
        cand = os.path.join(PROFILES_DIR, "creature-town-game.json")
        if os.path.exists(cand):
            return cand
    die(f"no --profile given and no {repo_default} found; pass --profile <name|path> or copy config/profiles/keel-game-template.json")


def resolve_companion(p, repo, cli_companion):
    if cli_companion:
        if not os.path.isdir(cli_companion):
            die(f"--companion {cli_companion} is not a directory")
        return os.path.abspath(cli_companion)
    env_name = p.get("companion_env")
    if env_name and os.environ.get(env_name):
        val = os.path.expanduser(os.environ[env_name])
        if not os.path.isdir(val):
            die(f"${env_name}={val} is not a directory")
        return os.path.abspath(val)
    if p.get("companion"):
        val = os.path.expanduser(p["companion"])
        if os.path.isdir(val):
            return os.path.abspath(val)
    if p.get("companion_rel"):
        rel = os.path.normpath(os.path.join(repo, p["companion_rel"]))
        if os.path.isdir(rel):
            return os.path.abspath(rel)
        die(f"companion directory not found at {rel} (set --companion or ${env_name or 'COMPANION_DIR'})")
    return None


def resolve(a):
    for label, d in (("--repo", a.repo), ("--worktree", a.worktree)):
        if not os.path.isdir(d):
            die(f"{label} {d} is not a directory")
    repo = os.path.abspath(a.repo)
    profile_path = find_profile(a.profile, repo)
    with open(profile_path) as f:
        p = json.load(f)

    plat = (p.get("platforms") or {}).get(a.platform)
    if plat is None:
        takes = [k for k, v in (p.get("platforms") or {}).items() if v]
        die(f"profile {p['profile']} has no {a.platform} adapter (supports: {', '.join(takes)})")

    quality = a.quality or p.get("default_quality") or "Ultra"
    if quality not in plat["qualities"]:
        die(f"{a.platform} takes quality {', '.join(plat['qualities'])}, not {quality}")

    allowed_conds = list(plat["conditions"]) + list(plat.get("optional_conditions") or [])
    conditions = [c.strip() for c in a.conditions.split(",") if c.strip()] if a.conditions else list(plat["conditions"])
    bad = [c for c in conditions if c not in allowed_conds]
    if bad:
        die(f"unknown condition(s) {', '.join(bad)} (allowed: {', '.join(allowed_conds)})")

    output = a.output or plat["output"]
    if not re.fullmatch(r"\d+x\d+", output):
        die(f"output must be WxH, not {output}")

    rounds = a.rounds if a.rounds is not None else a.iterations
    if rounds < 1:
        die("rounds must be >= 1")
    if not (1 <= a.max_lanes <= 4):
        die("max-lanes must be between 1 and 4")

    companion = resolve_companion(p, repo, a.companion)
    mode = p.get("mode", "game")
    vis = p.get("visual") or {}
    bench_cmd = (plat.get("bench") or {}).get("cmd") or ""
    cap_cmd = vis.get("capture_cmd") or ""
    need_companion = "{companion}" in bench_cmd or (mode == "game" and "{isolated_keel}" in bench_cmd) or (mode == "engine" and "{isolated_game}" in bench_cmd)
    if vis.get("mode", "quality-bar") != "off":
        need_companion = need_companion or "{companion}" in cap_cmd or (mode == "game" and "{isolated_keel}" in cap_cmd) or (mode == "engine" and "{isolated_game}" in cap_cmd)
    if need_companion and not companion:
        die("profile requires a companion directory (pass --companion or declare companion_env/companion_rel in profile)")

    t = {
        "session": a.session,
        "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "created_s": int(time.time()),
        "profile": p["profile"],
        "profile_path": profile_path,
        "mode": mode,
        "skill_dir": SKILL_DIR,
        "scripts": SCRIPTS_DIR,
        "config": CONFIG_DIR,
        "session_dir": os.path.abspath(a.session_dir),
        "repo": repo,
        "worktree": os.path.abspath(a.worktree),
        "companion": companion,
        "isolated_keel": os.path.abspath(a.worktree) if mode == "engine" else None,
        "isolated_game": os.path.abspath(a.worktree) if mode == "game" else None,
        "platform": a.platform,
        "quality": quality,
        "conditions": conditions,
        "output": output,
        "rounds": rounds,
        "max_lanes": a.max_lanes,
        "max_hours": a.max_hours,
        "target_steady_ms": a.target_steady_ms,
        "models": load_models(p, a),
        "lock": p.get("lock", "/tmp/keel-perf.lock"),
        "display_hz": p.get("display_hz"),
        "bench": plat["bench"],
        "score": dict(p["score"], gpu_weight=plat.get("gpu_weight", 1.0)),
        "gate": p["gate"],
        "quiet": p["quiet"],
        "checks": p["checks"],
        "visual": vis,
        "protected": p.get("protected", []),
        "vendor": p.get("vendor", []),
        "anticheat": p.get("anticheat", {"fail_patterns": [], "flag_patterns": []}),
        "prior_art": p.get("prior_art", []),
    }
    json.dump(t, sys.stdout, indent=1)
    print()


def expand(a):
    with open(a.target) as f:
        t = json.load(f)
    node = t
    for k in a.key.split("."):
        if not isinstance(node, dict) or k not in node:
            print("")
            return
        node = node[k]
    if node is None:
        print("")
        return
    extra = dict(kv.split("=", 1) for kv in a.values)
    print(fill(str(node), placeholders(t, extra)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("resolve")
    r.add_argument("--profile")
    r.add_argument("--repo", required=True)
    r.add_argument("--worktree", required=True)
    r.add_argument("--companion")
    r.add_argument("--session", required=True)
    r.add_argument("--session-dir", required=True)
    r.add_argument("--platform", default="native", choices=["native", "web"])
    r.add_argument("--quality")
    r.add_argument("--conditions")
    r.add_argument("--output")
    r.add_argument("--rounds", type=int)
    r.add_argument("--iterations", type=int, default=3)
    r.add_argument("--max-lanes", type=int, default=4)
    r.add_argument("--max-hours", type=float, default=4.0)
    r.add_argument("--target-steady-ms", type=float)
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
