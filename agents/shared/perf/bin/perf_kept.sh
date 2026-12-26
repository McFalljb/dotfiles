#!/usr/bin/env bash
# What a kept change owes the user, read from its run directory. Both skills call it once per kept change
# (perf-autoresearch from the after-hook, perf-swarm after an integration).
#
#   perf_kept.sh <target.json> <run dir> <label> [<vendor reason>]
#
# Logs to the session's ATTENTION.md: vendored code changed (`vendor`), anti-cheat or score flags (`gate`), a look
# change kept on a reviewer's verdict (`visual`), and then makes that picture the look reference. <label> names the
# change for the user ("#12 (abc1234)", "r2-foliage (abc1234)"). Prints, one per line, the reasons this change
# should get an adversarial review; nothing when there are none.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
T=${1:?usage: perf_kept.sh <target.json> <run dir> <label> [<vendor reason>]}
RUN=${2:?run dir}; label=${3:?label}; reason=${4:-not recorded}
session=$(jq -r .session_dir "$T")
shared=$(jq -r .shared "$T")
attention() { "$here/attention.sh" "$session" "$@"; }

if [ -f "$RUN/anticheat.json" ]; then
	vendor=$(jq -r '.vendor | join(", ")' "$RUN/anticheat.json")
	if [ -n "$vendor" ]; then
		attention vendor "$label changed vendored code" "files: $vendor" "why: $reason" "needs: your yes before it merges (the vendor policy: $shared/PERF_PRINCIPLES.md)"
		echo "vendored code changed"
	fi
	flags=$(jq -r '[.flags[] | select(startswith("vendor path") | not)] | join("; ")' "$RUN/anticheat.json")
	if [ -n "$flags" ]; then
		attention gate "$label kept with anti-cheat flags" "$flags" "needs: a look at the diff"
		echo "anti-cheat flags"
	fi
fi
if [ -f "$RUN/score.json" ]; then
	flags=$(jq -r '.gates.flags | join("; ")' "$RUN/score.json")
	[ -z "$flags" ] || attention gate "$label kept with score flags" "$flags" "needs: confirm what moved did so for a reason that keeps the look"
fi
if [ -f "$RUN/visual/approval.json" ]; then
	attention visual "$label changed the look, kept as $(jq -r .verdict "$RUN/visual/approval.json")" \
		"reviewer: $(jq -r .by "$RUN/visual/approval.json"): $(jq -r .note "$RUN/visual/approval.json")" \
		"before and after: $session/visual/base-0, $RUN/shots; differences: $RUN/visual" \
		"needs: your eye. Yours is the verdict that counts: this change is kept apart where its files allow"
	"$here/perf_visual.sh" rebase "$T" "$RUN" >/dev/null
	echo "the look changed"
fi
