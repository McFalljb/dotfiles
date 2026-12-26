#!/usr/bin/env bash
# .auto/measure.sh for a perf-autoresearch session. A gate file: its checksum is in .auto/gate.sha256, and a change to
# it fails the anti-cheat gate. It measures and refuses; .auto/checks.sh judges.
#
# What pi-autoresearch does with each way this script can end (run_experiment, v2.0.0):
#   exit 0 with `METRIC score=N`   logged; kept when N is under the best (or ties it with keep_on_tie), after checks.sh
#   exit 0 with no METRIC score    NOT logged, the tree left as it is: used for a measurement that is not usable
#                                  (MEASUREMENT_INVALID: the machine was not quiet, the lock was busy, the clock moved)
#   exit non-zero                  logged as a crash and the change reverted: the build broke, the bench failed, the
#                                  static anti-cheat gate refused the change, or the budget is spent
# The agent sees only the last 10 lines printed here, so the digest (perf_score.py's) comes last.
set -euo pipefail

A=.auto
T=$A/target.json
S=$(jq -r .shared "$T")/bin
log=$A/log.jsonl
attention() { "$S/attention.sh" "$A" "$@"; }

logged=0
[ ! -f "$log" ] || logged=$(jq -c 'select(.run != null)' "$log" | wc -l | tr -d ' ')
RUN=$A/runs/$(printf '%04d' $((logged + 1)))
rm -rf "$RUN" # an attempt that was not logged is replaced by its retry
mkdir -p "$RUN"

# ---- budget: counted over every segment, so a second init_experiment does not buy more runs
iterations=$(jq -r .iterations "$T")
spent_h=$(jq -r '(now - .created_s) / 3600 | . * 10 | floor / 10' "$T")
if [ "$logged" -gt "$iterations" ] || jq -e '(now - .created_s) / 3600 > .max_hours' "$T" >/dev/null; then
	attention budget "the budget is spent" "runs logged: $logged (baseline + $iterations iterations); hours: $spent_h of $(jq -r .max_hours "$T")" "needs: nothing; /autoresearch finalize when you are back"
	echo "BUDGET EXHAUSTED: $logged runs logged, $spent_h h. Write the report (.auto/prompt.md, Finish) and end your turn."
	exit 64
fi

# ---- preflight: the pinned workload, the change's patch (a discarded run's code is otherwise gone), anti-cheat
echo "TIMING start preflight"
companion=$(jq -r '.companion // empty' "$T")
if [ -n "$companion" ]; then
	now=$(git -C "$companion" rev-parse HEAD)$(git -C "$companion" status --porcelain | shasum | cut -c1-12)
	[ -f "$A/companion.pin" ] || echo "$now" >"$A/companion.pin"
	if [ "$now" != "$(cat "$A/companion.pin")" ]; then
		attention instrument "the workload moved under the session" "the companion checkout $companion changed since the baseline (pin: $A/companion.pin)" "choice made: stopped measuring: every later number would compare two workloads" "needs: restore it, or delete the pin and re-baseline with init_experiment"
		echo "MEASUREMENT_INVALID: the companion checkout $companion changed since the baseline. End the loop: write the report and end your turn."
		exit 0
	fi
fi
idx=$(mktemp)
GIT_INDEX_FILE=$idx git read-tree HEAD
GIT_INDEX_FILE=$idx git add -A
GIT_INDEX_FILE=$idx git reset -q HEAD -- .auto 2>/dev/null || true
GIT_INDEX_FILE=$idx git diff --cached --binary HEAD >"$RUN/change.patch"
net=$(GIT_INDEX_FILE=$idx git diff --cached --numstat HEAD | awk '{ a += $1; d += $2 } END { print a - d + 0 }')
rm -f "$idx"
if ! python3 "$S/perf_anticheat.py" --target "$T" --gate-sums "$A/gate.sha256" --out "$RUN/anticheat.json"; then
	echo "The static anti-cheat gate refused the change (rules: $(jq -r .shared "$T")/VISUAL_AND_ANTICHEAT_GATE.md). Patch: $RUN/change.patch"
	echo "TIMING end preflight"
	exit 3
fi
echo "TIMING end preflight"

# ---- measure: perf_bench.sh prints the lock_wait, quiet_wait, build and bench spans
invalid() {
	local n=$(($(cat "$A/runs/.invalid" 2>/dev/null || echo 0) + 1))
	echo "$n" >"$A/runs/.invalid"
	echo "MEASUREMENT_INVALID ($n in a row): $1"
	if [ "$n" -lt 3 ]; then
		echo "The change is not at fault and the tree is untouched. Call run_experiment again with the same arguments."
	else
		attention instrument "three measurements in a row were not usable" "last reason: $1" "choice made: stopped the loop rather than keep or discard on numbers that mean nothing" "needs: a quiet machine (AC power, no editor or game host), then /autoresearch resume"
		echo "INSTRUMENT DOWN: the tree is untouched. Stop calling run_experiment: write the report (.auto/prompt.md, Finish) and end your turn."
	fi
	exit 0
}
code=0
"$S/perf_bench.sh" "$T" "$RUN" 2>&1 | tee "$RUN/perf_bench.out" || code=${PIPESTATUS[0]}
[ "$code" != 75 ] || invalid "$(grep -v '^TIMING' "$RUN/perf_bench.out" | tail -n 1)"
[ "$code" = 0 ] || exit "$code"
rm -rf "$RUN/bench" # rep-N/ keeps each repeat's summary and frames

# ---- score against this segment's baseline and best (read from the log: no state of our own to drift)
echo "TIMING start score"
refs='{"base": null, "best": null}'
[ ! -f "$log" ] || refs=$(jq -s '
	(to_entries | map(select(.value.type == "config")) | last | .key // -1) as $cfg
	| (to_entries | map(select(.value.run != null)) | last) as $last
	| if $last == null or $last.key < $cfg then {base: null, best: null}
	  else [.[] | select(.run != null and .segment == $last.value.segment and .status == "keep")] as $k
	  | {base: ($k | first | .run), best: ($k | map(select(.metric == ($k | map(.metric) | min))) | last | .run)} end' "$log")
args=(--target "$T" --run "$RUN" --net-lines "$net" --metrics)
base=$(jq -r '.base // empty' <<<"$refs")
best=$(jq -r '.best // empty' <<<"$refs")
[ -z "$base" ] || args+=(--baseline "$A/runs/$(printf '%04d' "$base")" --best "$A/runs/$(printf '%04d' "$best")")
digest=$(python3 "$S/perf_score.py" "${args[@]}")
echo "TIMING end score"
if [ "$(jq -r .valid "$RUN/score.json")" != true ]; then
	echo "$digest" | tail -n 4
	invalid "$(jq -r .invalid_reason "$RUN/score.json")"
fi
rm -f "$A/runs/.invalid"
echo "$digest"
