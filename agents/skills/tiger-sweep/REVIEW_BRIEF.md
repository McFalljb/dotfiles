# Tiger-Sweep Adversarial Review Brief

Template for launching `deckhand.reviewer` on a `tiger-sweep` candidate. Choose 1 or 2 independent cross-provider reviewers per the Risk Class table in [`LOOP.md`](LOOP.md).

```markdown
# Adversarial review of tiger-sweep <lane-id> at <HEAD>

## Goal of the change
<audit IDs, active CALIBRATION.md profile for this lane, hazards targeted, failure scenarios closed>

## Scope
`git diff <BASE>..<HEAD>` in `<worktree path>` (two commits: red test `<TEST_SHA>`, fix `<HEAD>`).
Active calibration reference — read the lane's profile AND the Language Assert Mechanics table: `<path to CALIBRATION.md>`.
Related context files: `<paths>`.
Review angle: <e.g. "Failure modes, assert/crash mechanics, bound hit behavior & calibration" | "Concurrency/async invariants, timeout/retry safety, edge cases & test rigor">.

## Validation evidence so far
- Coordinator-verified red -> green tests: <test names + verified initial hazard failure on TEST_SHA>
- Checks / static / race runs: <exact commands and pass/fail; Run Card known-failing list>
- Pre-existing tests modified/deleted: <list or "none">

## Attack these first
1. **Assert / throw / panic safety & language mechanics:** For EVERY new `assert`, `throw`, `panic`, `unwrap`, or fail-fast check: (a) what catches it (could a Node callback throw or Go goroutine panic kill the whole server, or a Rust panic poison a `Mutex`)? (b) does it silently vanish in production (`python -O`, C `NDEBUG`, Odin `-disable-assert`, Rust `debug_assert!`)? (c) can untrusted external input trigger a remote crash/DoS? (d) if it fires after an irreversible side effect (e.g. postcondition/post-read airlock), is recovery explicit (rollback / idempotent restart / compensation) rather than torn state or silent continuation?
2. **Bounds, `max+1` silent truncation & off-by-one arithmetic:** For EVERY new loop, queue, batch, or SQL `LIMIT`: **what happens at `max + 1` on a result set or queue?** Reject silent truncation (`LIMIT 1000` dropping row 1001 is an S0!). Verify evidence/approval for the limit value, `0` / `max` / `max+1` boundaries, `index` vs `count` vs `size`, and integer overflow/`NaN`/`Inf`.
3. **Timeouts, retries & error-path cleanup:** Does every new timeout actually cancel the underlying work (no leaked goroutine/promise/DB query behind `Promise.race` or `select`)? Are retries strictly limited to proven-idempotent ops at ONE layer (no multi-layer retry storm)? Does any error path leak locks, FDs, DB connections, temp files, or leave dirty transactions/partial writes?
4. **Async, concurrency & crash consistency:** Can state still drift across an `await`/yield/lock boundary? Are dual-writes/read-modify-writes protected? Could new locks or backpressure caps deadlock or starve?
5. **Test rigor & anti-gaming:** Did commit 1's test fail on the real hazard assertion (not a missing symbol/mock tautology; any test seam in commit 1 is behavior-preserving)? Are fault tests deterministic (zero `sleep` synchronization, real boundary injection, asserting observable contracts)? Were any pre-existing tests weakened or deleted?
6. **Performance & compatibility regressions:** Did any new assertion/validation introduce $O(N^2)$ work, hot-loop I/O/allocations, or break callers expecting existing error types, wire formats, or shell exit codes (`set -e` breaking `grep -c` / BSD flags)?
7. **Dogma & churn check:** Flag any S2 linter wars, mechanical function chopping, cosmetic renames, or speculative abstractions that add complexity without closing a concrete failure mode.

## Rules
Read-only. Do not modify files. Running the existing test suite (`<test command>`) is <allowed | not allowed>. Focus strictly on the diff and its contracts; do not audit unrelated untouched code.

## Output
Findings ordered most severe first (`P0` > `P1` > `P2`) with `file:line`, concrete failure scenario, severity, and confidence; then reviewed SHA and `VERDICT: approve | approve-with-fixes | block`.
```
