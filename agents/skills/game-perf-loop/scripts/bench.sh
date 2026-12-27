#!/usr/bin/env bash
# Serialized, quiet-checked benchmark runner under one portable fail-closed machine lock.
#
#   bench.sh <target.json> <run_dir> [--locked]
#
# Exit 0 on success, 75 when host is not quiet / thermal throttled / lock contention, other on build/run failure.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
target=${1:?usage: bench.sh <target.json> <run_dir> [--locked]}
run=${2:?run_dir}
shift 2
locked=0
for a in "$@"; do
	case $a in
	--locked) locked=1 ;;
	*) echo "bench: unknown argument $a" >&2; exit 2 ;;
	esac
done

mkdir -p "$run"
run=$(cd "$run" && pwd)
lock=$(jq -r '.lock // "/tmp/keel-perf.lock"' "$target")
wait_s=$(jq -r '.quiet.wait_s // 900' "$target")
between_wait_s=$(jq -r '.quiet.between_wait_s // 45' "$target" | awk '{printf "%.0f", $1 + 0}')
max_thermal=$(jq -r '.score.max_thermal // "fair"' "$target")

thermal_rank() {
	case $1 in
	nominal) echo 0 ;;
	fair) echo 1 ;;
	serious) echo 2 ;;
	critical) echo 3 ;;
	*) echo -1 ;;
	esac
}

thermal_ok() {
	local r_now r_max
	r_now=$(thermal_rank "$1")
	r_max=$(thermal_rank "$2")
	[ "$r_now" -lt 0 ] || [ "$r_max" -lt 0 ] || [ "$r_now" -le "$r_max" ]
}

thermal_state() {
	if [ "$(uname)" != Darwin ]; then
		echo unknown
		return
	fi
	python3 -c '
import ctypes
try:
    objc = ctypes.CDLL("/usr/lib/libobjc.dylib")
    ctypes.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
    objc.objc_getClass.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = [ctypes.c_char_p]
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]
    msg_ptr = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
    msg_long = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
    cls = objc.objc_getClass(b"NSProcessInfo")
    pi = msg_ptr(cls, objc.sel_registerName(b"processInfo")) if cls else None
    st = msg_long(pi, objc.sel_registerName(b"thermalState")) if pi else -1
    print({0: "nominal", 1: "fair", 2: "serious", 3: "critical"}.get(st, "unknown"))
except Exception:
    print("unknown")
' 2>/dev/null || echo unknown
}

load_1m() {
	if [ "$(uname)" = Darwin ]; then
		sysctl -n vm.loadavg | awk '{print $2}'
	else
		awk '{print $1}' /proc/loadavg
	fi
}

if [ "$locked" = 0 ]; then
	exec python3 "$here/lock_exec.py" "$lock" "$wait_s" -- "$0" "$target" "$run" --locked
fi

wait_for_quiet() {
	local limit=$1 deadline msg th
	deadline=$(($(date +%s) + limit))
	while true; do
		th=$(thermal_state)
		if thermal_ok "$th" "$max_thermal" && msg=$("$here/quiet.sh" "$target"); then
			return 0
		fi
		if [ "$(date +%s)" -ge "$deadline" ]; then
			echo "bench: host not quiet/cool after ${limit}s (thermal=$th; ${msg:-quiet failed})" >&2
			return 75
		fi
		sleep 3
	done
}

wait_for_quiet "$wait_s" || exit 75

repeats=$(jq -r '.bench.repeats // 2' "$target")
cmd=$(python3 "$here/target.py" expand "$target" bench.cmd "run_dir=$run")
rerun=$(python3 "$here/target.py" expand "$target" bench.rerun_cmd "run_dir=$run")
out_link=$(python3 "$here/target.py" expand "$target" bench.out "run_dir=$run")
report_tpl=$(jq -r '.bench.report_cmd // empty' "$target")

log=$run/bench.log
: >"$log"

for i in $(seq 1 "$repeats"); do
	if [ "$i" -gt 1 ]; then
		wait_for_quiet "$between_wait_s" || exit 75
	fi

	t_start=$(thermal_state)
	l_start=$(load_1m)
	run_cmd=$cmd
	[ "$i" -gt 1 ] && [ -n "$rerun" ] && run_cmd=$rerun

	if ! bash -c "$run_cmd" >>"$log" 2>&1; then
		tail -n 30 "$log" >&2
		echo "bench: repeat $i failed ($log)" >&2
		exit 1
	fi

	t_end=$(thermal_state)
	l_end=$(load_1m)

	src=$out_link
	[ -e "$src" ] || { echo "bench: expected output at $src after repeat $i" >&2; exit 1; }
	src=$(cd "$src" && pwd)

	if [ -n "$report_tpl" ]; then
		rcmd=$(python3 "$here/target.py" expand "$target" bench.report_cmd "run_dir=$run" "bench_out=$src")
		bash -c "$rcmd" >>"$log" 2>&1 || true
	fi

	dst="$run/rep-$i"
	rm -rf "$dst"
	mkdir -p "$dst"
	for f in summary.json frames.csv frames.rows report.json raw.log segments.json; do
		[ -f "$src/$f" ] && cp "$src/$f" "$dst/$f"
	done
	[ -f "$dst/summary.json" ] || { echo "bench: missing summary.json in $src" >&2; exit 1; }

	tmp="$dst/summary.tmp.json"
	jq --arg ts "$t_start" --arg te "$t_end" --arg ls "$l_start" --arg le "$l_end" \
		'.meta = ((.meta // {}) + {thermal_start: $ts, thermal_end: $te, load_start: $ls, load_end: $le})' \
		"$dst/summary.json" >"$tmp" && mv "$tmp" "$dst/summary.json"
	echo "bench: rep-$i ok (thermal ${t_start}->${t_end}, load ${l_start}->${l_end})"
done
