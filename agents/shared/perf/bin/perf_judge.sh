#!/usr/bin/env bash
# The hard gates on one measured run, cheapest first. Both skills judge with this: perf-autoresearch from
# .auto/checks.sh, perf-swarm from its verdict.sh.
#
#   perf_judge.sh <target.json> <run dir>
#
#   1. the score's own gates (no condition, tour segment, worst frame or hitch count worse; counts; the run's settings)
#   2. only a run that would be kept pays for the rest
#   3. the repo's tests for what changed (checks.test_cmd)
#   4. the other platform's compile check (checks.portability_cmd)
#   5. the look: unchanged past the capture noise floor, or changed with a verdict for exactly this tree; a baseline
#      run captures the reference instead
# Prints only on failure. Exit 0 passed (or nothing to judge: no valid score); 1 a gate failed; 4 the look changed and
# has no verdict yet.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
T=${1:?usage: perf_judge.sh <target.json> <run dir>}
RUN=${2:?usage: perf_judge.sh <target.json> <run dir>}
session=$(jq -r .session_dir "$T")
score=$RUN/score.json
[ -f "$score" ] || exit 0
[ "$(jq -r .valid "$score")" = true ] || exit 0

if [ "$(jq '.gates.fails | length' "$score")" != 0 ]; then
	jq -r '.gates.fails[] | "GATE  " + .' "$score"
	echo "The score's gates failed: the change made a place, a condition or the worst frame slower than the reference allows ($score)."
	exit 1
fi
[ "$(jq -r .would_keep "$score")" != false ] || exit 0

run_cmd() { # <key> <log name>: a configured command, quiet unless it fails
	local cmd
	cmd=$(python3 "$here/perf_target.py" expand "$T" "$1")
	[ -n "$cmd" ] && [ "$cmd" != null ] || return 0
	if ! bash -c "$cmd" >"$RUN/$2.log" 2>&1; then
		tail -n 40 "$RUN/$2.log"
		echo "GATE  $2 failed ($RUN/$2.log)"
		exit 1
	fi
}
run_cmd checks.test_cmd tests
run_cmd checks.portability_cmd portability

if [ "$(jq -r '.visual.mode // "required"' "$T")" = off ]; then
	"$here/attention.sh" "$session" visual "the look gate is OFF for this session" "every keep is look-unverified (target.json visual.mode)" "needs: your eye on every kept run before any merge"
	exit 0
fi
if [ "$(jq -r .mode "$score")" = baseline ]; then
	"$here/perf_visual.sh" baseline "$T" >"$RUN/visual.log" 2>&1 || { tail -n 20 "$RUN/visual.log"; echo "GATE  visual: no look reference could be captured"; exit 1; }
	exit 0
fi
code=0
"$here/perf_visual.sh" check "$T" "$RUN" >"$RUN/visual.log" 2>&1 || code=$?
[ $code != 0 ] || exit 0
tail -n 12 "$RUN/visual.log"
[ $code = 4 ] || exit 1
echo "To keep a look change: a blind verdict on $RUN/visual/blind (protocol: $(jq -r .shared "$T")/VISUAL_AND_ANTICHEAT_GATE.md, Verdict on a change),"
echo "then, with the change applied, perf_visual.sh approve, and measure again."
exit 4
