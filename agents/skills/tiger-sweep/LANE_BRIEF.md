# Tiger-Sweep Lane Brief

Template for launching a `deckhand.worker` lane in `tiger-sweep` Phase 2. Fill every `<...>`; `"none"` is valid, a blank section is not.

```markdown
# Tiger-sweep lane <lane-id>: <short hardening goal>

## Goal and success criteria
Harden <audit IDs & summary> in <repo/target> under the `<calibration profile>` runtime profile.
Done is **two local commits** on branch `<branch>` (commit 1: tests + any listed, behavior-preserving test seams; commit 2: fix) where:
1. Commit 1 adds deterministic negative/fault tests against existing APIs for every behavioral finding that fail on the **actual hazard assertion** (including a watchdog deadline *"did not return/cancel within X"* for missing-timeout tests; never a compile or import error) against the unfixed code.
2. Commit 2 applies the minimal, calibrated TigerStyle fix turning commit 1's tests green with zero new failures relative to the Run Card's known-failing list.
3. Every new bound declares explicit hit behavior (`max+1` reject, paginate, or backpressure — never silent truncation), every timeout cancels underlying work, and every retry is opt-in and proven idempotent.
4. All build, lint, type, static-analysis, sanitizer/race, and test checks pass cleanly.
OR a truthful `no-candidate` report citing the exact protecting invariant's `file:line` proving the hazard cannot occur.

## Context
- Audit & Run Card: <session_dir>/AUDIT.md (IDs: <IDs>; known-failing tests: <list or none>)
- Runtime calibration — read the active profile AND the Language Assert Mechanics table: <path to CALIBRATION.md> — active profile: **<profile name>**
- Research notes (if any): <session_dir>/research/<lane-id>.md (or "none")
- Code to harden: <exact file paths & locations>
- Settled limits / timeouts / failure policy from AUDIT.md: <exact crash vs. reject/rollback/retry policy & approved limit/timeout values>
- Confirmed DB / host / lane isolation: <local/disposable target & lane DB/port suffix, or "none">
- Run Card commands: setup `<cmd>`, build `<cmd>`, lint/type/static `<cmd>`, test `<cmd>`, sanitizer/race `<cmd or n/a>`

## How to work
1. **Verify each finding against live code** before editing. If an existing invariant already closes the hazard, cite its exact `file:line` and report `no-candidate`.
2. **Commit 1 — Red negative/fault tests (+ listed behavior-preserving seams only):**
   - Write deterministic tests exercising the real failure boundary through existing APIs (fake HTTP server, disposable test DB, injected clock, barrier/channel-controlled concurrency — **never use `sleep` as a synchronization mechanism**, deterministic N/N; watchdog deadlines for missing-timeout hang checks are valid). If a typed language requires a minimal, behavior-preserving seam (e.g., optional clock/URL parameter with unchanged default) so commit 1 compiles, list it explicitly in commit 1. Prefer property/fuzz tests for parsers, encoders, and numeric/money math. For standalone scripts without a test harness, write an executable repro script.
   - Assert the **observable contract** (not brittle error message strings or mocked wrapper internals).
   - Run the tests on the unfixed code and record the exact failing hazard assertion output. Commit tests ONLY (`test(<lane-id>): reproduce <hazards>`). **If a repo pre-commit hook blocks commit 1 because the test is intentionally red, report it instead of bypassing with `--no-verify`** (the coordinator verifies red→green directly from the test diff).
3. **Commit 2 — Minimal calibrated fix ONLY:**
   - Handle operating errors explicitly (canceling timeouts, opt-in idempotent single-layer retries with jitter, clean rollback/cleanup, zero log-and-continue).
   - Enforce explicit bounds with declared hit behavior (**never silent truncation**; use `LIMIT max+1` → error, pagination, or backpressure) and evidence-backed/approved limit values.
   - Add calibrated boundary checks / airlocks using the language's non-strippable mechanism (`CALIBRATION.md`); place preconditions before the first irreversible side effect, and name recovery (rollback / idempotent restart / compensation) for any post-write check.
   - Close POCPOU, stale-across-`await`, read-modify-write, dual-write, and resource-leak gaps; centralize explicit client options per boundary preserving effective defaults unless approved.
   - Never weaken, skip, or silently edit pre-existing tests (if an obsolete test must change, list it explicitly with justification).
4. **Verify before committing fix:**
   - Confirm commit 1's tests now pass N/N deterministically (using your isolated lane DB/port suffix when applicable).
   - Run full relevant build, lint, type, static-analysis, sanitizer/race, and test commands from the Run Card (zero new failures relative to known-failing list).
   - Commit the fix (`fix(<lane-id>): harden <hazards>`) with a message stating the failure scenarios closed and invariants enforced.

## Binding constraints
- Work only in `<worktree path>` on branch `<branch>` (forked at `<base SHA>`). Commit locally; no push, merge, or PR.
- Owned paths (disjoint): `<owned paths>`. Shared-resource owner (migrations/lockfile/DB): `<yes | no>`. If edits are needed outside owned paths, stop and report.
- Never touch a shared/staging/prod DB or host, never fight repo linters, never add S2 style-only churn to untouched code, never break public API/wire compatibility unless approved in `AUDIT.md`, and never put heavy checks or $O(N^2)$ work in hot inner loops.
- Run long commands synchronously; stop every background process you started before reporting.
- Ask with `contact_supervisor` (or report blockers if unavailable) if a limit value, failure policy, or public contract decision is ambiguous.

## Deliverable
- `candidate <fix SHA>` (with `<red-test SHA>`) or `no-candidate` (with protecting invariant `file:line`).
- Finding-by-finding table (`ID | Failure scenario | Red test & initial hazard failure output | Bound hit behavior / fix summary | Post-fix status`).
- Boundary checks / bounds / client options added (with `file:line`).
- Exact build/lint/type/static/race/test commands run with pass/fail results (confirming zero new failures vs. Run Card) + explicit list of any modified/deleted pre-existing tests (or "none").
- Any tradeoffs, subtle assumptions, or open risks.
```
