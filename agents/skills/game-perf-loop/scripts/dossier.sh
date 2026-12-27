#!/usr/bin/env bash
# Build a compact, backend-agnostic diagnostic DOSSIER.md from a scored run.
#
#   dossier.sh <target.json> <run_dir>
#
# Reads <run_dir>/score.json (plus optional rep-*/report.json) and writes <run_dir>/DOSSIER.md.
set -euo pipefail

target=${1:?usage: dossier.sh <target.json> <run_dir>}
run=${2:?run_dir}
score=$run/score.json
[ -f "$score" ] || { echo "dossier: missing $score" >&2; exit 1; }

python3 - "$target" "$score" "$run/DOSSIER.md" <<'PY'
import json, os, sys

target_path, score_path, out_path = sys.argv[1:4]
t = json.load(open(target_path))
s = json.load(open(score_path))
p = s.get("parts") or {}
res = s.get("resources") or {}
rec = s.get("record") or {}

lines = [
    f"# Performance Dossier — {t.get('session', '?')} ({os.path.basename(os.path.dirname(score_path))})",
    "",
    f"- **Profile:** `{t.get('profile', '?')}` ({t.get('mode', 'game')}) | **Quality:** `{t.get('quality', '?')}` | **Output:** `{t.get('output', '?')}`",
    f"- **Conditions:** `{', '.join(t.get('conditions') or [])}` | **Repeats:** `{s.get('repeats')}` | **Steady mode:** `{s.get('steady_mode')}`",
    f"- **Steady:** `{p.get('steady')} ms` (GPU `{p.get('gpu')} ms`, CPU `{p.get('cpu')} ms`) | **p50:** `{p.get('p50')} ms` | **p99:** `{p.get('p99')} ms` | **pmax:** `{p.get('pmax')} ms` | **Hitches/10k:** `{p.get('hitches')}`",
]
mem_bits = [f"{k}: `{v}`" for k, v in res.items() if v is not None]
if mem_bits:
    lines.append("- **Resources:** " + " | ".join(mem_bits))

lines += ["", "## Top Bottlenecks (Candidate Lanes)", "", "| # | Kind | Target | Cost (ms) | Share / Detail |", "|---:|---|---|---:|---|"]
for i, h in enumerate(s.get("hotspots") or [], 1):
    detail = f"{h['share_pct']}% of steady" if "share_pct" in h else (
        f"bound={h.get('bound', '?')}, cause={h.get('cause', '?')}, triggers={','.join(h.get('triggers') or []) or '-'}"
        if h.get("kind") == "hitch stretch"
        else f"+{h.get('over_p50_ms', '?')} ms over p50" + (f", cause={h['cause']}" if h.get("cause") else "")
    )
    lines.append(f"| {i} | {h['kind']} | `{h['name']}` | {h['ms']:.2f} | {detail} |")

conds = rec.get("conditions") or {}
if conds:
    lines += ["", "## Condition Breakdown", "", "| Condition | Steady | GPU | CPU | p50 | p99 | pmax | Hitches/10k |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for c, v in conds.items():
        def f(x): return "-" if x is None else f"{x:.2f}"
        lines.append(f"| `{c}` | {f(v.get('steady'))} | {f(v.get('gpu'))} | {f(v.get('cpu'))} | {f(v.get('p50'))} | {f(v.get('p99'))} | {f(v.get('pmax'))} | {f(v.get('hitches'))} |")

stretches = s.get("hitch_stretches") or []
if stretches:
    lines += ["", "## Hitch Stretches (bench_report.py, non-snap)", "", "| Place | Reproducible | Bound | Cause | Peak (ms) | Excess (ms) | Triggers |", "|---|---|---|---|---:|---:|---|"]
    for st in stretches:
        lines.append(
            f"| `{st['place']}` | {'yes' if st['reproducible'] else 'no'} | {st['bound']} | `{st['cause']}` | "
            f"{st.get('peak_ms') or '-'} | {st.get('excess_ms') or '-'} | {', '.join(st.get('triggers') or []) or '-'} |"
        )

with open(out_path, "w") as out:
    out.write("\n".join(lines) + "\n")
print(f"dossier: wrote {out_path}")
PY
