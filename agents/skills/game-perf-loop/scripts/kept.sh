#!/usr/bin/env bash
# Record post-keep obligations into ATTENTION.md and rebase visual reference when approved.
#
#   kept.sh <target.json> <run_dir> <label> [<vendor_reason>]
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
T=${1:?usage: kept.sh <target.json> <run_dir> <label> [<vendor_reason>]}
RUN=${2:?run_dir}
label=${3:?label}
reason=${4:-not recorded}
session=$(jq -r .session_dir "$T")
attention() { "$here/attention.sh" "$session" "$@"; }

if [ -f "$RUN/anticheat.json" ]; then
	vendor=$(jq -r '.vendor | join(", ")' "$RUN/anticheat.json")
	if [ -n "$vendor" ]; then
		attention vendor "$label changed vendored code" "files: $vendor" "why: $reason" "needs: user approval before merging to main"
		echo "vendored code changed"
	fi
	flags=$(jq -r '[.flags[] | select(startswith("vendor path") | not)] | join("; ")' "$RUN/anticheat.json")
	if [ -n "$flags" ]; then
		attention gate "$label kept with anti-cheat flags" "$flags" "needs: review diff"
		echo "anti-cheat flags"
	fi
fi

if [ -f "$RUN/score.json" ]; then
	flags=$(jq -r '.gates.flags | join("; ")' "$RUN/score.json")
	[ -z "$flags" ] || attention gate "$label kept with score/memory flags" "$flags" "needs: confirm movement aligns with quality & memory budget"
fi

if [ -f "$RUN/visual/approval.json" ]; then
	verdict=$(jq -r .verdict "$RUN/visual/approval.json")
	by=$(jq -r .by "$RUN/visual/approval.json")
	note=$(jq -r .note "$RUN/visual/approval.json")
	attention visual "$label visual approved as $verdict" \
		"reviewer ($by): $note" \
		"contact strips: $RUN/visual/*.compare.png (session start: $session/visual/base-0)"
	# Rebase working reference so approved improvements & minor shifts become the new bar,
	# while base-0 remains immutable for the user's final session diff.
	"$here/visual.sh" rebase "$T" "$RUN" >/dev/null
	echo "visual approved ($verdict)"
fi
