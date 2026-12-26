# Speed-Sweep Adversarial Review Brief

Template for launching `deckhand.reviewer` on a `speed-sweep` candidate. Choose 1 or 2 independent cross-provider reviewers per the Risk Class table in [`LOOP.md`](LOOP.md).

```markdown
# Adversarial review of speed-sweep <lane-id> at <HEAD>

## Goal of the change
<audit IDs, target hotspot, share %, class (architectural | structural), workload, predicted vs. observed counts (note: authoritative serial timing runs post-review unless already provided)>

## Scope
`git diff <BASE>..<HEAD>` in `<worktree path>`.
Active domain lens(es) — read their Safety Floor & Traps sections before reviewing: `<paths to lenses/*.md>`.
Related context files: `<paths>`.
Review angle: <e.g. "Correctness, differential semantics, lens traps & count validity" | "Safety floor, concurrency/lifetimes, tail latency & failure modes">.

## Validation evidence so far (Pre-Review)
- Deterministic counts (frozen harness): <before -> after>
- Differential semantic check: <inputs tested & result>
- Checks / sanitizers run: <exact commands and pass/fail; Run Card known-failing list>
- Pre-existing tests modified/deleted: <list or "none">

## Attack these first
1. **Is the count/structural win honest and real?** Did the diff eliminate or restructure work for the exact same contract, or did it silently drop work (e.g. blind `LIMIT` truncation), optimize a trivial share, tamper with frozen fixtures/tests, or trade fewer queries/ops for a slower join/plan?
2. **Active lens Safety Floor & Traps:** Attack every trap listed in the linked active lens(es) above (SQL semantics & migration locks, backend pool deadlocks & batch loss, native borrowed-view / `sync.Pool` / scratch-arena lifetimes & sanitizers, UI production builds / stale closures / listener leaks).
3. **Semantic & edge-case equivalence:** Check empty inputs, `NULL`s, duplicates, tie-breakers, pagination boundaries, partial failures, encoding/collation, integer overflow, and timezone/rounding edge cases.
4. **Tail latency & worst-case path:** What rare path worsened (`p99`/`p999`, lock contention, cold cache stampede, index write-amp, blocking migration, huge batch spike)?
5. **4-Line Cache Gate (if any cache was added/widened):** Could the underlying slow path be fixed directly? Does the key include tenant/user/permissions/flags/locale? Does invalidation reach every process/instance? Are cached values immutable/copied? Are hard memory cap and miss-storm behavior watertight?
6. **Concurrency & resource lifecycles:** Check data races, stale state across `await` yields, shared mutable buffers, or leaked connections/handles/goroutines/timers.
7. **Simplicity & deletion test:** What code can be deleted while keeping the gain? Flag hitchhiking edits outside the hotspot or speculative abstractions.

## Rules
Read-only. Do not modify files. Running the existing test suite (`<test command>`) is <allowed | not allowed>. Focus strictly on the diff and its contracts; do not audit unrelated untouched code.

## Output
Findings ordered most severe first (`P0` > `P1` > `P2`) with `file:line`, concrete failure scenario, severity, and confidence; then reviewed SHA and `VERDICT: approve | approve-with-fixes | block`.
```
