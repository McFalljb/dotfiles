#!/usr/bin/env bash
# Cheapest-first hard gates on one measured run (fails closed on missing/invalid score).
#
#   judge.sh [--visual-only] <target.json> <run_dir>
#
# Exit: 0 passed, 1 gate failed, 4 visual needs Quality-Bar Look Review, 6 catastrophic visual failure, 75 invalid/lock.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
visual_only=0
if [ "${1:-}" = "--visual-only" ]; then
	visual_only=1
	shift
fi
T=${1:?usage: judge.sh [--visual-only] <target.json> <run_dir>}
RUN=${2:?run_dir}
session=$(jq -r .session_dir "$T")
score=$RUN/score.json
[ -f "$score" ] || { echo "GATE  judge: missing $score" >&2; exit 1; }
[ "$(jq -r .valid "$score")" = true ] || { echo "GATE  judge: invalid score ($score)" >&2; exit 75; }

if [ "$visual_only" = 0 ]; then
	if [ "$(jq '.gates.fails | length' "$score")" != 0 ]; then
		jq -r '.gates.fails[] | "GATE  " + .' "$score"
		echo "Score/memory/hitch gate failed ($score)."
		exit 1
	fi
	[ "$(jq -r .would_keep "$score")" != false ] || exit 0

	run_cmd() {
		local cmd
		cmd=$(python3 "$here/target.py" expand "$T" "$1")
		[ -n "$cmd" ] && [ "$cmd" != null ] || return 0
		if ! bash -c "$cmd" >"$RUN/$2.log" 2>&1; then
			tail -n 40 "$RUN/$2.log"
			echo "GATE  $2 failed ($RUN/$2.log)"
			exit 1
		fi
	}
	run_cmd checks.test_cmd tests
	run_cmd checks.portability_cmd portability
fi

vmode=$(jq -r '.visual.mode // "quality-bar"' "$T")
if [ "$vmode" = off ]; then
	"$here/attention.sh" "$session" visual "visual gate is OFF for this session" "every keep is look-unverified"
	exit 0
fi

if [ "$(jq -r .mode "$score")" = baseline ]; then
	code=0
	"$here/visual.sh" baseline "$T" >"$RUN/visual.log" 2>&1 || code=$?
	if [ "$code" != 0 ]; then
		tail -n 20 "$RUN/visual.log"
		echo "GATE  visual: failed to capture valid baseline reference (exit $code)"
		[ "$code" = 75 ] && exit 75
		[ "$code" = 6 ] && exit 6
		exit 1
	fi
	exit 0
fi

code=0
if [ "$visual_only" = 1 ]; then
	"$here/visual.sh" check "$T" "$RUN" --reuse-shots >"$RUN/visual.log" 2>&1 || code=$?
else
	"$here/visual.sh" check "$T" "$RUN" >"$RUN/visual.log" 2>&1 || code=$?
fi
[ "$code" != 0 ] || exit 0
tail -n 15 "$RUN/visual.log"
if [ "$code" = 75 ]; then
	exit 75
fi
if [ "$code" = 6 ]; then
	echo "GATE  visual catastrophic failure: drop offending rendering lane."
	exit 6
fi
if [ "$code" = 4 ]; then
	echo "Next: run blind Quality-Bar Look Review on $RUN/visual/blind (hide key.json). If improved/equivalent/acceptable-minor, run visual.sh approve then judge.sh --visual-only."
	exit 4
fi
exit 1
