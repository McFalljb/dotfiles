---
name: tiger-sweep
description: "TigerStyle safety hardening sweep — hunts cold error paths, unbounded ops, async/concurrency hazards, and contract bugs via fault tests and adversarial review."
version: 3
created_by: user
status: active
locked: false
pinned: false
usage_count: 0
last_used_ts: 0
evidence: ""
disable-model-invocation: true
---

# tiger-sweep

Harden a codebase, service, module, or script using TigerStyle's **Safety → Performance → Developer Experience** foundations, calibrated per path to the target runtime. Where `speed-sweep` optimizes the hottest 3%, `tiger-sweep` hunts the **cold, rarely-exercised 97%** — error handlers, shutdown/drain paths, timeout/retry loops, malformed inputs, async yield points, and state boundaries where silent corruption and outages hide.

Read [`LOOP.md`](LOOP.md) first for invocation modes, three-tier sizing (`Tight` / `Standard` / `Wide`), harness fallbacks, Step 0 Grounding & Run Card, worktree isolation, risk-scaled review, and reporting.
Read [`CALIBRATION.md`](CALIBRATION.md) at Step 0 and assign the right runtime profile **per path or per lane** (mixed monorepos may use multiple profiles).

## The 7 TigerStyle Safety Pillars

Audit in-scope paths against these seven concrete engineering pillars (skip formatting/style-only nits):

1. **Operating errors vs. programmer bugs:**
   - Every external boundary (network, DB, disk, parser, subprocess, queue, user input) handles operating errors explicitly. Eliminate bare catches, ignored returns, floating promises, silent fallback defaults, and **log-and-continue** masquerading as error handling (Yuan et al., OSDI 2014: 92% of catastrophic failures came from mishandled non-fatal errors).
   - **Timeouts are mandatory on external I/O and must cancel the underlying work** (`AbortSignal`, `context.Context`, socket deadline — never leave leaked work running behind `Promise.race` or an abandoned `select`). Tightening or setting a timeout counts as a **limit value** (cite production/scale evidence or get user approval).
   - **Retries are opt-in:** add retries ONLY for proven-idempotent or idempotency-keyed operations, on retryable error classes only, at **one layer** (never stack retries across client + middleware + worker), with jitter and a total deadline ≤ the caller's budget.
   - Distinguish **operating errors** (expected → validate/reject/rollback cleanly) from **programmer bugs** (impossible invariants → fail fast per `CALIBRATION.md`). Place precondition checks **before** the first irreversible side effect; any check that can fire after one (postconditions, post-read airlocks) must specify its recovery (transaction rollback, crash + idempotent restart, or compensating action) and never silently continue.
2. **Bound everything — with explicit hit behavior:**
   - Put an explicit upper bound on every unbounded loop, queue, channel, batch, SQL query, pagination page size, cache, retry counter, payload/buffer size, concurrency fan-out, and recursion depth (an explicit depth guard suffices for recursion — do not rewrite clear bounded recursion into fragile manual stacks).
   - **Every bound MUST declare what happens when hit:** **reject loudly** (e.g. `LIMIT max + 1` → explicit error), **paginate/stream to completion**, or **apply explicit backpressure**. **Never silently truncate data.**
   - **Every new limit or timeout value** must cite production/scale evidence (not a small dev DB), schema/protocol spec, existing config, or explicit user approval in Phase 1.
   - Check explicit integer widths, overflow/underflow/truncation on wire formats, sizes, and accounting math.
3. **Paired assertions ("airlocks") & positive/negative space:**
   - Enforce calibrated boundary checks (preconditions, postconditions, startup/config invariants) using the target language's **real non-strippable mechanism** from `CALIBRATION.md` (e.g. Python `assert` vanishes under `-O`; C `NDEBUG` / Odin `-disable-assert` strip asserts).
   - Split compound assertions (`assert(a); assert(b);`) so failures pinpoint the exact broken invariant; check both **positive space** (valid invariants) and **negative space** (rejected boundaries).
   - Limit **paired assertions ("airlocks")** to trust, persistence, and state-transition boundaries (pre-write + post-read, producer + consumer, state transition before + after) rather than boilerplate on internal helpers.
4. **High-impact everyday failure classes (hunt list):**
   - **Numeric/money traps:** floating-point money, `NaN`/`Inf` bypassing `if (x > limit)` checks (use `!(x <= limit)` or `isfinite`), JS `Number` > $2^{53}$ truncating 64-bit IDs.
   - **Time traps:** wall-clock timestamps used for durations/deadlines (use monotonic clocks), naive datetimes, DST-crossing buckets/schedules.
   - **Crash-consistency & partial writes:** dual-writes without outbox (DB commit + queue/email/webhook), cross-filesystem temp+rename or missing `fsync` (`F_FULLFSYNC` on macOS), read-modify-write lost updates (missing optimistic version / `SELECT FOR UPDATE` / atomic SQL), blocking DDL migrations on live tables.
   - **Lifecycle & shutdown:** missing `SIGTERM` graceful drain, leaked goroutines/promises/FDs/timers/locks on error paths.
   - **Control flow & state locality:** `Push Ifs Up And Fors Down` (centralize branching/mutation in coordinator; keep leaf helpers pure), eliminate aliased/duplicated state, close **POCPOU** (Place-of-Check to Place-of-Use) / **TOCTOU** gaps.
5. **Async & concurrency safety (run-to-completion & self-paced):**
   - **Run-to-completion across suspensions:** any precondition checked *before* an `await`/yield/lock release can be stale *after* it — keep state transitions synchronous and atomic, or re-validate/use atomic CAS or DB constraints after yielding.
   - **Self-paced over reactive:** prefer bounded queues, pull loops, and explicit backpressure over unbounded work triggered directly by external events.
   - Verify lock ordering, cancellation cleanup, and paired resource acquire/release (`defer`/`finally`/`with`).
6. **Explicit contracts & anti-footgun interfaces:**
   - **Explicit boundary options:** centralize external client options (timeouts, limits, TLS, encodings, isolation levels) in **one configured client per boundary**, preserving the currently effective default unless a behavior change (e.g. changing SQL isolation level) is explicitly approved.
   - Keep **units in the type or name** (`timeout_ms`, `max_bytes`, `Duration`) and avoid swappable positional primitives (two IDs, two bools, two ints) on new or modified APIs — never do cosmetic-only renames across untouched code.
7. **Security & untrusted boundaries (when handling external input/auth/storage):**
   - Parameterized SQL/commands, server-side authorization at the boundary, path-traversal/deserialization/payload bounds, zero secrets or PII in logs/errors (cross-check `owasp-asvs` if a local knowledge store is configured in `AGENTS.md`).

## Phase 1: Read-only audit (`AUDIT.md`)

Skip to Phase 2 only in `resume` mode (after re-checking the Run Card per `LOOP.md`).

1. **Ground & calibrate.** Execute `LOOP.md` Step 0 (repo root, base SHA, dirty check, integration worktree, confirmed **local/disposable** DB/host target, setup/build/lint/type/test/static commands, known-failing test IDs). Read [`CALIBRATION.md`](CALIBRATION.md) and assign the matching profile **per path/module** (mixed monorepos get multiple profiles).
   - **Completion:** Run Card and per-path calibration map are recorded in `STATE.md` (or `AUDIT.md` for Tight tier).
2. **Tool-first hunt, then cold-path audit.**
   - **Run strict static analyzers first (report-only)** on scoped paths using whatever is already installed (never install or `sudo` unprompted): e.g. `ruff check --select B,BLE,S,DTZ`, `tsc --strict` / `eslint` (`no-floating-promises`), `go vet` / `errcheck` / `staticcheck`, `cargo clippy`, `shellcheck`, `-Wall -Wextra -Wconversion`, `odin check -vet`.
   - Build an explicit inventory of in-scope files/boundaries (`rg` error handlers, external I/O boundaries, async yields, SQL/storage paths). For **Wide** scope, dispatch up to 4 read-only scouts by module/directory returning structured findings rows until every inventoried module/boundary is classified.
   - Consult local knowledge (`software-craft-and-tigerstyle.md`, `reliability-determinism-and-dst.md`, `libsearch`, if configured in `AGENTS.md`) where deeper domain rules apply.
   - **Completion:** Static analyzer output is captured, every inventoried module/boundary is classified, and every confirmed hazard has an ID (`T1`, `T2`, ...), exact `file:line`, pillar, blast-radius × reachability severity, concrete failure scenario, calibrated fix, bound/limit evidence (if any), red fault-test plan, risk class (`1` vs `2` reviewers per `LOOP.md`), and disjoint owned paths.
3. **Rank by blast radius × reachability (cap at top ~20) & write `AUDIT.md`.**
   - **`S0` (Critical):** reachable data corruption, silent truncation/data loss, auth/security bypass, externally reachable unbounded OOM/CPU/DoS, deadlocks, or money/accounting corruption.
   - **`S1` (High):** unhandled/swallowed operating errors (`log-and-continue`), missing canceling timeouts, stale preconditions across `await`/locks, races, dual-write/partial-write crash bugs, missing `SIGTERM` drain, or blocking live migrations.
   - **`S2` (Structural — audit-only by default):** POCPOU/state aliasing, implicit defaults, swappable positional footguns, or tangled conditionals. **Do not create standalone S2 lanes** unless attached to an S0/S1 failure scenario (with a characterization test first) or explicitly requested by the user.
   - Cap `AUDIT.md` at the **top ~20** highest-impact findings (summarize overflow count) so whole-repo audits stay actionable. Include the Run Card, per-path calibration map, Ranked Findings Table, per-ID detail + red test plan, and recommended disjoint lane grouping (1–4 lanes).
4. **Gate per `LOOP.md`:**
   - `audit` mode: show `AUDIT.md` (via `desk_show` if available), list the integration worktree/branch + removal or reuse command, and stop.
   - `gated` mode: summarize `S0`/`S1`/`S2` counts, highlight any proposed new limit/timeout values or failure-policy choices, and ask via `ask_user` (*Run recommended top lanes*, *Pick specific IDs*, or *Stop at audit*).
   - `auto` mode: enter Phase 2 (pausing only for the `LOOP.md` `auto` exceptions).
   - **Completion:** `AUDIT.md` is on disk and mode handoff is satisfied.

## Phase 2: Autonomous execute, review, verify

Run [`LOOP.md`](LOOP.md) Phase 2 on the chosen IDs using:

- Worker brief: [`LANE_BRIEF.md`](LANE_BRIEF.md)
- Reviewer brief: [`REVIEW_BRIEF.md`](REVIEW_BRIEF.md) (pass `CALIBRATION.md` and the lane's active profile!)

### Pre-review verification rules (checked per lane BEFORE launching reviewers)

1. **Two-commit red → green proof (coordinator-verified):** every behavioral fix arrives as **two commits** — commit 1 (tests + any listed, behavior-preserving test seams needed to compile against existing APIs in typed languages) and commit 2 (fix). The coordinator runs the new test(s) against commit 1 and verifies the failure is a **hazard assertion** (including a watchdog deadline *"did not return/cancel within X"* for missing-timeout tests; never a compile/import error), then verifies commit 2 turns them green with zero new failures vs. the Run Card. If a repo pre-commit hook blocks commit 1 because the test is red, report it rather than bypassing with `--no-verify` — the coordinator verifies red→green from the test diff directly. For standalone scripts without a test harness, require an executable repro script demonstrating red → green.
2. **Deterministic fault injection (no `sleep` synchronization):** inject faults at real boundaries (fake HTTP server, disposable test DB, injected clock, barrier/channel-controlled interleaving — **never use `sleep` as a synchronization mechanism**, deterministic $N/N$; watchdog deadlines for hang/timeout detection are allowed). Assert observable contracts, not brittle error message strings. Prefer property/fuzz tests for parsers, encoders, and numeric/money invariants.

### Post-review verification rules (run serially by coordinator on integration branch)

3. **Zero uncalibrated churn, full suite & zero perf regression:** run full Run Card build, lint, type, static-analysis, sanitizer/race, and test checks serially on the integration branch (zero new failures vs. Run Card). Reject any lane that violates `CALIBRATION.md`, silently truncates data on a new bound, introduces $O(N^2)$ or hot-loop I/O/allocations inside checks, or rewrites untouched code without closing a confirmed hazard.
