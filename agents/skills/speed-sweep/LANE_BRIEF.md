# Speed-Sweep Lane Brief

Template for launching a `deckhand.worker` lane in `speed-sweep` Phase 2. Fill every `<...>`; `"none"` is valid, a blank section is not.

```markdown
# Speed-sweep lane <lane-id>: <short optimization goal>

## Goal and success criteria
Eliminate or structurally reduce the cost of <audit IDs & hotspot summary> in <repo/target>.
- Baseline (from Run Card): <exact counts & timing, workload parameters>
- Target class: <architectural | structural> — predicted win: <counts & end-to-end speedup>
Done is one locally committed candidate that:
1. Moves the deterministic counts cleanly toward the sketch's prediction using the frozen Run Card instrument.
2. Passes a differential semantic check (old vs. new outputs/result sets match on identical inputs, including empty, NULL, duplicate, and boundary cases).
3. Passes all build, lint, type, sanitizer/race, and test checks with zero new failures relative to the Run Card's known-failing list.
4. Preserves the Safety Floor.
OR a truthful `no-candidate` report proving via the kill-if measurement or the protecting invariant's `file:line` (not a hand-waved sketch alone) why the optimization does not hold.

## Context
- Audit & Run Card: <session_dir>/AUDIT.md (IDs: <IDs>; known-failing tests: <list or none>)
- Active domain lens(es) — read before coding: <paths to lenses/*.md>
- Research notes (if any): <session_dir>/research/<lane-id>.md (or "none")
- Code to change: <exact file paths & entry points>
- Confirmed DB / host / side-effect target: <local/disposable target & lane DB/port suffix, or "none / static-only">
- Run Card commands: setup `<cmd>`, build `<cmd>`, lint/type `<cmd>`, test `<cmd>`, sanitizer/race `<cmd or n/a>`, frozen count/repro `<cmd>`

## How to work
1. **Verify the sketch against live code** before editing (class, share, workload, floor, kill-if). If within 2x of floor or <1.2x micro-only without code deletion, prove it with the kill-if probe and report `no-candidate`.
2. **Implement the chosen design** strictly within your owned paths, keeping control flow clean (`Push Ifs Up And Fors Down`) and preserving all bounds, validation, error handling, lifetimes, and semantics (Safety Floor).
3. **Document any cache** (if added/widened) with all 4 Cache Gate lines (underlying cause, key/tenant/multi-instance invalidation/immutability, hard memory cap, bandwidth trade & miss storm).
4. **Verify before committing (Pre-Review checks):**
   - **Never modify the frozen benchmark harness/dataset or weaken/skip pre-existing tests** (unless the user explicitly targeted test-suite performance, in which case preserve all assertions and verify order-independence). List any edited pre-existing test with justification.
   - Run a **differential semantic check** (old vs. new outputs on identical edge-case inputs).
   - Capture exact deterministic counts before vs. after using the frozen instrument (wrap every `EXPLAIN (ANALYZE, BUFFERS)` in `BEGIN; ...; ROLLBACK;` on the confirmed local/disposable DB only, or plain `EXPLAIN` for DML). **Do NOT rely on parallel timing for verdicts** — report counts + optional advisory timing; the coordinator runs authoritative timing serially.
   - Run full relevant build, lint, type, sanitizer/race (per active lens), and test commands from the Run Card (using your isolated lane DB/port suffix when applicable).
5. **Commit locally** on branch `<branch>` explaining what changed, why, and the deterministic count delta.

## Binding constraints
- Work only in `<worktree path>` on branch `<branch>` (forked at `<base SHA>`). Commit locally; no push, merge, or PR.
- Owned paths (disjoint): `<owned paths>`. Shared-resource owner (migrations/lockfile/DB): `<yes | no>`. If edits are needed outside owned paths, stop and report.
- Never touch a shared/staging/prod DB, host, or external side-effecting service; never disable bounds/safety checks (`-no-bounds-check`); never add blind truncating `LIMIT`s; never install system packages or run `sudo`.
- No unrelated refactors, formatting churn, or speculative abstractions.
- Run long commands synchronously; stop every background process you started before reporting.
- Ask with `contact_supervisor` (or report blockers if unavailable) when a contract/schema decision is needed instead of guessing.

## Deliverable
- `candidate <SHA>` or `no-candidate` (with kill-if measurement or `file:line` evidence).
- Final sketch (class, share, workload, floor, predicted vs. observed counts).
- Deterministic counts before vs. after (+ optional advisory timing) + differential semantic check summary.
- Exact build/lint/type/sanitizer/test commands run with pass/fail results (confirming zero new failures vs. Run Card) + explicit list of any modified/deleted pre-existing tests (or "none").
- Cache Gate 4-liner (if any cache touched) + migration/locking caveats or open risks.
```
