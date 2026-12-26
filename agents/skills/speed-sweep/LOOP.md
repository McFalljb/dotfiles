# Shared Sweep Loop

<!-- Keep byte-identical between speed-sweep/LOOP.md and tiger-sweep/LOOP.md. After editing any sibling file in Deckhand-managed skills, re-trust assets (`skill_trust_assets`) so harness exports stay in sync. -->

Common two-phase orchestration for `speed-sweep` and `tiger-sweep`. Read once at session start; each skill supplies its own audit rules, lenses/calibration, lane brief, review brief, and Phase 2 pre-review / post-review verification rules.

You are the coordinator (main session).

## Invocation modes & precedence

Precedence: **explicit flag wins** (`--audit`, `--auto`, `resume`); otherwise apply the first matching scope row.

| Prompt / flag | Mode | Handoff |
|---|---|---|
| `--audit`, *"just audit"*, *"review only"* | `audit` | Write `AUDIT.md`, present it (including integration worktree/branch cleanup or reuse command), and stop. |
| `"run <IDs> from <AUDIT.md>"` (or resuming a saved audit/session) | `resume` | Re-check Run Card against the **user's source ref** (below); enter/continue Phase 2 on chosen IDs. |
| Narrow scope (1 script, 1 file, 1 function, 1 query) **or** `--auto` / *"end to end"* | `auto` | Write compact `AUDIT.md`, then enter Phase 2 without pausing — pause via `ask_user` ONLY for: dirty checkout, non-local/side-effecting target, breaking public/API/schema contract, unbacked limit/timeout value, or ambiguous failure policy. |
| Broad scope (backend, service, module, *"every SQL query"*, whole repo) | `gated` (default) | Write `AUDIT.md`, pause for user choice (*Run recommended top lanes*, *Pick specific IDs*, or *Stop at audit*), then run Phase 2 end-to-end. |

Optional flags: `--audit`, `--auto`, `--lanes <1-4>`, `--base <ref>` (chain sweeps off an existing branch, e.g. `--base tiger/<session>`), `--model-worker <p/id:t>`, `--model-researcher <p/id:t>`, `--model-reviewer <p/id:t>`, `--model-reviewer-alt <p/id:t>`, `--model-simplifier <p/id:t>`. Omit `--model-*` to use configured defaults; ensure `deckhand.reviewer` uses a different model/provider from the author (report explicitly if only one provider is configured).

## Three-tier execution scale

Scale ceremony to target size instead of forcing one heavy path on every prompt:

| Tier | When | Phase 1 | Phase 2 |
|---|---|---|---|
| **Tight** | 1 narrow file, script, function, or single query (1 lane) | Coordinator audits inline in 1 worktree; writes compact `AUDIT.md` (no `STATE.md`). | Coordinator implements inline in the same worktree, verifies, and runs reviewers **per the Risk Class table** (1, or 2 if consequential). |
| **Standard** | Focused module, endpoint group, or small service | Coordinator audits inside the integration worktree; writes `AUDIT.md` + `STATE.md`. | 1–4 disjoint parallel worker lanes → cross-provider review → serial verification. |
| **Wide** | Large backend (30+ files) or *"every SQL query"* | Coordinator inventories target (`rg`) and dispatches up to **4 read-only scouts** (below) until **every inventoried file/site is classified**. | Same as Standard (up to 4 disjoint lanes; ask before >4 concurrent workers). |

**Wide-tier scout brief:** launch `deckhand.worker` with `cwd: <integration worktree>` and explicit read-only instruction (*"Read-only scout: do not edit files or run mutating commands. Inspect `<subdir/pattern>` using `<active lens/calibration>`, classify EVERY file/site as hotspot/hazard, near-floor, cold, or clean, and return rows in `<AUDIT.md table columns>`."*).

## Harness adaptations

These skills export across harnesses (pi, Claude Code, Codex, Antigravity, Copilot):

- **Pi:** if `subagent` is not listed, call `subagents_enable({})` once first. Use `deckhand.worker`, `deckhand.researcher`, `deckhand.reviewer`, `deckhand.simplifier` (see skills `delegate`, `adversarial-review`, `simplify`, `worktree-discipline`).
- **No `ask_user` tool:** print the exact options in plain text and end the turn to wait for the user's reply.
- **No `subagent` tool:** run lanes sequentially inline and perform adversarial review as a separate fresh-context pass (or ask the user).
- **Outside-repo writes blocked (sandboxed harness):** store session artifacts in `$TMPDIR/sweep/<session>` (warn the user it is volatile) and ask before creating sibling worktrees.

## Step 0: Ground & Run Card (required before Phase 1 or `resume`)

Execute in strict order so nothing mutates an unconfirmed target:

1. **Confirm target & side-effect safety FIRST (before bootstrap, setup, or execution):**
   - Inspect config/env variable names (never print secret values!) and scripts to verify what database, host, storage bucket, or external API any setup, migration, seed, test, or repeated benchmark touches.
   - **"Confirmed local"** means the effective host is loopback (`127.0.0.1`/`localhost`), a Unix socket, or a local disposable container (name the variable checked, never its secret value).
   - Anything pointing at a shared, staging, or production DB/host — OR any script/endpoint execution with external side effects (emails, paid third-party APIs, object storage, writes outside the worktree) — requires dry-run/local stubs or explicit approval via `ask_user`; otherwise stay static-only and label findings `"static, unverified at scale"`.
2. **Resolve repo & workspace:**
   - **Git repo:**
     - `repo = $(git rev-parse --show-toplevel)`. Record any target subpath separately (never nest worktrees inside a monorepo).
     - `source_ref = < --base ref or current branch/HEAD >`, `base = $(git rev-parse "$source_ref")`. Record default branch and `git status --porcelain`.
     - If the checkout is dirty, ask whether to commit first, audit clean `HEAD`, or include uncommitted edits (including untracked files) in the integration worktree — if including them, apply and `git add -A && git commit -m "baseline: include uncommitted edits"` inside the integration worktree, and record **that** SHA as the Run Card `base` (so every lane inherits them and review diffs exclude the user's unfinished edits).
     - `session = <skill>-<yyyymmdd>-<slug>` (append `-2`, `-3`, ... if that branch or directory already exists).
     - `session_dir = <repo parent>/.sweep/<session>` (or `$TMPDIR/sweep/<session>` with volatility warning if outside-repo writes are blocked).
     - `worktrees_dir = <repo parent>/<repo name>-worktrees`; create and bootstrap the integration worktree `<worktrees_dir>/<session>` on `<prefix>/<session>` (`perf/` or `tiger/`) now (running only confirmed-safe local setup) so Phase 1 baseline and Phase 2 share the exact same tree without dirtying main checkout. Never pop, drop, or clear git stashes, or push/merge to `main`.
   - **Non-git standalone script/folder:**
     - Durable `session_dir = ~/.sweep/<session>` (or `$TMPDIR/sweep/<session>` with volatility warning if sandboxed). Copy target into `<session_dir>/baseline/` and `<session_dir>/work/`, then `git init && git add -A && git commit -m "baseline"` inside `work/` so normal diffs and reviews work unchanged. On user go-ahead after Phase 2, copy back **only** files in `git -C work diff --name-only baseline..HEAD` (never `.git`) and only after verifying each original still matches `baseline/`.
3. **Establish baseline commands & known failures:**
   - Run the repo's relevant build, lint, type, and test commands inside the integration worktree.
   - Record any **pre-existing failing or flaky test IDs** in the Run Card. Throughout Phase 2, the gate is **zero new failures relative to that known-failing list**, and every modified or deleted pre-existing test must be explicitly listed and justified.
4. **Record the Run Card** at the top of `<session_dir>/AUDIT.md` (and `STATE.md` for Standard/Wide):
   - Repo root, target subpath, `source_ref`, base SHA, default branch, dirty status, integration worktree & branch, active harness capabilities.
   - Confirmed DB/host/side-effect target (naming env var checked, or `"none / static-only"`).
   - Exact setup/bootstrap, build, lint, type, test, static-analyzer, and benchmark commands + pre-existing known-failing test IDs.
5. **On `resume`:** compare the Run Card's `base SHA` against the **user's `source_ref`** (NOT the integration branch's HEAD, which holds this session's commits!); if `source_ref` moved, re-verify chosen IDs and re-run baseline before editing. If `STATE.md` already tracks an in-progress Phase 2 (e.g. after compaction), resume from its last completed step instead of recreating branches.

## Local knowledge lookup order

Before launching external research or inventing a pattern:

1. **Target repo first:** ADRs, `docs/`, prior benchmarks, existing conventions, test harness.
2. **Local knowledge store (if configured in `AGENTS.md`):** check the configured index/playbooks and `libsearch` CLI first when available on this machine.
3. **External library docs (`ctx7`):** `npx ctx7@latest library <name> "<q>"` → `docs <id> "<q>"` when the fix depends on framework/DB/SDK options.
4. **External research (`deckhand.researcher`):** launch ONLY when a chosen lane needs an architectural redesign not settled by steps 1–3. Save notes to `<session_dir>/research/<lane-id>.md`.

## Phase 2 execution protocol

For **Tight** tier (1 lane), run steps 1–2 inline inside the integration worktree (tracking status in `AUDIT.md`, no `STATE.md`), then run step 3 (review per the Risk Class table) and step 4 (verify).

### 1. Cut disjoint lanes (1–4)

- Group selected IDs into 1–4 **pairwise-disjoint** lanes (disjoint owned files/modules).
- **Shared-resource isolation:**
  - Schema migrations and lockfiles are **single-owner resources** (assign all migrations to one lane, or run sequentially).
  - If tests touch a local DB or bind fixed ports, bootstrap each lane worktree with an **isolated DB name & port suffix** in its env, OR serialize DB/port-touching test runs so parallel lanes never collide on fixtures or ports.
- For Standard/Wide multi-lane runs, create per-lane worktrees from `<prefix>/<session>`'s head:
  `<worktrees_dir>/<session>-<lane-id>` on `<prefix>/<session>-<lane-id>` (bootstrapped with Run Card setup).
- **Completion:** `STATE.md` (or `AUDIT.md` for Tight) lists every lane, its IDs, branch, worktree, owned paths, and shared-resource isolation, with zero path overlaps.

### 2. Optional research + parallel workers

- Launch needed `deckhand.researcher` calls in parallel first and wait for notes.
- Launch one `deckhand.worker` per lane in one turn using the skill's `LANE_BRIEF.md` (`async: true`, `cwd: <lane worktree>`). Tell the user in one line per lane what is running (lane ID, scope, branch).
- **Coordinator runs the skill's Pre-Review checks** on every worker report before launching reviewers: verify `git log`, `git diff --name-only` against owned paths, pre-existing test modifications, exact check commands/results, and the skill's pre-review proof rules. Return incomplete reports to the same worker via `resume`.
- **Completion:** Every lane is `candidate <SHA>` with verified pre-review checks, or `no-candidate` with concrete evidence.

### 3. Adversarial review (risk-scaled, 2-round cap → `simplifier`)

Choose review depth per lane by substantive risk (never file count — applies to Tight, Standard, and Wide alike):

| Risk class | Reviewers |
|---|---|
| **Isolated non-trivial change** (single script, local refactor, simple query rewrite, localized bounds/error fix) | **1** fresh-context read-only `deckhand.reviewer` on a different model/provider from the author. |
| **Consequential change** (SQL semantics/locks/migrations, schema/index write-amp, concurrency/async state, caching/invalidation, auth/security/money/data integrity, public contracts) | **2** independent fresh-context read-only `deckhand.reviewer` calls launched in parallel with **distinct angles**, neither seeing the other's findings. |

Launch reviewers across all candidates in parallel using the skill's `REVIEW_BRIEF.md` (passing any active lens or calibration profile paths). Verdict vocabulary: `approve | approve-with-fixes | block`.

- **Coordinator verifies every finding** against the code (`confirmed`, `plausible`, or `rejected` with reason).
- **`plausible` P0/P1 findings** must be settled with a deterministic test or escalated in `REPORT.md` — never silently dropped.
- Send confirmed findings back to the **original worker** (`resume`).
- **Round 2** covers only the fix diff and still-open findings.
- **Hard exit & Simplifier rule:** Never run a round-3 patch loop and never merge an unreviewed fix. If **any** confirmed P0/P1 remains open after round 2 — or structural/recurring issues fail to converge, or a lane adds >300 net lines that feel layered — launch `deckhand.simplifier` (skill `simplify`) against the original goal, full diff, and review history. Present its simplification/pivot proposal to the user (or drop the lane and escalate) rather than silently layering another patch.
- **Completion:** Every candidate lane is `reviewed` (clean SHA) or `dropped` with reason in `STATE.md` (or `AUDIT.md` for Tight).

### 4. Integrate & run Post-Review verification serially

- For multi-lane runs: save `<prefix>/<session>`'s pre-merge SHA and merge `reviewed` lanes (`git merge --no-ff`). On a merge conflict, **park** the lower-priority lane cleanly (do not hand-resolve post-review without re-review).
- Run the Run Card's full build, lint, type, and test suite (verifying **zero new failures** relative to the Run Card's known-failing list) **plus the skill's Post-Review verification rules** serially on the integration branch.
- If a lane fails verification or hitchhikes, reset to pre-merge SHA, drop ONLY the offending lane(s), re-merge the winners, and re-verify once.
- Remove temporary per-lane worktrees (`git worktree remove`) while leaving lane branches intact for inspection; keep the integration worktree clean on `<prefix>/<session>`.
- **Completion:** Integration branch passes all verification rules cleanly; `git worktree list` shows only the integration worktree for this session; every background process started by the coordinator is stopped.

### 5. Report (`REPORT.md`)

Write `<session_dir>/REPORT.md` containing:
- Run Card summary (target, mode, tier, `source_ref`, base SHA, integration branch & worktree, DB/host target).
- Headline before vs. after metrics (`speed-sweep`) or hazards hardened by severity (`tiger-sweep`).
- Table of **kept lanes** (ID, SHA, scope, verification evidence, reviewer model(s) & verdicts, any justified edits to pre-existing tests).
- Table of **dropped / parked / `no-candidate` / deferred items** with reasons and branch names.
- Open risks, unsettled `plausible` items, leftover P2 notes, and exact merge/cleanup commands (or safe non-git copy-back command listing only modified files after verifying `baseline/` matches).

Report the outcome concisely to the user with a clickable link to `REPORT.md`. Merge, push, or overwrite non-git originals only after explicit user go-ahead.
