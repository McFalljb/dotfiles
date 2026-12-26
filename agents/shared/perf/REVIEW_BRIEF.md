# Adversarial review of a perf change

The perf-specific half of a `deckhand.reviewer` brief; skill `adversarial-review` has the launch call, the verify step
and the two-round cap. Use it for a lane's candidate (perf-swarm) and for a kept run the after-hook marked REVIEW DUE
(perf-autoresearch). Model: read `target.json` `.models.reviewer` (or `.models.reviewer_alt` if identical to the author
model); edit `models.json` to change defaults globally.

```markdown
# Adversarial review of <change> at <HEAD>

## Goal of the change
<hotspot, class (architectural | structural | micro), the sketch's prediction and the measured result:
score <before> -> <after>, steady, p99, pmax, the hotspot's ms before and after>

## Scope
`git diff <BASE>..<HEAD>` in this worktree. Evidence: <run dir>/score.json, <lane scorecard.json>, anticheat.json, visual/compare.json.
Angle: is this gain real, free, and safe to keep?

## Attack these first
1. **The gain is not real.** Does the diff do less work for the same picture, or less picture? Follow every flag in
   `scorecard.json`, `anticheat.json`, and `score.json` (counts that moved, quality levers touched, any removed
   `core.zone`/`core.count` profiling call — require explicit justification if the pass itself was not deleted — and
   report-only `metal-stats.py --diff` AIR IR / native binary deltas when shaders changed) to the line that explains it.
   For every newly read field, uniform, or flag in the diff, trace at least one call upstream *outside the diff* to
   confirm production populates it (not dead-wired, zero-initialized, or set only in tests).
2. **The look.** What can this change show wrongly that four still views would miss: motion, other weather and
   hours, other places, other quality levels, the edge of the view distance?
3. **The worst frame.** Which new path is rare and expensive (a miss, a rebuild, a first use, a resize)? What does
   it cost and when does it run?
4. **Caches.** For each new or widened cache or stamp: verify a complete input-dependency list for the cache key/stamp
   (check every upstream state, resource, and generation counter that can invalidate it), plus the memory bound, the
   bandwidth trade, and the miss cost. Is the underlying computation still slow for a reason the change left in place?
5. **Correctness under the new structure.** Batching, reordering and concurrency change order and lifetime: data
   races, stale data across frames, determinism of the simulation, save and network formats. Verify every newly read
   field/uniform/flag has an upstream production writer outside the diff and every listed cache/stamp invalidation
   dependency triggers invalidation.
6. **Portability and vendored code.** What breaks on the other platform or the other quality levels? Is a vendor
   patch minimal and necessary?
7. **Complexity.** What could be deleted with the gain kept? Name the simpler design if there is one.

## Rules
Read-only. Do not run the bench or start a host (the GPU is being timed). Running <unit test command> is allowed.

## Output
Your agent prompt's format: findings most severe first with file:line, the failure scenario, severity and
confidence; then the reviewed SHA and VERDICT.
```
