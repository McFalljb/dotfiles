#!/usr/bin/env bash
# One serialized, quiet-checked measurement: the target's bench, built once and run bench.repeats times, under the
# machine-wide lock, into <run dir>/rep-N/{summary.json,frames.csv,segments.json}.
#
#   perf_bench.sh <target.json> <run dir> [--probe]
#
# The lock (target.lock) is held from the build to the last repeat: the build writes into the game's folder, which
# every lane shares, and two GPU benches at once measure each other. A verdict run first waits for a quiet machine
# (perf_quiet.sh, up to quiet.wait_s). --probe is a lane's direction check: one repeat, no quiet wait, and its numbers
# are marked noisy (other lanes are building): good for a 10% effect, never for a verdict.
# Prints `TIMING start|end build|bench` lines (pi-autoresearch spans) and one line per repeat; the bench's own output
# goes to <run dir>/bench.log.
# Exit: 0; 75 the instrument is not usable now (not quiet, or no lock in quiet.wait_s): nothing was measured and the
# change is not at fault; anything else is the bench's own exit (a failed build or run).
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
target=${1:?usage: perf_bench.sh <target.json> <run dir> [--probe]}
run=${2:?usage: perf_bench.sh <target.json> <run dir> [--probe]}
probe=0 locked=0
shift 2
for a in "$@"; do
	case $a in
	--probe) probe=1 ;;
	--locked) locked=1 ;;
	*) echo "perf_bench: unknown argument $a" >&2; exit 2 ;;
	esac
done
mkdir -p "$run"
run=$(cd "$run" && pwd)
lock=$(jq -r .lock "$target")
wait_s=$(jq -r .quiet.wait_s "$target")
between_wait_s=$(jq -r '.quiet.between_wait_s // 60' "$target" | awk '{printf "%.0f", $1 + 0}')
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
	python3 -c '
import ctypes, sys
if sys.platform != "darwin":
    print("unknown")
    sys.exit(0)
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
		sysctl -n vm.loadavg 2>/dev/null | awk '{print $2}' || echo unknown
	else
		awk '{print $1}' /proc/loadavg 2>/dev/null || echo unknown
	fi
}

if [ $locked = 0 ]; then
	echo "TIMING start lock_wait"
	code=0
	again=("$0" "$target" "$run" --locked)
	[ $probe = 0 ] || again+=(--probe)
	lockf -k -t "$wait_s" "$lock" "${again[@]}" || code=$?
	# lockf's own failures: 75 no lock in time, 73 the lock file could not be made
	[ $code != 73 ] || code=75
	exit $code
fi
echo "TIMING end lock_wait"

if [ $probe = 0 ]; then
	echo "TIMING start quiet_wait"
	waited=0
	until why=$("$here/perf_quiet.sh" "$target"); do
		if [ "$waited" -ge "$wait_s" ]; then
			echo "TIMING end quiet_wait"
			echo "perf_bench: $why (waited ${waited}s)"
			exit 75
		fi
		sleep 60
		waited=$((waited + 60))
	done
	echo "TIMING end quiet_wait"
	echo "perf_bench: $why"
fi

repeats=$(jq -r .bench.repeats "$target")
[ $probe = 0 ] || repeats=1
build_marker=$(jq -r '.bench.build_marker // ""' "$target")
run_marker=$(jq -r '.bench.run_marker // ""' "$target")
{
	echo "when: $(date -u +%Y-%m-%dT%H:%M:%SZ)  probe: $probe  repeats: $repeats"
	echo "uptime: $(uptime)"
	for key in worktree companion; do
		d=$(jq -r ".$key // empty" "$target")
		[ -z "$d" ] || echo "$key: $d $(git -C "$d" rev-parse --short=12 HEAD 2>/dev/null || echo not-git)"
	done
} >"$run/env.txt"

# The bench's lines go to bench.log; its two marker lines become the build and bench spans.
spans() {
	local state=none line
	while IFS= read -r line; do
		printf '%s\n' "$line" >>"$run/bench.log"
		if [ -n "$build_marker" ] && [[ $line == *"$build_marker"* ]]; then
			echo "TIMING start build"; state=build
		elif [ -n "$run_marker" ] && [[ $line == *"$run_marker"* ]]; then
			[ $state != build ] || echo "TIMING end build"
			echo "TIMING start bench"; state=bench
		fi
	done
	[ $state != build ] || echo "TIMING end build"
	[ $state != bench ] || echo "TIMING end bench"
}

for i in $(seq 1 "$repeats"); do
	key=bench.cmd
	[ "$i" = 1 ] || key=bench.rerun_cmd
	cmd=$(python3 "$here/perf_target.py" expand "$target" "$key" "run_dir=$run")
	out=$(python3 "$here/perf_target.py" expand "$target" bench.out "run_dir=$run")
	code=0
	if command -v caffeinate >/dev/null 2>&1; then
		caffeinate -di bash -c "$cmd" 2>&1 | spans || code=${PIPESTATUS[0]}
	else
		bash -c "$cmd" 2>&1 | spans || code=${PIPESTATUS[0]}
	fi
	if [ "$code" != 0 ]; then
		tail -n 25 "$run/bench.log"
		echo "perf_bench: repeat $i failed (exit $code): $run/bench.log"
		exit "$code"
	fi
	mkdir -p "$run/rep-$i"
	cp "$out/summary.json" "$run/rep-$i/"
	[ ! -f "$out/frames.csv" ] || cp "$out/frames.csv" "$run/rep-$i/"
	[ ! -f "$out/segments.json" ] || cp "$out/segments.json" "$run/rep-$i/"
	echo "perf_bench: repeat $i of $repeats done$([ $probe = 0 ] || echo ' (probe: noisy)')"
	if [ $probe = 0 ] && [ "$i" -lt "$repeats" ]; then
		cool_waited=0
		cool_why=""
		while true; do
			th=$(thermal_state)
			ld=$(load_1m)
			quiet_ok=0
			cool_why=$("$here/perf_quiet.sh" "$target") && quiet_ok=1 || true
			th_ok=0
			thermal_ok "$th" "$max_thermal" && th_ok=1 || true
			if [ $quiet_ok = 1 ] && [ $th_ok = 1 ]; then
				echo "between rep-$i and rep-$((i + 1)): $cool_why thermal=$th (max=$max_thermal) load=$ld waited=${cool_waited}s" >>"$run/env.txt"
				break
			fi
			reason="$cool_why"
			[ $th_ok = 1 ] || reason="${reason}; thermal=$th exceeds max_thermal=$max_thermal"
			echo "between rep-$i and rep-$((i + 1)): $reason load=$ld waited=${cool_waited}s" >>"$run/env.txt"
			if [ "$cool_waited" -ge "$between_wait_s" ]; then
				echo "WARNING between rep-$i and rep-$((i + 1)): proceeding after ${cool_waited}s cooldown cap ($reason; load=$ld)" >>"$run/env.txt"
				echo "perf_bench: warning: cooldown cap (${between_wait_s}s) reached before repeat $((i + 1)) ($reason)"
				break
			fi
			step=15
			rem=$((between_wait_s - cool_waited))
			[ "$rem" -lt "$step" ] && step=$rem
			[ "$step" -gt 0 ] || break
			sleep "$step"
			cool_waited=$((cool_waited + step))
		done
	fi
done
