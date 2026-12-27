#!/usr/bin/env bash
# Coordinator verdict entrypoint: anti-cheat (+ gate.sha256) -> locked bench -> score -> hard/visual gates.
#
#   verdict.sh <target.json> <worktree> <run_dir> [--baseline <dir> --best <dir>] [--base-ref <ref>]
#
# Exit codes:
#   0  = better (or clean deletion tie) and all gates + quality-bar visual gate passed
#   1  = score/memory/hitch/test/portability gate failed
#   3  = static anti-cheat or gate.sha256 integrity check failed
#   4  = non-catastrophic visual diff needs blind Quality-Bar Look Review
#   6  = catastrophic visual failure (blank/black/NaN/size mismatch)
#   10 = measured cleanly, gates passed, not better than best
#   75 = host not quiet / invalid measurement / lock contention (retry later)
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
target=${1:?usage: verdict.sh <target.json> <worktree> <run_dir> [--baseline d --best d] [--base-ref ref]}
wt=${2:?worktree}
run=${3:?run_dir}
shift 3

baseline='' best='' ref=''
while [ $# -gt 0 ]; do
	case $1 in
	--baseline) baseline=${2:?}; shift 2 ;;
	--best) best=${2:?}; shift 2 ;;
	--base-ref) ref=${2:?}; shift 2 ;;
	*) echo "verdict: unknown argument $1" >&2; exit 2 ;;
	esac
done

mkdir -p "$run"
session_dir=$(jq -r .session_dir "$target")
gate_sums="$session_dir/gate.sha256"
T=$run/target.json
jq --arg wt "$(cd "$wt" && pwd)" '.worktree = $wt' "$target" >"$T"

net=0
if [ -n "$ref" ]; then
	python3 "$here/anticheat.py" --target "$T" --base "$ref" --gate-sums "$gate_sums" --out "$run/anticheat.json" || exit 3
	net=$(git -C "$wt" diff --numstat "$ref" | awk '{ a += $1; d += $2 } END { print a - d + 0 }')
else
	python3 "$here/anticheat.py" --target "$T" --base HEAD --gate-sums "$gate_sums" --out "$run/anticheat.json" || exit 3
fi

"$here/bench.sh" "$T" "$run" || exit $?

args=(score --target "$T" --run "$run" --net-lines "$net")
[ -z "$baseline" ] || args+=(--baseline "$baseline" --best "${best:-$baseline}")
python3 "$here/score.py" "${args[@]}"

[ "$(jq -r .valid "$run/score.json")" = true ] || exit 75

"$here/judge.sh" "$T" "$run" || exit $?

wk=$(jq -r .would_keep "$run/score.json")
[ "$wk" = true ] || [ "$wk" = tie ] || exit 10
