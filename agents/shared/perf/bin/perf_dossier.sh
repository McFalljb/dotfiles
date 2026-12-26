#!/usr/bin/env bash
# Baseline diagnostic dossier at r0: static Metal AIR IR + native binary sizes, optional uncapped upward resolution
# scaling probe (1.0x vs 1.4x, <= 8192) with a separate ~10s xctrace P-state spot-check, merged with r0/score.json
# (Metal vertex/fragment stages, Pass_Log counts, Mpx/ms, per-segment hitch causes) into dossier.json + DOSSIER.md.
#
#   perf_dossier.sh <target.json> <r0_run_dir> [--skip-probe] [--locked] [--synthesize-only]
#
# Acquires target.lock (unless --locked or --synthesize-only) matching perf_bench.sh. Never attaches xctrace to the
# timed bench run itself. Degrades gracefully when metal-stats.py, xctrace, or probe runs are unavailable.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
target=${1:?usage: perf_dossier.sh <target.json> <r0_run_dir> [--skip-probe] [--locked] [--synthesize-only]}
run=${2:?usage: perf_dossier.sh <target.json> <r0_run_dir> [--skip-probe] [--locked] [--synthesize-only]}
skip_probe=0 locked=0 synth_only=0
shift 2
for a in "$@"; do
	case $a in
	--skip-probe) skip_probe=1 ;;
	--locked) locked=1 ;;
	--synthesize-only) synth_only=1 ;;
	*) echo "perf_dossier: unknown argument $a" >&2; exit 2 ;;
	esac
done

mkdir -p "$run"
run=$(cd "$run" && pwd)

if [ $synth_only = 0 ] && [ $locked = 0 ]; then
	lock=$(jq -r .lock "$target")
	wait_s=$(jq -r '.quiet.wait_s // 900' "$target")
	again=("$0" "$target" "$run" --locked)
	[ $skip_probe = 0 ] || again+=(--skip-probe)
	code=0
	lockf -k -t "$wait_s" "$lock" "${again[@]}" || code=$?
	[ $code != 73 ] || code=75
	exit $code
fi

worktree=$(jq -r '.worktree // ""' "$target")
companion=$(jq -r '.companion // ""' "$target")
quality=$(jq -r '.quality // "Ultra"' "$target")
output=$(jq -r '.output // "2560x1440"' "$target")

run_metal_stats() {
	local out_json="$run/metal_stats.json"
	local script="$worktree/scripts/metal-stats.py"
	if [ ! -f "$script" ]; then
		jq -cn --arg e "metal-stats.py not found at $script" '{tool_version: 1, shaders: [], error: $e}' >"$out_json"
		echo "perf_dossier: skipping metal-stats ($script not found)"
		return 0
	fi
	local dirs=()
	for d in "$worktree/engine/gfx/shaders" "$companion/src/shaders" "$companion/assets/shaders" "$companion/shaders"; do
		if [ -n "$d" ] && [ -d "$d" ]; then
			if find "$d" -maxdepth 1 \( -name '*_source_metal_macos.bin' -o -name '*.metal' \) -print -quit 2>/dev/null | grep -q .; then
				dirs+=(--dir "$d")
			fi
		fi
	done
	if [ ${#dirs[@]} -eq 0 ]; then
		jq -cn '{tool_version: 1, shaders: [], error: "no compiled *_source_metal_macos.bin or *.metal shaders found"}' >"$out_json"
		echo "perf_dossier: skipping metal-stats (no shader blobs found)"
		return 0
	fi
	if python3 "$script" --native --json "${dirs[@]}" --out "$out_json" 2>"$run/metal_stats.err"; then
		rm -f "$run/metal_stats.err"
		echo "perf_dossier: wrote $out_json (native)"
	elif python3 "$script" --json "${dirs[@]}" --out "$out_json" 2>>"$run/metal_stats.err"; then
		echo "perf_dossier: wrote $out_json (AIR IR only; --native unavailable)"
	else
		local err
		err=$(tail -n 3 "$run/metal_stats.err" 2>/dev/null | tr '\n' ' ')
		jq -cn --arg e "${err:-metal-stats failed}" '{tool_version: 1, shaders: [], error: $e}' >"$out_json"
		echo "perf_dossier: metal-stats unavailable ($err); continuing"
	fi
}

# Separate short (~10s) xctrace P-state spot-check on an uncapped bench process (NEVER attached to the timed run).
pstate_spot_check() {
	local res=$1 cond=$2 out_json=$3
	if [ "$(uname -s)" != Darwin ]; then
		jq -cn '{available: false, always_max: null, reason: "non-Darwin host"}' >"$out_json"
		return 0
	fi
	local xct_py="$worktree/scripts/xctrace.py"
	local bin="$worktree/build/bench/release/creature_town"
	if ! env -u DEVELOPER_DIR -u SDKROOT "PATH=/usr/bin:$PATH" xcrun -f xctrace >/dev/null 2>&1; then
		jq -cn '{available: false, always_max: null, reason: "xcrun xctrace unavailable"}' >"$out_json"
		return 0
	fi
	if [ ! -f "$xct_py" ] || [ ! -x "$bin" ]; then
		jq -cn --arg r "missing xctrace.py or bench binary ($bin)" '{available: false, always_max: null, reason: $r}' >"$out_json"
		return 0
	fi

	(
		bpid=""
		tmpd=$(mktemp -d "${TMPDIR:-/tmp}/keel-dossier-pstate.XXXXXX")
		cleanup_pstate() {
			[ -n "$bpid" ] && kill "$bpid" 2>/dev/null || true
			rm -rf "$tmpd" 2>/dev/null || true
		}
		trap cleanup_pstate EXIT
		trap 'exit 130' INT
		trap 'exit 143' TERM
		trace="$tmpd/spot.trace"
		export_gpu="$tmpd/metal-gpu-intervals.xml"
		toc="$tmpd/toc.xml"
		pstate_xml="$tmpd/gpu-pstate.xml"

		kind="slice_tour:${quality}:${cond}:uncapped"
		(cd "$tmpd" && KEEL_BACKGROUND=1 exec "$bin" --scene slice --bench_kinds "$kind" --bench_output "$res") >"$tmpd/bench.log" 2>&1 &
		bpid=$!
		target_pid=$bpid
		# Warm up briefly so GPU enters steady load before 10s xctrace capture.
		sleep 2
		if ! kill -0 "$bpid" 2>/dev/null; then
			bpid=""
			jq -cn '{available: false, always_max: null, reason: "bench exited before P-state spot-check"}' >"$out_json"
			exit 0
		fi

		rec_ok=0
		if env -u DEVELOPER_DIR -u SDKROOT "PATH=/usr/bin:$PATH" xcrun xctrace record \
			--template "Metal System Trace" --attach "$target_pid" --time-limit 10s --output "$trace" --no-prompt \
			>"$tmpd/xctrace.log" 2>&1 && [ -d "$trace" ]; then
			rec_ok=1
		fi
		kill "$bpid" 2>/dev/null || true
		wait "$bpid" 2>/dev/null || true
		bpid=""

		if [ $rec_ok = 0 ]; then
			rerr=$(tail -n 3 "$tmpd/xctrace.log" 2>/dev/null | tr '\n' ' ')
			jq -cn --arg r "${rerr:-xctrace record failed}" '{available: false, always_max: null, reason: $r}' >"$out_json"
			exit 0
		fi

		py_args=()
		if env -u DEVELOPER_DIR -u SDKROOT "PATH=/usr/bin:$PATH" xcrun xctrace export \
			--input "$trace" --xpath '/trace-toc/run[@number="1"]/data/table[@schema="metal-gpu-intervals"]' \
			--output "$export_gpu" >"$tmpd/export.log" 2>&1 && [ -f "$export_gpu" ]; then
			if env -u DEVELOPER_DIR -u SDKROOT "PATH=/usr/bin:$PATH" xcrun xctrace export \
				--input "$trace" --toc --output "$toc" >"$tmpd/toc.log" 2>&1 && [ -f "$toc" ]; then
				schemas=$(python3 -I "$xct_py" toc "$toc" 2>/dev/null || true)
				if grep -Fxq "gpu-performance-state-intervals" <<<"$schemas"; then
					if env -u DEVELOPER_DIR -u SDKROOT "PATH=/usr/bin:$PATH" xcrun xctrace export \
						--input "$trace" --xpath '/trace-toc/run[@number="1"]/data/table[@schema="gpu-performance-state-intervals"]' \
						--output "$pstate_xml" >"$tmpd/pstate.log" 2>&1 && [ -f "$pstate_xml" ]; then
						py_args+=(--pstate "$pstate_xml")
					fi
				fi
			fi
			if parsed=$(python3 -I "$xct_py" gpu "$export_gpu" --pid "$target_pid" --top 5 ${py_args[@]+"${py_args[@]}"} 2>/dev/null); then
				jq -c '{available: true, always_max: (if ((.gpu_pstate.states // []) | length) > 0 then .gpu_pstate.always_max else null end), states: (.gpu_pstate.states // []), frames: (.frames // 0)}' <<<"$parsed" >"$out_json"
			else
				jq -cn '{available: false, always_max: null, reason: "xctrace.py parse failed"}' >"$out_json"
			fi
		else
			jq -cn '{available: false, always_max: null, reason: "xctrace export failed"}' >"$out_json"
		fi
	)
}

run_scale_probe() {
	local probe_root="$run/probe"
	local out_json="$run/scale_probe.json"
	mkdir -p "$probe_root"

	# Heaviest condition: day_rain if present in target.conditions, else first condition.
	local probe_cond
	probe_cond=$(jq -r 'if (.conditions | index("day_rain")) != null then "day_rain" else .conditions[0] end' "$target")

	# Compute 1.0x and 1.4x outputs strictly clamped <= 8192 (BENCH_OUTPUT_MAX) and even.
	local res_1x res_14x
	read -r res_1x res_14x < <(python3 - "$output" <<'PY'
import sys
w, h = map(int, sys.argv[1].split("x"))
def clamp_even(v):
    v = min(8192, max(64, int(round(v))))
    return v - (v % 2)
w14, h14 = clamp_even(w * 1.4), clamp_even(h * 1.4)
print(f"{w}x{h} {w14}x{h14}")
PY
)

	run_one_res() {
		local label=$1 res=$2
		local pdir="$probe_root/scale_${label}"
		mkdir -p "$pdir/bench"
		# Reuse r0's built.json if present so --skip-build succeeds without rebuilding.
		if [ -f "$run/bench/built.json" ]; then
			cp "$run/bench/built.json" "$pdir/bench/built.json"
		fi
		local key=bench.rerun_cmd
		if [ ! -f "$pdir/bench/built.json" ]; then
			key=bench.cmd
		fi
		local cmd out_dir
		cmd=$(python3 "$here/perf_target.py" expand "$target" "$key" "run_dir=$pdir" "conditions=$probe_cond" "output=$res")
		# Ensure --uncapped is present so GPU stays saturated during upward scaling probe.
		if [[ $cmd != *"--uncapped"* ]]; then
			cmd="$cmd --uncapped"
		fi
		out_dir=$(python3 "$here/perf_target.py" expand "$target" bench.out "run_dir=$pdir")
		echo "perf_dossier: scale probe $label ($res, $probe_cond, uncapped)"
		local code=0
		if command -v caffeinate >/dev/null 2>&1; then
			caffeinate -di bash -c "$cmd" >"$pdir/probe.log" 2>&1 || code=$?
		else
			bash -c "$cmd" >"$pdir/probe.log" 2>&1 || code=$?
		fi
		# If --skip-build was refused due to a stale built.json, retry once with a fresh build (bench.cmd).
		if [ "$code" != 0 ] && [ "$key" = bench.rerun_cmd ] && grep -q -- '--skip-build refused' "$pdir/probe.log" 2>/dev/null; then
			echo "perf_dossier: --skip-build refused for $label; retrying once with bench.cmd"
			cmd=$(python3 "$here/perf_target.py" expand "$target" bench.cmd "run_dir=$pdir" "conditions=$probe_cond" "output=$res")
			if [[ $cmd != *"--uncapped"* ]]; then
				cmd="$cmd --uncapped"
			fi
			code=0
			if command -v caffeinate >/dev/null 2>&1; then
				caffeinate -di bash -c "$cmd" >>"$pdir/probe.log" 2>&1 || code=$?
			else
				bash -c "$cmd" >>"$pdir/probe.log" 2>&1 || code=$?
			fi
		fi
		if [ "$code" != 0 ] || [ ! -f "$out_dir/summary.json" ]; then
			echo "perf_dossier: scale probe $label failed (exit $code); see $pdir/probe.log" >&2
			return 1
		fi
		cp "$out_dir/summary.json" "$pdir/summary.json"
		pstate_spot_check "$res" "$probe_cond" "$pdir/pstate.json"
		return 0
	}

	local ok1=0 ok14=0
	run_one_res "1.0x" "$res_1x" && ok1=1 || true
	if [ $ok1 = 1 ]; then
		run_one_res "1.4x" "$res_14x" && ok14=1 || true
	fi

	python3 - "$out_json" "$probe_cond" "$res_1x" "$res_14x" \
		"$probe_root/scale_1.0x/summary.json" "$probe_root/scale_1.4x/summary.json" \
		"$probe_root/scale_1.0x/pstate.json" "$probe_root/scale_1.4x/pstate.json" \
		"$ok1" "$ok14" <<'PY'
import json, os, sys

out_path, cond, res1, res14, s1_p, s14_p, ps1_p, ps14_p, ok1, ok14 = sys.argv[1:11]
w1, h1 = map(int, res1.split("x"))
w14, h14 = map(int, res14.split("x"))
pixel_ratio = round((w14 * h14) / (w1 * h1), 3) if (w1 * h1) else None

def load_opt(p):
    if os.path.exists(p):
        with open(p) as f:
            return json.load(f)
    return None

doc = {
    "advisory": True,
    "advisory_note": (
        "scale_ratio is advisory on Apple Silicon TBDR GPUs due to inter-pass vertex/fragment overlap; "
        "always cross-check with Metal vertex_ms/fragment_ms stages and Pass_Log counts."
    ),
    "condition": cond,
    "res_1x": res1,
    "res_14x": res14,
    "pixel_ratio": pixel_ratio,
    "pstate_1x": load_opt(ps1_p) or {"available": False, "always_max": None},
    "pstate_14x": load_opt(ps14_p) or {"available": False, "always_max": None},
    "passes": {},
}

if ok1 == "1" and ok14 == "1":
    s1, s14 = load_opt(s1_p), load_opt(s14_p)
    c1 = (s1 or {}).get("conditions", {}).get(cond, {})
    c14 = (s14 or {}).get("conditions", {}).get(cond, {})
    g1, g14 = c1.get("gpu_busy_ms"), c14.get("gpu_busy_ms")
    doc["gpu_busy_1x_ms"] = g1
    doc["gpu_busy_14x_ms"] = g14
    doc["gpu_scale_ratio"] = round(g14 / g1, 3) if (g1 and g14 and g1 > 0) else None
    p1 = c1.get("passes") or {}
    p14 = c14.get("passes") or {}
    for name in sorted(set(p1) | set(p14)):
        v1, v14 = p1.get(name), p14.get(name)
        ratio = round(v14 / v1, 3) if (v1 and v14 and v1 > 0) else None
        doc["passes"][name] = {"ms_1x": v1, "ms_14x": v14, "scale_ratio": ratio}
    doc["ok"] = True
else:
    doc["ok"] = False
    doc["error"] = "one or both scale probe runs did not complete"

with open(out_path, "w") as f:
    json.dump(doc, f, indent=2)
    f.write("\n")
PY
	echo "perf_dossier: wrote $out_json"
}

synthesize_dossier() {
	python3 - "$target" "$run" <<'PY'
import json
import os
import sys

target_path, run_dir = sys.argv[1], sys.argv[2]

def load_opt(path):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return None

target = load_opt(target_path) or {}
score = load_opt(os.path.join(run_dir, "score.json"))
if not score:
    sys.stderr.write(f"perf_dossier: missing {os.path.join(run_dir, 'score.json')}\n")
    sys.exit(1)

metal_stats = load_opt(os.path.join(run_dir, "metal_stats.json"))
scale_probe = load_opt(os.path.join(run_dir, "scale_probe.json"))

rec = score.get("record") or {}
conds = rec.get("conditions") or {}
segs = rec.get("segments") or {}
parts = score.get("parts") or {}

# Aggregate per-pass GPU breakdown across conditions from record + scale_probe.
pass_names = sorted({k.split("/", 1)[1] for k in (rec.get("passes") or {})})
n_conds = max(1, len(conds))
steady = parts.get("steady") or rec.get("steady") or 0.0
probe_passes = (scale_probe or {}).get("passes") or {}

def avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None

pass_rows = []
for name in pass_names:
    ms_vals = [rec["passes"].get(f"{c}/{name}") for c in conds if rec["passes"].get(f"{c}/{name}") is not None]
    ms = round(sum(ms_vals) / n_conds, 3) if ms_vals else 0.0
    share_pct = round(100.0 * ms / steady, 1) if steady > 0 else 0.0

    v_vals = [c["pass_stages"][name].get("vertex") for c in conds.values()
              if isinstance(c.get("pass_stages"), dict) and isinstance(c["pass_stages"].get(name), dict)]
    f_vals = [c["pass_stages"][name].get("fragment") for c in conds.values()
              if isinstance(c.get("pass_stages"), dict) and isinstance(c["pass_stages"].get(name), dict)]
    vertex_ms = round(avg(v_vals), 3) if avg(v_vals) is not None else None
    fragment_ms = round(avg(f_vals), 3) if avg(f_vals) is not None else None

    st_list = [c["pass_stats"][name] for c in conds.values()
               if isinstance(c.get("pass_stats"), dict) and isinstance(c["pass_stats"].get(name), dict)]
    draws = round(avg([e.get("draws") for e in st_list]), 1) if st_list and avg([e.get("draws") for e in st_list]) is not None else None
    tris = round(avg([e.get("tris") for e in st_list]), 1) if st_list and avg([e.get("tris") for e in st_list]) is not None else None
    dispatches = round(avg([e.get("dispatches") for e in st_list]), 1) if st_list and avg([e.get("dispatches") for e in st_list]) is not None else None
    pixels = round(avg([e.get("pixels") for e in st_list])) if st_list and avg([e.get("pixels") for e in st_list]) is not None else None
    mpx_per_ms = round((pixels / 1e6) / ms, 2) if (pixels and pixels > 0 and ms > 0) else None

    pr = probe_passes.get(name) or {}
    scale_ratio = pr.get("scale_ratio")

    pass_rows.append({
        "name": name,
        "ms": ms,
        "share_pct": share_pct,
        "vertex_ms": vertex_ms,
        "fragment_ms": fragment_ms,
        "draws": draws,
        "tris": tris,
        "dispatches": dispatches,
        "pixels": pixels,
        "mpx_per_ms": mpx_per_ms,
        "advisory_scale_ratio": scale_ratio,
    })

pass_rows.sort(key=lambda r: (-r["ms"], r["name"]))

# Hitch sites sorted by spike over p50.
hitch_rows = []
for k, v in segs.items():
    pmax = v.get("pmax") or 0.0
    p50 = v.get("p50") or 0.0
    hitch_rows.append({
        "segment": k,
        "pmax_ms": round(pmax, 2),
        "p50_ms": round(p50, 2),
        "over_p50_ms": round(pmax - p50, 2),
        "cause": v.get("hitch_cause"),
        "primary": v.get("hitch_primary"),
        "causes_by_rep": v.get("hitch_causes_by_rep"),
        "causes": v.get("hitch_causes"),
    })
hitch_rows.sort(key=lambda r: (-r["over_p50_ms"], -r["pmax_ms"], r["segment"]))

# Top shaders from metal_stats.json by static cost (tex_sample + alu_f32).
shaders = list((metal_stats or {}).get("shaders") or [])
shaders.sort(key=lambda s: (-(s.get("tex_sample", 0) + s.get("alu_f32", 0)), s.get("file", ""), s.get("entry", "")))

def pstate_badge(ps):
    if not isinstance(ps, dict) or not ps.get("available"):
        return "N/A"
    if not (ps.get("states") or []):
        return "UNKNOWN"
    if ps.get("always_max") is True:
        return "PASS (always_max)"
    if ps.get("always_max") is False:
        return "WARN (throttled/downclocked)"
    return "UNKNOWN"

pstate_1x_badge = pstate_badge((scale_probe or {}).get("pstate_1x"))
pstate_14x_badge = pstate_badge((scale_probe or {}).get("pstate_14x"))

dossier = {
    "session": score.get("session") or target.get("session"),
    "quality": target.get("quality") or rec.get("quality"),
    "output": target.get("output") or (rec.get("meta") or {}).get("output"),
    "uncapped": bool(score.get("uncapped")),
    "steady_mode": score.get("steady_mode"),
    "valid": score.get("valid"),
    "parts": parts,
    "thermal_per_repeat": score.get("thermal_per_repeat") or rec.get("thermal_per_repeat") or [],
    "passes": pass_rows,
    "hitch_sites": hitch_rows,
    "metal_stats": {
        "available": bool(shaders),
        "arch": (metal_stats or {}).get("arch"),
        "shader_count": len(shaders),
        "top_shaders": shaders[:20],
        "error": (metal_stats or {}).get("error"),
    },
    "scale_probe": {
        "available": bool(scale_probe and scale_probe.get("ok")),
        "advisory": True,
        "advisory_note": (scale_probe or {}).get(
            "advisory_note",
            "scale_ratio is advisory on Apple Silicon TBDR GPUs due to inter-pass overlap; "
            "cross-check with Metal vertex_ms/fragment_ms stages and Pass_Log counts.",
        ),
        "condition": (scale_probe or {}).get("condition"),
        "res_1x": (scale_probe or {}).get("res_1x"),
        "res_14x": (scale_probe or {}).get("res_14x"),
        "pixel_ratio": (scale_probe or {}).get("pixel_ratio"),
        "gpu_busy_1x_ms": (scale_probe or {}).get("gpu_busy_1x_ms"),
        "gpu_busy_14x_ms": (scale_probe or {}).get("gpu_busy_14x_ms"),
        "gpu_scale_ratio": (scale_probe or {}).get("gpu_scale_ratio"),
        "pstate_1x": (scale_probe or {}).get("pstate_1x"),
        "pstate_14x": (scale_probe or {}).get("pstate_14x"),
        "pstate_1x_badge": pstate_1x_badge,
        "pstate_14x_badge": pstate_14x_badge,
    },
}

dossier_json = os.path.join(run_dir, "dossier.json")
with open(dossier_json, "w") as f:
    json.dump(dossier, f, indent=2)
    f.write("\n")

def fmt(v, nd=2):
    if v is None:
        return "-"
    if isinstance(v, int):
        return str(v)
    return f"{v:.{nd}f}"

lines = [
    f"# Baseline Diagnostic Dossier (`r0`): {dossier['session']}",
    "",
    f"- **Target:** `{dossier['quality']}` at `{dossier['output']}` | **Pacing:** `{'uncapped' if dossier['uncapped'] else 'display'}` | **Steady mode:** `{dossier['steady_mode']}`",
    f"- **Parts:** steady `{fmt(parts.get('steady'))}` ms (gpu `{fmt(parts.get('gpu'))}`, cpu `{fmt(parts.get('cpu'))}`), p50 `{fmt(parts.get('p50'))}`, p99 `{fmt(parts.get('p99'))}`, pmax `{fmt(parts.get('pmax'))}`, hitches/10k `{fmt(parts.get('hitches'), 1)}`",
]
if dossier["thermal_per_repeat"]:
    th_str = ", ".join(f"rep-{t['rep']}: {t.get('start') or '?'}->{t.get('end') or '?'}" for t in dossier["thermal_per_repeat"])
    lines.append(f"- **Thermal:** {th_str}")
lines.append("")

lines.append("## GPU Pass Breakdown (Primary Evidence)")
lines.append("")
lines.append("| Pass | ms | Share % | Vertex ms | Fragment ms | Draws | Tris | Dispatches | Pixels | Mpx/ms | Scale 1.4x (Advisory) |")
lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
for r in pass_rows[:16]:
    sr = f"{r['advisory_scale_ratio']:.2f}x" if r["advisory_scale_ratio"] is not None else "-"
    lines.append(
        f"| `{r['name']}` | {fmt(r['ms'], 3)} | {fmt(r['share_pct'], 1)}% | "
        f"{fmt(r['vertex_ms'], 3)} | {fmt(r['fragment_ms'], 3)} | "
        f"{fmt(r['draws'], 1)} | {fmt(r['tris'], 0)} | {fmt(r['dispatches'], 1)} | "
        f"{fmt(r['pixels'])} | {fmt(r['mpx_per_ms'], 2)} | {sr} |"
    )
lines.append("")

lines.append("## Hitch Sites & Attribution")
lines.append("")
lines.append("| Segment | pmax ms | Over p50 ms | Cause | Primary | Per-Repeat Causes |")
lines.append("| --- | ---: | ---: | --- | --- | --- |")
for h in hitch_rows[:8]:
    reps_s = ", ".join(str(c) for c in h["causes_by_rep"]) if h.get("causes_by_rep") else "-"
    lines.append(
        f"| `{h['segment']}` | {fmt(h['pmax_ms'], 2)} | +{fmt(h['over_p50_ms'], 2)} | "
        f"`{h['cause'] or '-'}` | {h['primary'] or '-'} | {reps_s} |"
    )
lines.append("")

lines.append("## Upward Resolution Scaling Probe (Advisory — Apple TBDR Overlap)")
lines.append("")
sp = dossier["scale_probe"]
if sp["available"]:
    lines.append(
        f"- **Condition:** `{sp['condition']}` | **1.0x:** `{sp['res_1x']}` (`{fmt(sp['gpu_busy_1x_ms'], 3)}` ms, P-state: **{sp['pstate_1x_badge']}**) "
        f"-> **1.4x:** `{sp['res_14x']}` (`{fmt(sp['gpu_busy_14x_ms'], 3)}` ms, P-state: **{sp['pstate_14x_badge']}**)"
    )
    lines.append(f"- **GPU Busy Scale Ratio (Advisory):** `{fmt(sp['gpu_scale_ratio'], 3)}x` (pixel ratio `{fmt(sp['pixel_ratio'], 3)}x`)")
    lines.append(f"- **Caveat:** {sp['advisory_note']}")
else:
    lines.append(f"- Resolution scaling probe skipped or unavailable (P-state 1.0x: {sp['pstate_1x_badge']}, 1.4x: {sp['pstate_14x_badge']}).")
lines.append("")

lines.append("## Static Metal AIR IR & Native Binary Sizes (Top Shaders)")
lines.append("")
if shaders:
    lines.append("| Shader | Entry | Stage | TexS | ALU F32 | ALU F16 | SFU | Br | LocalB | NativeB |")
    lines.append("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for s in shaders[:15]:
        lines.append(
            f"| `{s.get('file')}` | `{s.get('entry')}` | {s.get('stage')} | "
            f"{s.get('tex_sample', 0)} | {s.get('alu_f32', 0)} | {s.get('alu_f16', 0)} | "
            f"{s.get('sfu', 0)} | {s.get('branches', 0)} | {s.get('non_promoted_local_bytes', 0)} | "
            f"{s.get('native_bytes') if s.get('native_bytes') is not None else '-'} |"
        )
    lines.append("")
    lines.append("_Static `-O2` AIR LLVM IR counts (not dynamic loop trips); `LocalB` is post-SROA `alloca` bytes, not general AGX register spill._")
else:
    err = (metal_stats or {}).get("error") or "no metal_stats.json"
    lines.append(f"- Static Metal AIR IR unavailable: {err}")
lines.append("")

dossier_md = os.path.join(run_dir, "DOSSIER.md")
with open(dossier_md, "w") as f:
    f.write("\n".join(lines))

print(f"perf_dossier: wrote {dossier_json} and {dossier_md}")
PY
}

if [ $synth_only = 0 ]; then
	run_metal_stats
	if [ $skip_probe = 0 ]; then
		run_scale_probe
	fi
fi
synthesize_dossier
