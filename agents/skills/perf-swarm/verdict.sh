#!/usr/bin/env bash
# One verdict on one tree, for the perf-swarm coordinator: anti-cheat, the serialized bench, the score, the gates.
#
#   verdict.sh <session target.json> <worktree> <run dir> [--baseline <run dir> --best <run dir>] [--base-ref <ref>]
#
# With no --baseline the tree IS the baseline: its score is 100 and its captures become the look reference.
# --base-ref is the commit the lane forked from: the change judged is everything since it.
# Exit: 0 better and every gate passed (integrate it); 10 measured, gates passed, not better than the best;
# 1 a gate failed; 3 anti-cheat refused it; 4 the look changed and needs a verdict; 75 no usable measurement
# (the machine: run it again later); anything else: the build or the bench failed.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
target=${1:?usage: verdict.sh <target.json> <worktree> <run dir> [--baseline d --best d] [--base-ref ref]}
wt=${2:?worktree}; run=${3:?run dir}
shift 3
shared_bin=""
if [ -f "$target" ]; then
	shared_dir=$(jq -r '.shared // empty' "$target")
	[ -z "$shared_dir" ] || [ ! -d "$shared_dir/bin" ] || shared_bin="$shared_dir/bin"
fi
if [ -n "$shared_bin" ]; then
	S=$(cd "$shared_bin" && pwd)
elif [ -d "$here/../../shared/perf/bin" ]; then
	S=$(cd "$here/../../shared/perf/bin" && pwd)
elif [ -d "$HOME/.agents/shared/perf/bin" ]; then
	S=$(cd "$HOME/.agents/shared/perf/bin" && pwd)
else
	echo "verdict: cannot locate shared/perf/bin (checked target.shared, $here/../../shared/perf/bin, $HOME/.agents/shared/perf/bin)" >&2
	exit 2
fi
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
T=$run/target.json
jq --arg wt "$(cd "$wt" && pwd)" '.worktree = $wt' "$target" >"$T" # the session's target, aimed at this tree

net=0
if [ -n "$ref" ]; then
	python3 "$S/perf_anticheat.py" --target "$T" --base "$ref" --out "$run/anticheat.json" || exit 3
	net=$(git -C "$wt" diff --numstat "$ref" | awk '{ a += $1; d += $2 } END { print a - d + 0 }')
fi
"$S/perf_bench.sh" "$T" "$run" | grep -v '^TIMING' || exit "${PIPESTATUS[0]}"
args=(--target "$T" --run "$run" --net-lines "$net")
[ -z "$baseline" ] || args+=(--baseline "$baseline" --best "${best:-$baseline}")
python3 "$S/perf_score.py" "${args[@]}"
[ "$(jq -r .valid "$run/score.json")" = true ] || exit 75
"$S/perf_judge.sh" "$T" "$run"
wk=$(jq -r .would_keep "$run/score.json")
[ "$wk" = true ] || [ "$wk" = tie ] || exit 10
