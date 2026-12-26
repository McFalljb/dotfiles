#!/usr/bin/env bash
# Is this machine fit to time a GPU bench right now? Prints one line of reasons; exit 0 quiet, 75 not.
#   perf_quiet.sh <target.json>
# Quiet: on AC power, low power mode off, no thermal warning, the 1-minute load under quiet.max_load, and none of
# quiet.forbid_procs running (a live editor or game host shares the GPU). It reports; it never stops a process.
set -euo pipefail
t=${1:?usage: perf_quiet.sh <target.json>}
max_load=$(jq -r '.quiet.max_load' "$t"); require_ac=$(jq -r '.quiet.require_ac' "$t")
why=()
if [ "$(uname)" = Darwin ]; then
	[ "$require_ac" != true ] || pmset -g batt | head -1 | grep -q 'AC Power' || why+=("on battery")
	[ "$(pmset -g | awk '/lowpowermode/ {print $2}')" != 1 ] || why+=("low power mode is on")
	therm=$(pmset -g therm 2>/dev/null || true)
	grep -q 'No thermal warning level has been recorded' <<<"$therm" || why+=("a thermal warning is recorded")
	grep -q 'No performance warning level has been recorded' <<<"$therm" || why+=("a performance warning is recorded")
	cpu_lim=$(awk '/CPU_Speed_Limit/ {print $3}' <<<"$therm" | head -n 1)
	[ -z "$cpu_lim" ] || [ "$cpu_lim" -ge 100 ] || why+=("CPU_Speed_Limit is ${cpu_lim}%")
	load=$(sysctl -n vm.loadavg | awk '{print $2}')
else
	load=$(awk '{print $1}' /proc/loadavg)
fi
awk -v l="$load" -v m="$max_load" 'BEGIN { exit !(l > m) }' && why+=("load $load is over $max_load")
while IFS= read -r proc; do
	[ -n "$proc" ] || continue
	pids=$(pgrep -x "$proc" | tr '\n' ' ' || true)
	[ -z "$pids" ] || why+=("$proc is running (pid ${pids% })")
done < <(jq -r '.quiet.forbid_procs[]' "$t")
if [ ${#why[@]} -eq 0 ]; then echo "quiet: load $load"; exit 0; fi
(IFS=';'; echo "not quiet: ${why[*]}")
exit 75
