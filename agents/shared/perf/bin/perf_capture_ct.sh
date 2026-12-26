#!/usr/bin/env bash
# Isolated Creature Town look-capture adapter for the perf visual gate.
# Never writes into the user's live Creature Town checkout (so tab 984 / active hosts never hot-reload).
#
#   perf_capture_ct.sh --keel <keel worktree> --companion <creature-town checkout>
#                      --quality <Low|Medium|High|Ultra> --shot-dir <dir>
#                      [--views "village river_foam tarn_fog cove north_ridge"]
#                      [--hours "1300 2300"]
#
# Writes <shot-dir>/<view>-<hhmm>.png and <shot-dir>/settings.json. Always stops the host it starts.
set -euo pipefail

keel='' companion='' quality='' shot_dir=''
views="village river_foam tarn_fog cove north_ridge"
hours="1300 2300"

while [ $# -gt 0 ]; do
	case $1 in
	--keel) keel=${2:?}; shift 2 ;;
	--companion) companion=${2:?}; shift 2 ;;
	--quality) quality=${2:?}; shift 2 ;;
	--shot-dir) shot_dir=${2:?}; shift 2 ;;
	--views) views=${2:?}; shift 2 ;;
	--hours) hours=${2:?}; shift 2 ;;
	*) echo "perf_capture_ct: unknown argument $1" >&2; exit 2 ;;
	esac
done

[ -d "$keel" ] && [ -d "$companion" ] && [ -n "$quality" ] && [ -n "$shot_dir" ] || {
	echo "usage: perf_capture_ct.sh --keel <dir> --companion <dir> --quality <Q> --shot-dir <dir>" >&2
	exit 2
}

keel=$(cd "$keel" && pwd)
companion=$(cd "$companion" && pwd)
mkdir -p "$shot_dir"
shot_dir=$(cd "$shot_dir" && pwd)

# Dedicated isolated worktree for Creature Town so quick --fast never writes into the user's live checkout.
ct_parent=$(dirname "$companion")
ct_name=$(basename "$companion")
ct_wt="$ct_parent/${ct_name}-worktrees/perf-capture"
head_sha=$(git -C "$companion" rev-parse HEAD)

mkdir -p "$(dirname "$ct_wt")"
if [ ! -d "$ct_wt/.git" ] && [ ! -f "$ct_wt/.git" ]; then
	git -C "$companion" worktree add --detach "$ct_wt" "$head_sha" >/dev/null
else
	git -C "$ct_wt" checkout --detach --force "$head_sha" >/dev/null 2>&1 || true
fi
# Share cooked assets read-only if absent so we don't re-cook all textures/models.
if [ -d "$companion/cooked" ] && [ ! -e "$ct_wt/cooked" ]; then
	ln -s "$companion/cooked" "$ct_wt/cooked"
fi
# Ensure scripts/systems submodule is populated (fresh git worktree leaves it empty).
if [ -f "$ct_wt/.gitmodules" ] && [ -d "$ct_wt/scripts/systems" ] && [ -z "$(ls -A "$ct_wt/scripts/systems" 2>/dev/null)" ]; then
	if [ -d "$companion/scripts/systems/.git" ] || [ -f "$companion/scripts/systems/.git" ]; then
		git -C "$ct_wt" submodule update --init --reference "$companion/scripts/systems" scripts/systems >/dev/null
	else
		git -C "$ct_wt" submodule update --init --recursive scripts/systems >/dev/null
	fi
fi
# Populate missing gitignored runtime assets (fonts, audio, impostors, textures, models) via APFS CoW clone.
python3 - "$companion/assets" "$ct_wt/assets" <<'PY'
import os, shutil, subprocess, sys
src_root, dst_root = sys.argv[1], sys.argv[2]
for dirpath, _, filenames in os.walk(src_root):
    rel = os.path.relpath(dirpath, src_root)
    out_dir = dst_root if rel == "." else os.path.join(dst_root, rel)
    for fn in filenames:
        dst = os.path.join(out_dir, fn)
        if os.path.exists(dst):
            continue
        os.makedirs(out_dir, exist_ok=True)
        src = os.path.join(dirpath, fn)
        if subprocess.run(["cp", "-c", src, dst], stderr=subprocess.DEVNULL).returncode != 0:
            shutil.copy2(src, dst)
PY

# Build fast DEV dylib + host from the session's keel worktree into the isolated CT worktree.
buildslot=${BUILDSLOT:-/tmp/grid-scripts/buildslot.sh}
cmd=(env TMPDIR=/tmp devbox run -c "$keel" -- ./build.sh quick --fast "$ct_wt")
[ -x "$buildslot" ] && cmd=("$buildslot" "${cmd[@]}")
(cd "$keel" && "${cmd[@]}")

inst="perfcap-$$"
# Use a relative socket path inside $ct_wt to stay well under macOS's 104-byte AF_UNIX sun_path limit.
rel_sock="build/creature_town-$inst.sock"
sock="$ct_wt/$rel_sock"
rm -f "$sock"
host_pid=''
cleanup() {
	if [ -n "$host_pid" ] && kill -0 "$host_pid" 2>/dev/null; then
		kill "$host_pid" 2>/dev/null || true
		wait "$host_pid" 2>/dev/null || true
	fi
	rm -f "$sock"
}
trap cleanup EXIT INT TERM

(cd "$ct_wt" && KEEL_BACKGROUND=1 KEEL_AGENT=perfcap KEEL_INSTANCE="$inst" \
	exec "$keel/build/keel" --scene slice build/creature_town.dylib) >"$shot_dir/host.log" 2>&1 &
host_pid=$!

ctl() {
	(cd "$ct_wt" && KEEL_CTL="$rel_sock" KEEL_AGENT=perfcap KEEL_INSTANCE="$inst" "$keel/ctl.sh" "$@")
}

ready=0
for _ in $(seq 1 90); do
	if [ -S "$sock" ] && ctl status >/dev/null 2>&1; then
		ready=1
		break
	fi
	kill -0 "$host_pid" 2>/dev/null || { tail -n 30 "$shot_dir/host.log" >&2; echo "perf_capture_ct: host exited early" >&2; exit 1; }
	sleep 0.5
done
[ "$ready" = 1 ] || { tail -n 30 "$shot_dir/host.log" >&2; echo "perf_capture_ct: timed out waiting for $sock" >&2; exit 1; }

ctl status | grep -q '"playing":true' || ctl play >/dev/null
ctl time '{"minutes":0}' >/dev/null
ctl lua "{\"code\":\"require('world.weather').DAYS = {}; local ok, err = engine.set_setting('quality', '$quality'); if not ok then error(err) end; pcall(engine.set_setting, 'fps_cap', 'Display'); camera_tick = function() end; ui = function() end; ui_player = function() end; engine.camera_control(1, false); local p = engine.player(); if p then engine.player_control(p, false); if engine.behaviour_state(p) then engine.behaviour_detach(p) end end\"}" >/dev/null
ctl set '{"path":"lighting.adapt","value":false}' >/dev/null 2>&1 || true

# Record effective quality/settings so perf_visual.sh verifies settings didn't drift.
ctl lua '{"code":"local out = {}; for _, r in ipairs(engine.settings()) do out[r.name] = r.value end; local ks = {}; for k in pairs(out) do ks[#ks+1] = k end; table.sort(ks); local parts = {}; for _, k in ipairs(ks) do parts[#parts+1] = string.format(\"%q:%q\", k, tostring(out[k])) end; return \"{\" .. table.concat(parts, \",\") .. \"}\" "}' \
	| jq -er '.result.values[0]' >"$shot_dir/settings.json"
[ -s "$shot_dir/settings.json" ] || { echo "perf_capture_ct: failed to read settings.json" >&2; exit 1; }

# Landmark poses on the slice island (player_x player_z  eye_x eye_y_off eye_z  tgt_x tgt_y_off tgt_z).
# Heights are computed relative to terrain/water at runtime so views never clip ground.
pose() {
	case $1 in
	village)     echo "0 22    0 4.5 22     0 2.0 -4" ;;
	river_foam)  echo "-44 -34 -44 3.0 -34  -42 0.5 -12" ;;
	tarn_fog)    echo "-37 -56 -37 2.5 -56  -44 1.0 -64" ;;
	cove)        echo "-30 44  -30 5.5 44   -11 1.0 62" ;;
	north_ridge) echo "6 -106  6 7.0 -106   0 2.0 -10" ;;
	*) echo "perf_capture_ct: unknown view $1" >&2; exit 2 ;;
	esac
}

stand_and_aim() {
	local px=$1 pz=$2 ex=$3 eyo=$4 ez=$5 tx=$6 tyo=$7 tz=$8
	ctl lua "{\"code\":\"local h = engine.terrain_height($px,$pz) or 5; engine.set_pos(engine.player(), $px, h + 1.1, $pz, 0); engine.set_vel(engine.player(), 0, 0, 0)\"}" >/dev/null
	ctl capture "{\"path\":\"$shot_dir/.settle.png\",\"max\":64}" >/dev/null
	local coords
	coords=$(ctl lua "{\"code\":\"local function gh(x,z) local h = engine.terrain_height(x,z) or 0; local w = engine.water_at(x,z,{}); if w.inside and w.surface and w.surface > h then h = w.surface end; return h end; local ph = gh($px,$pz); engine.set_pos(engine.player(), $px, ph + 1.1, $pz, 0); engine.set_vel(engine.player(), 0, 0, 0); local eh, th = gh($ex,$ez) + $eyo, gh($tx,$tz) + $tyo; return string.format('%.2f %.2f', eh, th)\"}" | jq -er '.result.values[0]')
	local ey ty
	read -r ey ty <<<"$coords"
	ctl camera "{\"pos\":[$ex,$ey,$ez],\"target\":[$tx,$ty,$tz]}" >/dev/null
	# One throwaway frame after camera jump so TAA history & exposure settle on the new view.
	ctl capture "{\"path\":\"$shot_dir/.settle.png\",\"max\":64}" >/dev/null
}

for h in $hours; do
	hour=$(awk -v hhmm="$h" 'BEGIN { printf "%.4f", int(hhmm/100) + (hhmm%100)/60 }')
	ctl time "{\"hour\":$hour,\"days\":0}" >/dev/null
	ctl lua '{"code":"engine.weather(engine.scene(), {weather=\"\", amount=0, wind={dir={0.6,-0.8}, strength=0.25, gust_size=12, gust_speed=2}})"}' >/dev/null
	for v in $views; do
		# shellcheck disable=SC2046
		set -- $(pose "$v")
		stand_and_aim "$@"
		out_png="$shot_dir/${v}-${h}.png"
		ctl capture "{\"path\":\"$out_png\",\"max\":1280,\"clean\":true}" >/dev/null
		[ -s "$out_png" ] || { echo "perf_capture_ct: missing $out_png" >&2; exit 1; }
		echo "$out_png"
	done
done
rm -f "$shot_dir/.settle.png"
