#!/usr/bin/env bash
# Isolated visual capture adapter for Keel games (supports clear, rain, storm, snow slots).
# Always operates on the ALREADY-ISOLATED --keel and --game checkouts created by provision.sh,
# validates every ctl.sh JSON reply (.ok == true), and verifies freshly written PNGs.
#
#   capture_keel_game.sh --keel <isolated_keel> --game <isolated_game>
#                        --quality <Low|Medium|High|Ultra> --shot-dir <dir>
#                        [--views "village river_foam ..."]
#                        [--slots "1300:clear 2300:clear 1330:rain"]
#                        [--scene slice]
#
# Writes <shot_dir>/<view>-<hhmm>-<weather>.png and <shot_dir>/settings.json. Always stops host on exit.
set -euo pipefail

keel='' game='' quality='' shot_dir='' scene='slice'
views="village river_foam tarn_fog cove north_ridge"
slots="1300:clear 2300:clear 1330:rain"

while [ $# -gt 0 ]; do
	case $1 in
	--keel) keel=${2:?}; shift 2 ;;
	--game) game=${2:?}; shift 2 ;;
	--quality) quality=${2:?}; shift 2 ;;
	--shot-dir) shot_dir=${2:?}; shift 2 ;;
	--views) views=${2:?}; shift 2 ;;
	--slots) slots=${2:?}; shift 2 ;;
	--scene) scene=${2:?}; shift 2 ;;
	*) echo "capture_keel_game: unknown argument $1" >&2; exit 2 ;;
	esac
done

[ -d "$keel" ] && [ -d "$game" ] && [ -n "$quality" ] && [ -n "$shot_dir" ] || {
	echo "usage: capture_keel_game.sh --keel <isolated_keel> --game <isolated_game> --quality <Q> --shot-dir <dir>" >&2
	exit 2
}

keel=$(cd "$keel" && pwd)
game=$(cd "$game" && pwd)
mkdir -p "$shot_dir"
shot_dir=$(cd "$shot_dir" && pwd)

# Build inside the isolated Keel checkout (never touches the user's shared Keel host or live game checkout).
(cd "$keel" && env TMPDIR=/tmp devbox run -c "$keel" -- ./build.sh quick --fast "$game")

dylib=$(ls "$game"/build/*.dylib "$game"/build/*.so 2>/dev/null | head -n 1 || true)
[ -n "$dylib" ] || { echo "capture_keel_game: no built game dylib/so in $game/build" >&2; exit 1; }
game_slug=$(basename "$dylib" | sed 's/\.\(dylib\|so\)$//')

inst="perfcap-$$"
rel_sock="build/${game_slug}-${inst}.sock"
sock="$game/$rel_sock"
rm -f "$sock"
host_pid=''
cleanup() {
	if [ -n "$host_pid" ] && kill -0 "$host_pid" 2>/dev/null; then
		kill "$host_pid" 2>/dev/null || true
		wait "$host_pid" 2>/dev/null || true
	fi
	rm -f "$sock" "$shot_dir/.settle.png"
}
trap cleanup EXIT INT TERM

(cd "$game" && KEEL_BACKGROUND=1 KEEL_AGENT=perfcap KEEL_INSTANCE="$inst" \
	exec "$keel/build/keel" --scene "$scene" "$dylib") >"$shot_dir/host.log" 2>&1 &
host_pid=$!

# Strict ctl wrapper: fails whenever ctl.sh exits non-zero OR returns invalid JSON OR .ok != true.
ctl() {
	local out
	out=$(cd "$game" && KEEL_CTL="$rel_sock" KEEL_AGENT=perfcap KEEL_INSTANCE="$inst" "$keel/ctl.sh" "$@") || return 1
	if ! printf '%s\n' "$out" | jq -e '.ok == true' >/dev/null 2>&1; then
		echo "capture_keel_game: ctl $* failed: $out" >&2
		return 1
	fi
	printf '%s\n' "$out"
}

ready=0
for _ in $(seq 1 90); do
	if [ -S "$sock" ] && ctl status >/dev/null 2>&1; then
		ready=1
		break
	fi
	kill -0 "$host_pid" 2>/dev/null || { tail -n 30 "$shot_dir/host.log" >&2; echo "capture_keel_game: host exited early" >&2; exit 1; }
	sleep 0.5
done
[ "$ready" = 1 ] || { tail -n 30 "$shot_dir/host.log" >&2; echo "capture_keel_game: timed out waiting for $sock" >&2; exit 1; }

ctl status | grep -q '"playing":true' || ctl play >/dev/null
ctl time '{"minutes":0}' >/dev/null
ctl lua "{\"code\":\"pcall(function() require('world.weather').DAYS = {} end); local ok, err = engine.set_setting('quality', '$quality'); if not ok then error(tostring(err)) end; pcall(engine.set_setting, 'fps_cap', 'Display'); camera_tick = function() end; ui = function() end; ui_player = function() end; engine.camera_control(1, false); local p = engine.player(); if p then engine.player_control(p, false); if engine.behaviour_state(p) then engine.behaviour_detach(p) end end; return 'ok'\"}" >/dev/null
ctl set '{"path":"lighting.adapt","value":false}' >/dev/null 2>&1 || true

ctl lua '{"code":"local out = {}; for _, r in ipairs(engine.settings()) do out[r.name] = r.value end; local ks = {}; for k in pairs(out) do ks[#ks+1] = k end; table.sort(ks); local parts = {}; for _, k in ipairs(ks) do parts[#parts+1] = string.format(\"%q:%q\", k, tostring(out[k])) end; return \"{\" .. table.concat(parts, \",\") .. \"}\" "}' \
	| jq -er '.result.values[0]' >"$shot_dir/settings.json"
[ -s "$shot_dir/settings.json" ] || { echo "capture_keel_game: failed to read settings.json" >&2; exit 1; }
got_q=$(jq -r '.quality // empty' "$shot_dir/settings.json")
[ -z "$got_q" ] || [ "$got_q" = "$quality" ] || { echo "capture_keel_game: quality setting mismatch ($got_q != $quality)" >&2; exit 1; }

pose_for() {
	local v=$1
	if [ -f "$game/bench/capture_views.json" ]; then
		jq -er --arg v "$v" '.[$v] | map(tostring) | join(" ")' "$game/bench/capture_views.json"
		return
	fi
	case $v in
	village)     echo "0 22    0 4.5 22     0 2.0 -4" ;;
	river_foam)  echo "-44 -34 -44 3.0 -34  -42 0.5 -12" ;;
	tarn_fog)    echo "-37 -56 -37 2.5 -56  -44 1.0 -64" ;;
	cove)        echo "-30 44  -30 5.5 44   -11 1.0 62" ;;
	north_ridge) echo "6 -106  6 7.0 -106   0 2.0 -10" ;;
	*) echo "capture_keel_game: unknown view $v (define it in bench/capture_views.json)" >&2; exit 2 ;;
	esac
}

set_weather() {
	local w=$1 code
	case $w in
	clear | "")
		code='local ok, err = engine.weather(engine.scene(), {weather="", amount=0, wind={dir={0.6,-0.8}, strength=0.25, gust_size=12, gust_speed=2}}); if not ok then error(tostring(err)) end; return "ok"'
		;;
	rain)
		code='local ok, err = engine.weather(engine.scene(), {weather="rain", amount=1.0, wind={dir={0.5,-0.86}, strength=0.9, gust_size=10, gust_speed=4}}); if not ok then error(tostring(err)) end; return "ok"'
		;;
	storm)
		code='local ok, err = engine.weather(engine.scene(), {weather="storm", amount=1.0, wind={dir={0.45,-0.89}, strength=1.0, gust_size=8, gust_speed=6}}); if not ok then error(tostring(err)) end; return "ok"'
		;;
	snow)
		code='local ok, err = engine.weather(engine.scene(), {weather="snow", amount=1.0, wind={dir={0.4,-0.9}, strength=0.6, gust_size=12, gust_speed=3}}); if not ok then error(tostring(err)) end; return "ok"'
		;;
	*)
		code="local ok, err = engine.weather(engine.scene(), {weather='$w', amount=1.0}); if not ok then error(tostring(err)) end; return 'ok'"
		;;
	esac
	ctl lua "$(jq -nc --arg c "$code" '{code: $c}')" >/dev/null
}

fresh_capture() {
	local path=$1 extra=$2
	rm -f "$path"
	ctl capture "{\"path\":\"$path\",$extra}" >/dev/null
	[ -s "$path" ] || { echo "capture_keel_game: capture did not write $path" >&2; exit 1; }
}

stand_and_aim() {
	local px=$1 pz=$2 ex=$3 eyo=$4 ez=$5 tx=$6 tyo=$7 tz=$8
	ctl lua "{\"code\":\"local h = engine.terrain_height($px,$pz) or 5; engine.set_pos(engine.player(), $px, h + 1.1, $pz, 0); engine.set_vel(engine.player(), 0, 0, 0); return 'ok'\"}" >/dev/null
	fresh_capture "$shot_dir/.settle.png" '"max":64'
	local coords ey ty
	coords=$(ctl lua "{\"code\":\"local function gh(x,z) local h = engine.terrain_height(x,z) or 0; local w = engine.water_at(x,z,{}); if w.inside and w.surface and w.surface > h then h = w.surface end; return h end; local ph = gh($px,$pz); engine.set_pos(engine.player(), $px, ph + 1.1, $pz, 0); engine.set_vel(engine.player(), 0, 0, 0); local eh, th = gh($ex,$ez) + $eyo, gh($tx,$tz) + $tyo; return string.format('%.2f %.2f', eh, th)\"}" | jq -er '.result.values[0]')
	read -r ey ty <<<"$coords"
	ctl camera "{\"pos\":[$ex,$ey,$ez],\"target\":[$tx,$ty,$tz]}" >/dev/null
	fresh_capture "$shot_dir/.settle.png" '"max":64'
}

for slot in $slots; do
	h=${slot%%:*}
	w=${slot#*:}
	[ "$w" != "$slot" ] || w="clear"
	hour=$(awk -v hhmm="$h" 'BEGIN { printf "%.4f", int(hhmm/100) + (hhmm%100)/60 }')
	ctl time "{\"hour\":$hour,\"days\":0}" >/dev/null
	set_weather "$w"
	for v in $views; do
		# shellcheck disable=SC2046
		set -- $(pose_for "$v")
		stand_and_aim "$@"
		out_png="$shot_dir/${v}-${h}-${w}.png"
		fresh_capture "$out_png" '"max":1280,"clean":true'
		echo "$out_png"
	done
done
rm -f "$shot_dir/.settle.png"
