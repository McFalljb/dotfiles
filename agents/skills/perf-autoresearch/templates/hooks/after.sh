#!/usr/bin/env bash
# .auto/hooks/after.sh: the retrospective side, after every logged run. By now pi-autoresearch has committed or
# reverted, so this records and steers; it vetoes nothing.
#   journal    one line a run in .auto/learnings.md
#   ATTENTION  what the user must see without having watched: a kept vendor change, a kept look change, a kept run
#              with flags (counts moved, a quality lever touched, saturation lost), a failure streak
#   look       a kept, approved look change becomes the look reference (the first reference is never replaced)
#   review     a kept run that is large, risky or look-changing gets an adversarial review, asked for here
#   milestone  a git tag each time the score crosses another 10% under the baseline
set -euo pipefail

readonly REVIEW_GAIN_PCT=5 HIGH_RISK_GAIN_PCT=10 REVIEW_LINES=150 STREAK=4

input=$(cat)
cwd=$(jq -r .cwd <<<"$input")
A=$cwd/.auto
T=$A/target.json
[ -f "$T" ] || exit 0
shared=$(jq -r .shared "$T")
session=$(jq -r .session "$T")
attention() { "$shared/bin/attention.sh" "$A" "$@"; }

run=$(jq -r .run_entry.run <<<"$input")
status=$(jq -r .run_entry.status <<<"$input")
metric=$(jq -r .run_entry.metric <<<"$input")
commit=$(jq -r '.run_entry.commit // ""' <<<"$input")
desc=$(jq -r '.run_entry.description // ""' <<<"$input")
RUN=$A/runs/$(printf '%04d' "$run")

jq -r '.run_entry | "#\(.run) \(.status) \(.metric) [\(.asi.hotspot // "-")|\(.asi.class // "-")] \(.description // "")"
	+ " | hyp: \(.asi.hypothesis // "-") | \(if .status == "keep" then "finding: \(.asi.finding // "-")" else "rollback: \(.asi.rollback_reason // "-")" end)"' <<<"$input" >>"$A/learnings.md"

if [ "$status" != keep ]; then
	streak=$(jq -s --argjson n "$STREAK" '[.[] | select(.run != null)] | .[-$n:] | map(select(.status == "crash" or .status == "checks_failed")) | length' "$A/log.jsonl")
	[ "$streak" -lt "$STREAK" ] || attention blocker "$STREAK runs in a row crashed or failed checks (through #$run)" "last: $desc" "choice made: the loop moved on to the next hotspot" "evidence: $A/learnings.md, $RUN"
	exit 0
fi

# ---- a kept run: what it owes the user (vendor, flags, look), and why it may need a review
review=()
high_risk=0
while IFS= read -r why; do
	[ -z "$why" ] || { review+=("$why"); high_risk=1; }
done < <("$shared/bin/perf_kept.sh" "$T" "$RUN" "#$run ($commit)" "$(jq -r '.run_entry.asi.vendor_reason // .run_entry.asi.hypothesis // "not recorded"' <<<"$input")")

prev=
[ ! -f "$A/log.jsonl" ] || prev=$(jq -s --argjson r "$run" '[.[] | select(.run != null and .run < $r and .status == "keep")] | last | .metric // empty' "$A/log.jsonl")
if [ -n "$prev" ]; then
	gain=$(jq -n --argjson p "$prev" --argjson m "$metric" '($p - $m) / $p * 100 | . * 10 | round / 10')
	if jq -en --argjson g "$gain" --argjson t "$HIGH_RISK_GAIN_PCT" '$g >= $t' >/dev/null; then
		review+=("a $gain% gain")
		high_risk=1
	elif jq -en --argjson g "$gain" --argjson t "$REVIEW_GAIN_PCT" '$g >= $t' >/dev/null; then
		review+=("a $gain% gain")
	fi
	lines=$(git -C "$cwd" show --numstat --format= "$commit" 2>/dev/null | awk '{ n += $1 + $2 } END { print n + 0 }')
	[ "$lines" -lt "$REVIEW_LINES" ] || review+=("$lines changed lines")
	# a tag at each 10% step under the baseline
	base=$(jq -r '.session.baseline_metric // empty' <<<"$input")
	if [ -n "$base" ]; then
		step=$(jq -n --argjson b "$base" --argjson m "$metric" '(($b - $m) / $b * 10 | floor) * 10')
		was=$(jq -n --argjson b "$base" --argjson p "$prev" '(($b - $p) / $b * 10 | floor) * 10')
		[ "$step" -le "$was" ] || git -C "$cwd" tag -f "perf/$session/minus-$step" "$commit" >/dev/null 2>&1 || true
	fi
fi
if [ ${#review[@]} -gt 0 ]; then
	why=$(IFS=,; echo "${review[*]}")
	rev_model=$(jq -r '.models.reviewer // "claude-bridge/claude-opus-5-6:high"' "$T")
	rev_alt=$(jq -r '.models.reviewer_alt // "antigravity/gemini-4-neon:high"' "$T")
	if [ "$high_risk" = 1 ]; then
		echo "[perf] BLOCKING REVIEW DUE for #$run ($commit): ${why//,/, }. Dispatch deckhand.reviewer NOW (model $rev_model, or $rev_alt if same as author; brief: $shared/REVIEW_BRIEF.md) and wait for its verdict before editing the next experiment so a bad keep does not pollute later commits."
	else
		echo "[perf] REVIEW DUE for #$run ($commit): ${why//,/, }. Dispatch deckhand.reviewer now, async (model $rev_model, or $rev_alt if same as author; brief: $shared/REVIEW_BRIEF.md); keep experimenting. When it reports: verify each finding yourself, then follow .auto/prompt.md, A kept run found wrong."
	fi
fi
