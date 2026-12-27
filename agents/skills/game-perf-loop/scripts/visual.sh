#!/usr/bin/env bash
# Quality-Bar Visual Gate mechanics (protocol: ../references/QUALITY_AND_ANTICHEAT.md).
#
#   visual.sh baseline <target.json>
#   visual.sh check <target.json> <run_dir> [--reuse-shots]
#   visual.sh approve <target.json> <run_dir> <improved|equivalent|acceptable-minor> <reviewer_model> <note>
#   visual.sh rebase <target.json> <run_dir>
#   visual.sh treehash <target.json>
#
# Approvals bind to exact (treehash, ref_digest, shots_digest) captured in evidence.json so a
# working-tree change during review can never inherit approval for stale shots, and --reuse-shots
# preserves the original blind pairs without reshuffling.
#
# Exit codes on `check`:
#   0  = auto-pass (within noise/small band) OR approved for exact (treehash, ref_digest, shots_digest)
#   4  = non-catastrophic visible difference — needs blind Quality-Bar Look Review
#   5  = effective host settings.json drifted from baseline (anti-cheat fail)
#   6  = catastrophic visual failure (blank/black/NaN/magenta/size mismatch/missing capture)
#   75 = lock contention
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
mode=${1:?usage: visual.sh baseline|check|approve|rebase|treehash <target.json> ...}
target=${2:?target.json}
vis=$(jq -r .session_dir "$target")/visual
wt=$(jq -r .worktree "$target")
lock=$(jq -r '.lock // "/tmp/keel-perf.lock"' "$target")
wait_s=$(jq -r '.quiet.wait_s // 900' "$target")

treehash() {
	local idx out rc=0
	idx=$(mktemp)
	out=$(cd "$wt" && GIT_INDEX_FILE=$idx git read-tree HEAD && GIT_INDEX_FILE=$idx git add -A &&
		GIT_INDEX_FILE=$idx git rm -rf --cached --quiet --ignore-unmatch .auto .perf &&
		GIT_INDEX_FILE=$idx git write-tree) || rc=$?
	rm -f "$idx"
	if [ "$rc" != 0 ] || [ -z "$out" ]; then
		echo "visual: failed to compute git treehash for $wt" >&2
		return 1
	fi
	printf '%s\n' "$out"
}

dir_digest() {
	python3 - "$1" <<'PY'
import hashlib, os, sys
root = sys.argv[1]
if not os.path.isdir(root):
    sys.exit(1)
names = sorted(n for n in os.listdir(root) if n.lower().endswith(".png") or n == "settings.json")
if not any(n.lower().endswith(".png") for n in names):
    sys.exit(1)
h = hashlib.sha256()
for n in names:
    h.update(n.encode("utf-8") + b"\0")
    with open(os.path.join(root, n), "rb") as f:
        h.update(f.read())
    h.update(b"\0")
print(h.hexdigest())
PY
}

capture() {
	local shots=$1 cmd rc=0
	rm -rf "$shots"
	mkdir -p "$shots"
	cmd=$(python3 "$here/target.py" expand "$target" visual.capture_cmd "shot_dir=$shots" "prefix=perf-$$")
	[ -n "$cmd" ] || { echo "visual: visual.capture_cmd is empty" >&2; exit 1; }
	python3 "$here/lock_exec.py" "$lock" "$wait_s" -- bash -c "$cmd" >"$shots/capture.log" 2>&1 || rc=$?
	if [ "$rc" = 75 ]; then
		echo "visual: machine lock contention (exit 75)" >&2
		exit 75
	fi
	if [ "$rc" != 0 ]; then
		tail -n 20 "$shots/capture.log" >&2
		echo "visual: capture failed ($shots/capture.log)" >&2
		exit 1
	fi
	ls "$shots"/*.png >/dev/null 2>&1 || { echo "visual: capture left no PNG in $shots" >&2; exit 6; }
}

diff_args() {
	jq -r '"--mult \(.visual.noise_mult // 3.0) --dssim-floor \(.visual.dssim_floor // 0.008) --tile-floor \(.visual.tile_floor // 0.06) --shift-floor \(.visual.shift_floor // 0.015) --catastrophic-dssim \(.visual.catastrophic_dssim // 0.35)"' "$target"
}

approval_matches() {
	local ok_file=$1 want_tree=$2 want_ref=$3 want_shots=$4
	[ -f "$ok_file" ] || return 1
	[ "$(jq -r '.tree // empty' "$ok_file")" = "$want_tree" ] &&
		[ "$(jq -r '.ref_digest // empty' "$ok_file")" = "$want_ref" ] &&
		[ "$(jq -r '.shots_digest // empty' "$ok_file")" = "$want_shots" ]
}

case $mode in
treehash) treehash ;;
baseline)
	rm -rf "$vis/base" "$vis/base-b"
	capture "$vis/base"
	capture "$vis/base-b"
	"$here/imgdiff.py" noise "$vis/base" "$vis/base-b" --out "$vis/noise.json" \
		--catastrophic-dssim "$(jq -r '.visual.catastrophic_dssim // 0.35' "$target")"
	[ -d "$vis/base-0" ] || cp -R "$vis/base" "$vis/base-0"
	;;
check)
	run=${3:?run_dir}
	reuse=${4:-}
	[ -f "$vis/noise.json" ] || { echo "visual: no reference yet (run baseline first)" >&2; exit 1; }
	hash=$(treehash)
	ref_digest=$(dir_digest "$vis/base") || { echo "visual: invalid baseline shots in $vis/base" >&2; exit 6; }

	if [ "$reuse" = "--reuse-shots" ]; then
		# Fail closed: never trigger a fresh capture or reshuffle blind pairs on --reuse-shots.
		[ -d "$run/shots" ] && [ -f "$run/visual/evidence.json" ] && [ -f "$run/visual/compare.json" ] || {
			echo "visual: --reuse-shots requires existing shots, evidence.json, and compare.json in $run" >&2
			exit 1
		}
		shots_digest=$(dir_digest "$run/shots") || { echo "visual: missing PNGs in $run/shots" >&2; exit 6; }
		ev_tree=$(jq -r '.tree // empty' "$run/visual/evidence.json")
		ev_ref=$(jq -r '.ref_digest // empty' "$run/visual/evidence.json")
		ev_shots=$(jq -r '.shots_digest // empty' "$run/visual/evidence.json")
		if [ "$ev_tree" != "$hash" ] || [ "$ev_ref" != "$ref_digest" ] || [ "$ev_shots" != "$shots_digest" ]; then
			echo "visual: tree, reference, or shots changed since evidence was recorded (refusing --reuse-shots)" >&2
			exit 1
		fi
		verdict=$(jq -r '.verdict // empty' "$run/visual/compare.json")
		if [ "$verdict" = "catastrophic" ]; then
			exit 6
		fi
		if [ "$verdict" = "same" ]; then
			exit 0
		fi
		ok="$vis/approvals/${hash}-${shots_digest:0:12}.json"
		if approval_matches "$ok" "$hash" "$ref_digest" "$shots_digest"; then
			echo "VISUAL approved as $(jq -r .verdict "$ok") by $(jq -r .by "$ok"): $(jq -r .note "$ok")"
			cp "$ok" "$run/visual/approval.json"
			exit 0
		fi
		echo "GATE  visual: no matching approval for tree $hash (shots ${shots_digest:0:12})"
		exit 4
	fi

	capture "$run/shots"
	if [ -f "$vis/base/settings.json" ] && [ -f "$run/shots/settings.json" ] &&
		! cmp -s "$vis/base/settings.json" "$run/shots/settings.json"; then
		echo "GATE  visual: effective settings drifted from reference ($run/shots/settings.json)" >&2
		exit 5
	fi
	shots_digest=$(dir_digest "$run/shots") || { echo "visual: missing PNGs in $run/shots" >&2; exit 6; }

	code=0
	# shellcheck disable=SC2046
	"$here/imgdiff.py" compare "$vis/base" "$run/shots" --noise "$vis/noise.json" --out "$run/visual" $(diff_args) || code=$?
	mkdir -p "$run/visual"
	jq -n --arg tree "$hash" --arg rd "$ref_digest" --arg sd "$shots_digest" \
		'{tree: $tree, ref_digest: $rd, shots_digest: $sd}' >"$run/visual/evidence.json"

	if [ "$code" = 0 ] || [ "$code" = 6 ]; then
		exit "$code"
	fi
	if [ "$code" != 4 ]; then
		exit "$code"
	fi
	ok="$vis/approvals/${hash}-${shots_digest:0:12}.json"
	if approval_matches "$ok" "$hash" "$ref_digest" "$shots_digest"; then
		echo "VISUAL approved as $(jq -r .verdict "$ok") by $(jq -r .by "$ok"): $(jq -r .note "$ok")"
		cp "$ok" "$run/visual/approval.json"
		exit 0
	fi
	echo "GATE  visual: non-catastrophic difference on tree $hash needs Quality-Bar Look Review. Blind pairs: $run/visual/blind (hide key.json); contact strips: $run/visual/*.compare.png"
	exit 4
	;;
approve)
	run=${3:?run_dir}
	verdict=${4:?improved|equivalent|acceptable-minor}
	by=${5:?reviewer_model}
	note=${6:?note}
	case $verdict in
	improved | equivalent | acceptable-minor) ;;
	*) echo "visual: approval verdict must be improved, equivalent, or acceptable-minor (not $verdict)" >&2; exit 2 ;;
	esac
	ev="$run/visual/evidence.json"
	[ -f "$ev" ] || { echo "visual: missing $ev (run visual.sh check before approve)" >&2; exit 1; }
	hash=$(treehash)
	ev_tree=$(jq -r '.tree // empty' "$ev")
	ev_ref=$(jq -r '.ref_digest // empty' "$ev")
	ev_shots=$(jq -r '.shots_digest // empty' "$ev")
	cur_shots=$(dir_digest "$run/shots") || { echo "visual: missing shots in $run/shots" >&2; exit 1; }
	if [ "$hash" != "$ev_tree" ] || [ "$cur_shots" != "$ev_shots" ]; then
		echo "visual: refused approve — worktree or shots changed since visual.sh check (expected tree $ev_tree, got $hash)" >&2
		exit 1
	fi
	mkdir -p "$vis/approvals"
	ok="$vis/approvals/${hash}-${ev_shots:0:12}.json"
	jq -n --arg v "$verdict" --arg by "$by" --arg note "$note" --arg run "$run" \
		--arg tree "$hash" --arg rd "$ev_ref" --arg sd "$ev_shots" \
		'{verdict: $v, by: $by, note: $note, run: $run, tree: $tree, ref_digest: $rd, shots_digest: $sd}' >"$ok"
	echo "approved tree $hash (shots ${ev_shots:0:12}) as $verdict"
	;;
rebase)
	run=${3:?run_dir}
	[ -d "$run/shots" ] || { echo "visual: $run has no shots" >&2; exit 1; }
	rm -rf "$vis/base"
	cp -R "$run/shots" "$vis/base"
	echo "visual reference updated to $run/shots (session start remains in $vis/base-0)"
	;;
*) echo "visual: unknown mode $mode" >&2; exit 2 ;;
esac
