#!/usr/bin/env bash
# .auto/hooks/before.sh: the prospective steer, before every iteration. It steers; it cannot gate (pi-autoresearch has
# already committed or reverted by the time a hook runs: the gates are measure.sh's and checks.sh's). It must stay
# fast (30 s kill) and short (8 KB): local files only, a few jq passes, one git stat.
# Reads what the agent writes for itself in run_experiment: asi.hotspot, asi.class, the status. Steers on:
#   budget     how many iterations and hours are left; the last one; the end
#   learned    the last three runs' learnings, so they outlive a compaction
#   thrash     3 non-keeps running on one hotspot: rotate to the next hotspot, or think again structurally
#   timid      the last 3 keeps each gained under 3%: the next experiment is architectural, sketched first
#   research   the next hotspot has no researcher note yet
#   bloat      the session has added much more code than it removed: simplifier before more
set -euo pipefail

readonly ROTATE_AFTER=3 TIMID_PCT=3 TIMID_KEEPS=3 BLOAT_LINES=400

input=$(cat)
cwd=$(jq -r .cwd <<<"$input")
A=$cwd/.auto
T=$A/target.json
log=$A/log.jsonl
[ -f "$T" ] || exit 0
shared=$(jq -r .shared "$T")

if [ ! -s "$log" ] || [ "$(jq -r '.session.run_count' <<<"$input")" = 0 ]; then
	echo "[perf] Start: init_experiment {name: \"$(jq -r .session "$T")\", metric_name: \"score\", metric_unit: \"\", direction: \"lower\"}, then run_experiment {description: \"baseline\"} on the untouched tree. Playbook: .auto/prompt.md."
	exit 0
fi

# ---- budget
iterations=$(jq -r .iterations "$T")
logged=$(jq -c 'select(.run != null)' "$log" | wc -l | tr -d ' ')
left=$((iterations + 1 - logged))
hours=$(jq -r '"\((now - .created_s) / 360 | floor / 10) of \(.max_hours) h"' "$T")
if [ "$left" -le 0 ]; then
	echo "[perf] BUDGET SPENT ($logged runs, $hours). Stop experimenting: do .auto/prompt.md's Finish, then end your turn."
	exit 0
fi
echo "[perf] iteration $logged of $iterations next; $left left; $hours.$([ "$left" != 1 ] || echo ' This is the LAST: spend it on the best remaining sketch, then Finish.')"

# ---- this segment's runs, newest last: status, hotspot, metric
runs=$(jq -s -c '
	(map(select(.run != null)) | last | .segment) as $s
	| map(select(.run != null and .segment == $s) | {run, status, metric, hotspot: (.asi.hotspot // "unnamed"), class: (.asi.class // "")})' "$log")
last_hot=$(jq -r 'last | .hotspot' <<<"$runs")

# ---- where the time is: the newest score.json's hotspots (written by perf_score.py)
score=
[ ! -d "$A/runs" ] || score=$(find "$A/runs" -maxdepth 2 -name score.json | sort | tail -n 1)
if [ -n "$score" ]; then
	echo "[perf] hotspots: $(jq -r '[.hotspots[:6][] | "\(.name) \(.ms) ms" + (if .share_pct then " (\(.share_pct)%)" else " (hitch)" end)] | join("; ")' "$score")"
	[ "$last_hot" != unnamed ] || last_hot=$(jq -r '.hotspots[0].name' "$score") # no experiment yet: the top one
fi

# ---- what the last runs taught (prev_learning lands in asi.learning, which the compaction summary does not print)
learned=$(jq -s -r '[.[] | select(.run != null and .asi.learning != null)] | .[-3:] | map("#\(.run) \(.asi.learning | .[0:160])") | join(" | ")' "$log")
[ -z "$learned" ] || echo "[perf] learned: $learned"

# ---- thrash: non-keeps on the last hotspot since its last keep
streak=$(jq --arg h "$last_hot" '[.[] | select(.hotspot == $h)] | (map(.status == "keep") | rindex(true) // -1) as $k | .[$k + 1:] | length' <<<"$runs")
if [ "$streak" -ge "$ROTATE_AFTER" ]; then
	next=
	[ -z "$score" ] || next=$(jq -r --argjson runs "$runs" --argjson n "$ROTATE_AFTER" '
		[.hotspots[].name] - [$runs | group_by(.hotspot)[] | select((map(.status == "keep") | rindex(true) // -1) as $k | (.[$k + 1:] | length) >= $n) | .[0].hotspot]
		| first // empty' "$score")
	if [ -n "$next" ]; then
		echo "[perf] THRASH: $streak non-keeps running on \"$last_hot\". Rotate: the next experiment targets \"$next\". Note in .auto/ideas.md what would justify coming back."
		last_hot=$next
	else
		echo "[perf] THRASH: every top hotspot has $ROTATE_AFTER non-keeps running. Stop varying: re-read the sketches against the measured numbers, and dispatch deckhand.researcher for a design that removes a whole pass or stage (brief: $shared/RESEARCH_SOURCES.md, Brief)."
	fi
fi

# ---- timid: the last keeps were all small
timid=$(jq --argjson n "$TIMID_KEEPS" --argjson pct "$TIMID_PCT" '
	[.[] | select(.status == "keep") | .metric] as $m
	| if ($m | length) <= $n then false
	  else [range(($m | length) - $n; $m | length) | ($m[. - 1] - $m[.]) / $m[. - 1] * 100] | all(. < $pct) end' <<<"$runs")
[ "$timid" != true ] || echo "[perf] TIMID: the last $TIMID_KEEPS keeps each gained under $TIMID_PCT%. The next experiment is class architectural: its sketch predicts 2x or more on its hotspot before any code ($shared/PERF_PRINCIPLES.md, The sketch)."

# ---- research: a note per hotspot, written once
slug=$(tr -c 'a-zA-Z0-9\n' '-' <<<"$last_hot" | tr '[:upper:]' '[:lower:]')
[ "$last_hot" = unnamed ] || [ -f "$A/research/$slug.md" ] || echo "[perf] RESEARCH: no note for \"$last_hot\" yet. Dispatch deckhand.researcher (async) and save its report as .auto/research/$slug.md; keep experimenting meanwhile (brief: $shared/RESEARCH_SOURCES.md, Brief)."

# ---- bloat: net lines since the segment's baseline commit
base_run=$(jq -r '[.[] | select(.status == "keep")] | first | .run // empty' <<<"$runs")
base_commit=
[ -z "$base_run" ] || base_commit=$(jq -r --argjson r "$base_run" 'select(.run == $r) | .commit // empty' "$log" | head -n 1)
if [ -n "$base_commit" ]; then
	net=$(git -C "$cwd" diff --numstat "$base_commit" HEAD -- . ':(exclude).auto' 2>/dev/null | awk '{ a += $1; d += $2 } END { print a - d + 0 }')
	done_n=0
	[ ! -d "$A/simplify" ] || done_n=$(find "$A/simplify" -name '*.md' | wc -l | tr -d ' ')
	if [ "$net" -gt $((BLOAT_LINES * (done_n + 1))) ]; then
		echo "[perf] BLOAT: +$net net lines since the baseline. Before another additive experiment, run deckhand.simplifier on the kept diff ($base_commit..HEAD) and save its report as .auto/simplify/$((done_n + 1)).md; a simplification that ties is kept with keep_on_tie."
	fi
fi
