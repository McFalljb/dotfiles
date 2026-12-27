# Research Sources & Lane Research Brief

Before editing code on a hotspot, check local knowledge first (2–5 keywords, max 2 searches per source):
1. **Current dossier & score:** `<session_dir>/runs/r<prev>/DOSSIER.md` and `score.json` (pass timings, stage splits, draw/tri/pixel counts, hitch stretch bounds & triggers).
2. **Repo prior art:** paths listed in `target.prior_art` (`docs/research`, `docs/systems/perf.md`, `docs/systems/rendering.md`) so we never repeat an already-failed idea.
3. **Local engineering library (`libsearch`):** `libsearch search "<keywords>"` (covers Metal/Vulkan/GPU specs, rendering, engines, systems optimization) before searching the web.
4. **Session memory (`memory_search`):** what was already tried or decided on this subsystem.
5. **External primary sources** only when local sources don't cover a specific API/driver/algorithm nuance.

## Lane Researcher Brief Template
```markdown
# Hotspot Research: <slug>

- **Target:** `<target_kind>: <target_name>` — baseline `<baseline_ms>` ms (`<share_pct>%` of steady, or hitch `<pmax>` ms, cause `<cause>`).
- **Repo:** `<integration_wt>` (read-only; do NOT edit files or run GPU benches).
- **Dossier & score:** `<session_dir>/runs/r<prev>/DOSSIER.md`, `<session_dir>/runs/r<prev>/score.json`.
- **Prior art:** `<target.prior_art>`.

## Deliver (saved to `<session_dir>/research/<slug>.md`)
1. **Root cause with exact `file:line` evidence:** why this pass/zone/hitch costs what it does (counts, allocations, shader cost, sync/wait, or algorithmic complexity).
2. **Up to 3 concrete designs** ranked by impact-to-complexity ratio (architectural > structural; skip micro):
   - exact files touched (so coordinator can assign disjoint ownership),
   - predicted ms / hitch reduction and memory/VRAM delta,
   - visual impact (`none`, `improves quality`, or `minor shift — why quality bar holds`),
   - main risk & `kill-if` condition.
3. **Recommendation:** which design to pick first and why.
```
