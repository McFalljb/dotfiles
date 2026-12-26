#!/usr/bin/env bash
# Install a perf-autoresearch session into a worktree: resolve the target, copy the gate files, pin their checksums.
#
#   install.sh --profile <name> --repo <main checkout> --worktree <session worktree> --session <id>
#              [--platform native] [--quality High] [--conditions a,b] [--output WxH] [--iterations 24] [--max-hours 12]
#              [--pi-cwd <dir pi runs in>]
#
# Writes <worktree>/.auto/{target.json,measure.sh,checks.sh,hooks/,prompt.md,.gitignore,gate.sha256} and
# <pi cwd>/.auto/config.json (pi-autoresearch reads its config from the directory pi runs in; default: the worktree).
# prompt.md is left with {{bench_name}} and {{files_in_scope}} for the agent to write. Refuses a worktree that already
# has a session.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
shared=$(cd "$here/../../shared/perf" && pwd)
worktree='' pi_cwd='' pass=()
while [ $# -gt 0 ]; do
	case $1 in
	--pi-cwd) pi_cwd=${2:?}; shift 2 ;;
	--worktree) worktree=${2:?}; pass+=("$1" "$2"); shift 2 ;;
	*) pass+=("$1" "${2:?$1 needs a value}"); shift 2 ;;
	esac
done
[ -d "$worktree" ] || { echo "install: --worktree <dir> is required and must exist" >&2; exit 2; }
worktree=$(cd "$worktree" && pwd)
A=$worktree/.auto
[ ! -e "$A/prompt.md" ] || { echo "install: $A already holds a session (resume it, or finalize and remove it)" >&2; exit 2; }
mkdir -p "$A/hooks"
python3 "$shared/bin/perf_target.py" resolve "${pass[@]}" --session-dir "$A" >"$A/target.json"
T=$A/target.json

cp "$here/templates/measure.sh" "$here/templates/checks.sh" "$A/"
cp "$here/templates/hooks/before.sh" "$here/templates/hooks/after.sh" "$A/hooks/"
chmod +x "$A/measure.sh" "$A/checks.sh" "$A/hooks/before.sh" "$A/hooks/after.sh"
printf 'runs/\nvisual/\n' >"$A/.gitignore"

fill() { python3 - "$T" "$here/templates/prompt.md" <<'PY'
import json, os, sys
t = json.load(open(sys.argv[1]))
text = open(sys.argv[2]).read()
values = {
    "session": t["session"], "repo_name": os.path.basename(t["repo"]), "platform": t["platform"],
    "quality": t["quality"], "output": t["output"], "conditions": ", ".join(t["conditions"]),
    "iterations": t["iterations"], "max_hours": t["max_hours"], "shared": t["shared"],
    "companion": t.get("companion") or "none", "protected": ", ".join(f"`{p}`" for p in t["protected"]),
    "vendor": ", ".join(f"`{p}`" for p in t["vendor"]),
    "prior_art": ", ".join(f"`{p.replace('{worktree}', '.')}`" for p in t.get("prior_art", [])) or "none listed",
    "model_reviewer": t.get("models", {}).get("reviewer", "claude-bridge/claude-opus-5-6:high"),
    "model_reviewer_alt": t.get("models", {}).get("reviewer_alt", "antigravity/gemini-4-neon:high"),
    "model_look_reviewer": t.get("models", {}).get("look_reviewer", "claude-bridge/claude-opus-5-6:high"),
    "model_researcher": t.get("models", {}).get("researcher", "claude-bridge/claude-opus-5-6:high"),
    "model_simplifier": t.get("models", {}).get("simplifier", "claude-bridge/claude-opus-5-6:high"),
}
for k, v in values.items():
    text = text.replace("{{%s}}" % k, str(v))
sys.stdout.write(text)
PY
}
fill >"$A/prompt.md"

(cd "$A" && shasum -a 256 measure.sh checks.sh target.json hooks/before.sh hooks/after.sh >gate.sha256)

pi_cwd=${pi_cwd:-$worktree}
pi_cwd=$(cd "$pi_cwd" && pwd)
mkdir -p "$pi_cwd/.auto"
jq -n --arg wd "$worktree" --argjson n "$(($(jq -r .iterations "$T") + 1))" --arg same "$([ "$pi_cwd" = "$worktree" ] && echo yes || echo no)" \
	'(if $same == "yes" then {} else {workingDir: $wd} end) + {maxIterations: $n, compactAtPercent: 60, compactEvery: 8}' >"$pi_cwd/.auto/config.json"

echo "installed: $A (target $(jq -r '"\(.platform) \(.quality) \(.output), \(.iterations) iterations, \(.max_hours) h"' "$T"))"
echo "config:    $pi_cwd/.auto/config.json (maxIterations counts the baseline: iterations + 1)"
grep -o '{{[a-z_]*}}' "$A/prompt.md" | sort -u | sed 's/^/to write in prompt.md: /'
