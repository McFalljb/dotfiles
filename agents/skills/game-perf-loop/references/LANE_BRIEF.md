# Lane Worker Brief Template

Fill every `<...>` before dispatching `deckhand.worker`.

```markdown
# Perf Lane: <slug> (Round <r>)

## Goal & Target Bottleneck
- **Target:** `<target_kind>: <target_name>` — baseline `<baseline_ms>` ms (`<share_pct>%` of steady, or hitch `<pmax>` ms / cause `<cause>`).
- **Chosen design (from research):** <summary of design + class (arch/struct) + predicted delta>.
- **Dossier & research:** read `<session_dir>/runs/r<prev>/DOSSIER.md` and `<session_dir>/research/<slug>.md`.

## Worktree & Disjoint Ownership
- **Worktree:** `<lane_worktree>` (branch `perf/<session>-r<r>-<slug>`, forked from `<base_sha>`).
- **Owned paths (edit ONLY these):**
  <list of disjoint owned paths>
- **Protected paths (NEVER edit):** `<target.protected>`.

## Guardrails (non-negotiable)
1. **Zero GPU in worker:** do NOT run the island benchmark, GPU benches, or visual captures. The coordinator benchmarks all lanes together under the machine lock.
2. **Quality bar:** preserve or raise visual quality. Do not lower `render_scale`, `lod_bias`, `cull_dist`, draw distance, particle/foliage quality, or add bench-only branches.
3. **Memory & cache gate:** if adding/widening any cache or buffer, state all 4 lines (why work wasn't cut directly, key/invalidation, hard byte/entry cap, miss cost) and estimate net RSS/VRAM impact.
4. **Fast tests only:** run targeted CPU/unit checks covering what you changed (must finish in <1 min; no raw sleeps).

## Required Verification Before Returning
1. Commit your clean change on `perf/<session>-r<r>-<slug>`.
2. Run worker scorecard (pure CPU):
   `python3 <scripts>/scorecard.py worker --target <target.json> --worktree <lane_worktree> --base <base_sha> --out <session_dir>/lanes/r<r>-<slug>-scorecard.json`
3. Run targeted repo unit/type checks (`<checks.test_cmd>` or narrowest package filter).

## Return Format
- `candidate <SHA>` (or `no-candidate <reason>`)
- **Sketch (6 lines):** target, bound, floor, design/class, memory delta, kill-if
- **Visual note:** `none` | `expected-improvement (<what>)` | `minor-shift (<what & why bar holds>)`
- **Verification:** exact commands run, pass/fail, net lines (`+A / -D`), scorecard exit code
```
