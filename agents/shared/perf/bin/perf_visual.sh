#!/usr/bin/env bash
# The look gate's mechanics (the protocol and its reasons: ../VISUAL_AND_ANTICHEAT_GATE.md).
#
#   perf_visual.sh baseline <target.json>             capture the reference tree twice: the reference and its noise floor
#   perf_visual.sh check <target.json> <run dir>      capture the candidate and compare; exit 0 same or approved,
#                                                     4 changed (needs a verdict), 5 the effective settings moved
#   perf_visual.sh approve <target.json> <run dir> <equivalent|improved> <reviewer model> <note>
#                                                     record a reviewer's verdict for exactly this tree
#   perf_visual.sh rebase <target.json> <run dir>     a kept, approved change becomes the reference (base-0 stays)
#   perf_visual.sh treehash <target.json>             the working tree's content hash (session files left out)
#
# State lives in <session dir>/visual: base-0 (the first reference, never replaced), base (the current one), base-b and
# noise.json (two captures of one tree), approvals/<treehash>.json. Captures run target.visual.capture_cmd under the
# machine-wide lock: a capture host uses the GPU a bench would be timing.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
mode=${1:?usage: perf_visual.sh baseline|check|approve|rebase|treehash <target.json> ...}
target=${2:?target.json}
vis=$(jq -r .session_dir "$target")/visual
wt=$(jq -r .worktree "$target")
lock=$(jq -r .lock "$target")
wait_s=$(jq -r .quiet.wait_s "$target")

treehash() {
	local idx
	idx=$(mktemp)
	(cd "$wt" && GIT_INDEX_FILE=$idx git read-tree HEAD && GIT_INDEX_FILE=$idx git add -A &&
		GIT_INDEX_FILE=$idx git rm -rf --cached --quiet --ignore-unmatch .auto &&
		GIT_INDEX_FILE=$idx git write-tree)
	rm -f "$idx"
}

capture() { # <shot dir>: the adapter leaves <view>-<hhmm>.png (and settings.json when it can) there
	local shots=$1 cmd
	mkdir -p "$shots"
	cmd=$(python3 "$here/perf_target.py" expand "$target" visual.capture_cmd "shot_dir=$shots" "prefix=perf-$$")
	case $cmd in VERIFY-BEFORE-INSTALL*) echo "perf_visual: the profile has no capture adapter yet (visual.capture_cmd is its placeholder)"; exit 1 ;; esac
	lockf -k -t "$wait_s" "$lock" bash -c "$cmd" >"$shots/capture.log" 2>&1 || {
		tail -n 15 "$shots/capture.log"
		echo "perf_visual: the capture failed ($shots/capture.log)"
		exit 1
	}
	ls "$shots"/*.png >/dev/null 2>&1 || { echo "perf_visual: the capture left no PNG in $shots"; exit 1; }
}

diff_args() {
	jq -r '"--mult \(.visual.noise_mult) --dssim-floor \(.visual.dssim_floor) --tile-floor \(.visual.tile_floor)"' "$target"
}

case $mode in
treehash) treehash ;;
baseline)
	rm -rf "$vis/base" "$vis/base-b"
	capture "$vis/base"
	capture "$vis/base-b"
	"$here/perf_imgdiff.py" noise "$vis/base" "$vis/base-b" --out "$vis/noise.json"
	[ -d "$vis/base-0" ] || cp -R "$vis/base" "$vis/base-0"
	;;
check)
	run=${3:?run dir}
	[ -f "$vis/noise.json" ] || { echo "perf_visual: no reference yet: run baseline first"; exit 1; }
	capture "$run/shots"
	if [ -f "$vis/base/settings.json" ] && [ -f "$run/shots/settings.json" ] &&
		! cmp -s "$vis/base/settings.json" "$run/shots/settings.json"; then
		echo "GATE  visual: the effective quality settings differ from the reference's ($run/shots/settings.json)"
		exit 5
	fi
	code=0
	# shellcheck disable=SC2046
	"$here/perf_imgdiff.py" compare "$vis/base" "$run/shots" --noise "$vis/noise.json" --out "$run/visual" $(diff_args) || code=$?
	[ $code = 4 ] || exit $code
	hash=$(treehash)
	ok=$vis/approvals/$hash.json
	if [ -f "$ok" ]; then
		echo "VISUAL changed, approved as $(jq -r .verdict "$ok") by $(jq -r .by "$ok"): $(jq -r .note "$ok")"
		cp "$ok" "$run/visual/approval.json"
		exit 0
	fi
	echo "GATE  visual: the picture changed and tree $hash has no verdict. Blind pairs: $run/visual/blind (X/Y; key.json is not the reviewer's)."
	exit 4
	;;
approve)
	run=${3:?run dir}; verdict=${4:?equivalent|improved}; by=${5:?reviewer model}; note=${6:?note}
	case $verdict in equivalent | improved) ;; *) echo "perf_visual: only equivalent or improved is an approval, not $verdict"; exit 2 ;; esac
	mkdir -p "$vis/approvals"
	hash=$(treehash)
	jq -n --arg v "$verdict" --arg by "$by" --arg note "$note" --arg run "$run" --arg tree "$hash" \
		'{verdict: $v, by: $by, note: $note, run: $run, tree: $tree}' >"$vis/approvals/$hash.json"
	echo "approved tree $hash as $verdict"
	;;
rebase)
	run=${3:?run dir}
	[ -d "$run/shots" ] || { echo "perf_visual: $run has no shots"; exit 1; }
	rm -rf "$vis/base"
	cp -R "$run/shots" "$vis/base"
	echo "the look reference is now $run/shots (the first reference stays in $vis/base-0)"
	;;
*) echo "perf_visual: no mode $mode"; exit 2 ;;
esac
