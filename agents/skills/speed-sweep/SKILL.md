---
name: speed-sweep
description: "Audit and optimize performance across backends, SQL, scripts, UIs, and native code using TigerStyle sketches, counts, worktree lanes, and adversarial review."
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

# speed-sweep

Audit and optimize performance on any everyday codebase — a script, backend API, every SQL query in a repo, UI/frontend, or native compute — using TigerStyle's performance engine with Safety as a non-negotiable floor.

Read [`LOOP.md`](LOOP.md) first for invocation modes, three-tier sizing (`Tight` / `Standard` / `Wide`), harness fallbacks, Step 0 Grounding & Run Card, worktree isolation, risk-scaled review, and reporting.

## The bar & mental model

Focus on Knuth's critical 3%; ignore cold code unless the user explicitly pointed at a single function or query.

- **Name the class before any code:**
  - **architectural (2×+ on hotspot):** work eliminated — removed N+1/round-trip, full-table scan eliminated via query/schema change, redundant copy/serialization removed, algorithmic drop ($O(N^2) \to O(N \log N)$ or $O(N)$), or work moved off the critical path. Prioritize these first.
  - **structural (1.2–2×):** same work aligned with the machine — batching, composite/covering indexes, pooling, streaming over buffering, cache-friendly layout, bounded parallelism across disjoint chunks.
  - **micro (<1.2×):** cheaper instructions inside the same structure. **Reject** unless it deletes code or folds cleanly into a larger win.
- **End-to-end materiality gate:** when profiling an application, endpoint, or pipeline (rather than a single user-named query/function or a static-only audit), gate every Phase 2 lane on **≥1.2× predicted end-to-end gain** on the metric the user named. A 50× win on a 2% stage is noise.
- **The sketch (4 resources × 2 axes):** before touching code, sketch **Network → Disk/SQL → Memory → CPU** (slowest first, **weighted by access frequency**) across **Bandwidth** and **Latency**:
  ```
  target:    <query / endpoint / loop / stage>: <current counts & timing>
  share:     <% of profiled end-to-end wall or total DB time> (or "direct user target" / "static-only")
  workload:  <N/rows, concurrency, cold vs warm, build flags>
  frequency: <N calls/req or items/run> x <bytes, rows, or ops each> = <total>
  bound:     <network | disk/sql | memory | cpu> — <bandwidth | latency> (<why>)
  floor:     <cost if only unavoidable work remained> (within 2x of floor -> stop, move on)
  designs:   A <predicted> | B <predicted> -> chosen: <one>, class: <arch|struct>, predicted: <counts & e2e speedup>
  kill-if:   <measurement that disproves this sketch>
  ```
- **Control plane vs. data plane (`Push Ifs Up And Fors Down`):** validate, route, authorize, and bind once per batch; let the hot loop sprint over dense, uniform chunks. Read data directly where it lies without redundant copies or serialize/parse hops.
- **4-Line Cache Gate:** treat a cache as a last resort, never a bandaid over a slow path. Before adding or widening any cache, document all four lines in the sketch and report:
  1. Why the underlying computation is slow — and why it cannot be fixed directly first.
  2. **Key, scope & invalidation:** key covers every input affecting output (**tenant, user, permissions, feature flags, locale**); invalidation reaches **every process/instance**; cached values are immutable or defensively copied (and watch `lru_cache` on methods pinning `self`).
  3. **Memory bound:** hard cap in bytes/entries and eviction policy.
  4. **Bandwidth trade & worst-case miss cost:** cold-start / stampede (`singleflight`) / `p99` tail impact.
  Deleting an obsolete cache at a tie is a win.
- **Safety floor (non-negotiable):** speed never buys regressions in bounds, input validation, error handling, transaction isolation/durability, auth/tenant isolation, memory/lifetime safety (`-no-bounds-check` is forbidden), or unbounded queues/fan-out. Tail latency (`p99`/`p999`) may not regress beyond measured noise or the endpoint's explicit latency SLO (any batching window trading `p50` for tail latency must state its bounded budget).

## Domain lenses (load all that match)

Load every lens matching the target stack (polyglot monorepos may load 3+):

- SQL queries, ORMs, migrations, PostgreSQL / MySQL / SQLite → [`lenses/sql-db.md`](lenses/sql-db.md)
- HTTP/gRPC APIs, backends, workers, queues, microservices → [`lenses/backend-api.md`](lenses/backend-api.md)
- Python, TS/JS, Bash, CLIs, ETL scripts, startup & build/test perf → [`lenses/scripts-batch.md`](lenses/scripts-batch.md)
- React, web frontends, Electron/desktop UI frame loops → [`lenses/ui-frontend.md`](lenses/ui-frontend.md)
- Odin, C, C++, Rust, Go compute/memory/concurrency hot paths → [`lenses/systems-native.md`](lenses/systems-native.md)

## Phase 1: Read-only audit (`AUDIT.md`)

Skip to Phase 2 only in `resume` mode (after re-checking the Run Card per `LOOP.md`).

1. **Ground & load lenses.** Execute `LOOP.md` Step 0 (confirm local/disposable DB/host & zero external side effects **before** bootstrap; repo root, base SHA, dirty check, integration worktree, setup/build/lint/type/test/bench commands, known-failing test IDs) and load all matching `lenses/*.md` files.
   - **Completion:** Run Card and active lenses are recorded in `STATE.md` (or `AUDIT.md` for Tight tier).
2. **Baseline counts, frozen harness & repro.** Inside the integration worktree, establish the count/benchmark instrument **once** — if a new query-counter test or micro-harness is needed, commit it as the first commit on the integration branch (or place it in `<session_dir>/bench/`) **before cutting Phase 2 lanes** so every lane runs the exact same frozen instrument. Capture deterministic counts first (`EXPLAIN (ANALYZE, BUFFERS)` always wrapped in `BEGIN; ...; ROLLBACK;` on a confirmed local/disposable DB only, or plain `EXPLAIN` for DML; query counts; RPC round-trips; allocations/copies; syscalls/bytes; render counts) plus clean serial baseline timing (`p50`/`p95`/`p99` where relevant) with frozen workload parameters. If no local DB/dataset exists, record static complexity/query counts and mark the Run Card `"static-only"` (label findings `"unverified at scale"`).
   - **Completion:** Frozen harness/command, workload parameters, deterministic counts, and clean baseline timing (or `"static-only"`) are recorded in the Run Card.
3. **Inventory & sweep.** Build an explicit inventory of in-scope targets (`rg` query sites, endpoints, hot files, or top profiled frames). For **Wide** scope, dispatch up to 4 read-only scouts (`LOOP.md`) returning hotspot table rows. Evaluate slowest-resource-first (Network → Disk/SQL → Memory → CPU, weighted by frequency) using the active lenses. Fill the sketch for every bottleneck above the bar; explicitly mark every remaining inventoried item `near-floor`, `cold`, or `micro-skipped`.
   - **Completion:** Every inventoried file/site is accounted for in `AUDIT.md`; every candidate hotspot has an ID (`P1`, `P2`, ...), class, full sketch, risk class (`1` vs `2` reviewers per `LOOP.md`), and disjoint owned paths (with shared-resource ownership flagged for migrations/DBs).
4. **Write `AUDIT.md` & gate.** Write `<session_dir>/AUDIT.md` with:
   - The Run Card + active lens(es).
   - Ranked Hotspot Table (`ID | Target | Share | Class | Resource Bound | Current → Predicted | Risk (1/2 rev) | Owned Paths`).
   - Full sketches per ID + recommended disjoint lane grouping (up to 4 lanes) + inventory summary of skipped items.
   - Hand off per `LOOP.md`:
     - `audit` mode: show `AUDIT.md` (via `desk_show` if available), list the integration worktree/branch + removal or reuse command, and stop.
     - `gated` mode: summarize top findings and ask via `ask_user` (*Run recommended top lanes*, *Pick specific IDs*, or *Stop at audit* — **recommend *Stop at audit*** if Run Card is `"static-only"` and lacks query-count tests).
     - `auto` mode: enter Phase 2 (pausing only for the `LOOP.md` `auto` exceptions).
   - **Completion:** `AUDIT.md` is on disk and mode handoff is satisfied.

## Phase 2: Autonomous execute, review, verify

Run [`LOOP.md`](LOOP.md) Phase 2 on the chosen IDs using:

- Worker brief: [`LANE_BRIEF.md`](LANE_BRIEF.md)
- Reviewer brief: [`REVIEW_BRIEF.md`](REVIEW_BRIEF.md) (pass all active lens paths!)

### Pre-review verification rules (checked per lane BEFORE launching reviewers)

1. **Frozen harness & deterministic counts:** worker ran the exact frozen Run Card instrument and moved deterministic counts toward the sketch's prediction (no concurrent timing claims treated as authoritative).
2. **Differential semantic check:** old vs. new output/result sets match on identical inputs (including empty, `NULL`, duplicate, and boundary cases), with pre-existing tests intact (any edited test explicitly justified).
3. **Safety floor & sanitizers:** build, lint, type, tests (zero new failures vs. Run Card), and native sanitizers/`-race` where applicable all pass cleanly.

### Post-review verification rules (run serially by coordinator on integration branch)

4. **Authoritative serial timing:** coordinator runs interleaved before/after timing serially against `<base SHA>` (via a clean baseline worktree or baseline copy) vs. the integration branch: warm-up + **≥10 runs** for fast (<1s) ops (**≥3–5 runs** for slow multi-second jobs), release/production build flags, measured noise floor; test algorithmic changes at **two sizes** ($N$ and $4N$/$10N$).
5. **No proxy wins (with static-only rule):**
   - **Normal runnable target:** every kept lane must move **both** deterministic counts **and** show real end-to-end speedup exceeding measured noise and justifying any added code (flag any kept lane below its predicted 1.2× class as a model miss; flat timing is kept ONLY if it deletes code). Never keep a lane whose count dropped while wall time or `p99` worsened beyond noise.
   - **Static-only Run Card (no local/disposable DB):** a lane may be kept on **deterministic count proof alone** (e.g., query-count test or SQLite/seeded-fixture plan) and MUST be explicitly labelled **`unverified at scale`** in `REPORT.md`.
6. **Per-lane attribution (drop hitchhikers) & keep the score:** verify each merged lane moved its declared hotspot (measuring lane branches individually if shared metrics overlap); drop flat code-adding hitchhikers and re-verify once. Record predicted vs. measured numbers side-by-side in `REPORT.md`; any sketch off by >2× gets one line naming what the mental model missed.
