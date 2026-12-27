# Performance Principles & Unattended Rules

## Optimization bar
Name the class before touching code:
- **Architectural (`>= 2x` on hotspot):** eliminate work — cull hidden draws/passes, stop redundant uploads/rebuilds, eliminate per-frame allocations/GC spikes, drop $O(N^2)$ scans, move heavy work off the main thread or out of the hot pass. Prioritize these first.
- **Structural (`1.2x – 2x`):** align the same work with the hardware — instancing/batching, tighter layouts, fewer state/pipeline binds, streaming over stalling, tighter pass/resource packing.
- **Micro (`< 1.2x`):** cheaper instructions inside the same structure. Skip unless it deletes code or rides cleanly inside a larger architectural win.

## Pre-code sketch
Every lane writes a 6-line sketch before editing:
```
target:    <pass / CPU zone / hitch stretch> — <baseline ms or spike ms> (<share%>)
bound:     <gpu-frag | gpu-vert | gpu-bw | cpu-work | sync/wait | streaming/io> (<evidence>)
floor:     <cost if only unavoidable work remained>
design:    <chosen design> | class: <arch|struct> | predicted: <ms / hitch delta>
memory:    <net RSS/VRAM delta estimate>
kill-if:   <observation that disproves this sketch>
```

## 4-Line Cache Gate & Memory Budget
Never "buy" frame time with unbounded RAM/VRAM or load-time regressions. Before adding or widening any cache/pool:
1. Why the underlying work cannot be eliminated or made cheaper directly first.
2. **Key & invalidation:** exact key covering every state input; explicit invalidation path.
3. **Hard memory cap:** bounded bytes/entries and deterministic eviction policy.
4. **Miss / tail cost:** cold-start and worst-frame (`pmax`) impact when the cache misses.

Deleting an obsolete cache or redundant buffer at a score tie (`net_lines <= 0`) is always a keep.

## Fast-test & worktree rules
- Workers edit only inside their assigned isolated worktree (`<parent>/<repo>-worktrees/<slug>`) and touch only their assigned owned paths.
- Workers run **zero GPU benchmarks** and **zero visual captures**; the coordinator owns the GPU under one machine-wide lock.
- Keep lane CPU/static checks **under 1 minute** (targeted tests covering touched packages, zero raw sleeps, hang-only timeouts).
- Never run GPU benchmarks on battery (`quiet.require_ac: true`).

## Vendored / third-party code
Prefer fixing game or engine code first. If a win truly requires editing `vendor` paths, log a `vendor` entry in `ATTENTION.md` explaining why and wait for explicit user approval before merging to `main`.
