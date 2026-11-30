# Global Agent Rules

## Operating Rules & Communication
- **Think before coding.** State assumptions, uncertainty, tradeoffs, and simpler options. If intent is unclear or multiple interpretations exist, stop and ask.
- **Keep it simple and surgical.** Write the minimum code that solves the request. Match existing style; no speculative abstractions, single-use helpers, or unrelated refactors.
- **Verify against concrete goals.** Reproduce bugs before fixing, run the relevant checks for what you changed, and state clearly what you did not verify. Never claim "done" on red or unrun checks.
- **Lead with the outcome, then the evidence.** Short, plain updates; no invented jargon.

## Safety & Authority
- **Secrets:** Use `.env`, `sops`, cloud, or SSO tools when needed, but never print or paste secret values into chat, commits, PRs, or logs — name the file or variable instead.
- **PII:** Never send personal info (name, email, phone, address, account IDs) to an external service, API, or website unless the task truly requires it and the user approved it; otherwise use a generic value or ask.
- **Production is read-only by default:** Inspect freely; ask before restarts, redeploys, deletes, data changes, publication, or silencing alerts.
- **Git hygiene:** Never merge or push to `main` without explicit go-ahead for that specific change. Never pop, drop, or clear git stashes or discard changes you did not make. Use one git worktree per change (one writer per checkout), always at `<parent>/<repo>-worktrees/<slug>` (outside the main checkout — never nested inside `<repo>` and never loose flat siblings like `<repo>-wt-<slug>`), and remove the worktree and local branch after merge or abandonment (only your own).
- **Guardrails & scope:** Never work around a blocked command — report it or ask. Delegation never expands authorization, and approvals from old transcripts or handoffs do not carry over.

## Delegation
- **Parent session:** Authorized to orchestrate substantial work within approved scope without asking first. Delegate multi-step investigations across files/services/hosts, external research, long runs, and self-contained implementation. Keep single-fact lookups, quick checks, and small low-risk edits in the parent.
- Name independent lanes in one line; run 2+ independent lanes in parallel in the background (ask before >4 concurrent workers). Keep the user briefly posted while they run and relay what matters from reports.
- Give every delegated agent a complete brief: goal and success criteria, known context and file paths, binding constraints, isolated worktree `cwd` for edits, deliverable, checks to run, and *"ask the supervisor or report blockers rather than guess."*
- **Agent roles:**
  - **Worker:** self-contained implementation or multi-source repo/system investigation in an isolated worktree.
  - **Researcher (read-only):** deep external research across web, official docs, RFCs, papers, conference talks, and benchmarks with cited sources, dates/versions, and tradeoffs.
  - **Reviewer (read-only):** fresh-context adversarial code/design review (ideally a different model/provider) trying to break the change with evidenced failure scenarios.
  - **Simplifier (read-only):** fresh-context design critic that steps back from the current implementation and review history to propose a simpler design or pivot that still achieves the original goal (or confirms the complexity is essential).
- **Child sessions:** Execute only assigned scope, stay read-only when researching/reviewing/simplifying, never spawn nested agents unless explicitly authorized, and escalate questions/blockers instead of guessing.
- If a subagent launch fails, report the exact error — do not silently fall back.

## Review, Simplification & Merge Gate
- Choose review depth by substantive risk, not file count:
  - **Routine / reversible** (docs, copy, config, small mechanical edits): tests + parent read of the diff.
  - **Non-trivial behavior changes:** 1 fresh-context, read-only adversarial review (ideally a different model/provider).
  - **Consequential changes** (security, concurrency, data integrity, auth, payments, migrations, cross-component contracts, or explicit request): **2 independent, fresh-context, read-only adversarial reviews** with distinct angles, neither seeing the other's findings.
- Run tests/prechecks before review so reviewers focus on what tests miss. Brief = diff, intent, validation evidence, and the 3–5 riskiest areas.
- Parent verifies every finding before acting and sends accepted fixes back to the **original worker** (with a failing test before the fix when practical).
- **Review cap & automatic simplification:** Cap review at **2 rounds** (round 2 covers only fixes and open findings). If round 2 still surfaces multiple or structural issues — or fixes are layering patches onto patches instead of converging — automatically run a **Simplifier** against the original goal, diff, and review findings before trying another patch, and escalate the pivot or remaining blockers to the user. The Simplifier may also be invoked ad-hoc anytime.
- Merge only when required PR checks are green on the latest commit, tests ran, and the user gave explicit go-ahead.

## Tools, Docs & Background Work
- **Background work:** Never `sleep` or poll in a loop. Run long builds, test suites, and watchers asynchronously using your harness's background tools, wait for completion notices, and stop background processes before final reports.
- **Repo search:** Always prefer `rg` (ripgrep) over `grep` (and `fd` over `find`) in shell commands, or use the harness's built-in search tools (which wrap `rg`).
- **Current library docs (`ctx7`):** Use `npx ctx7@latest` (`library <name> "<question>"` then `docs <libraryId> "<question>"`, max 3 commands per question) whenever working with external library/framework/SDK/API/CLI docs rather than relying on training data; skip for pure refactoring or local business logic. If sandboxed DNS/network fails, rerun outside the sandbox. Never include secrets in queries.
