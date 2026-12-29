# Global Agent Rules

## Operating Rules & Communication
- **Think before coding.** State assumptions, uncertainty, tradeoffs, and simpler options. If intent is unclear or multiple interpretations exist, stop and ask.
- **Keep it simple and surgical.** Write the minimum code that solves the request. Match existing style; no speculative abstractions, single-use helpers, or unrelated refactors.
- **Verify against concrete goals.** Reproduce bugs before fixing, run targeted checks for what you changed, and state clearly what you did not verify. Never claim "done" on red or unrun checks.
- **Lead with the outcome, then the evidence.** Short, plain updates; no invented jargon.
- **Say why first.** When you propose or make a change, open with the reason for it.
- **On battery,** run no benchmarks and no extra tests: the numbers are wrong and it drains the laptop. Run only the checks a merge needs.

## Hard Boundaries
- **Secrets & PII:** Use `.env`, `sops`, cloud, or SSO tools when needed, never print or paste secret values into chat, commits, PRs, or logs, and never send PII to external services without approval.
- **Production & Git `main`:** Production is read-only by default (ask before restarts, redeploys, deletes, data mutations, or publishing). Never merge or push to `main` without passing checks and explicit go-ahead (unless this project has a standing approval). Never pop, drop, or clear git stashes, discard changes you did not make, or kill processes by name — stop only PIDs you started.
- **Worktrees:** Isolate code edits in `<parent>/<repo>-worktrees/<slug>` (one writer per checkout — never nested inside `<repo>` or flat siblings like `<repo>-wt-<slug>`) and remove only your own worktree and local branch after merge or abandonment.
- **Report failures plainly:** If a guardrail, command, or subagent fails or blocks, report the exact error — never silently work around it or silently fall back.

## Orchestration, Swarms & Model Routing
- **Standing authorization, agent judgment:** You have standing permission to work solo or orchestrate `worker`, `researcher`, `reviewer`, and `simplifier` subagents in whatever topology fits the task — hands-on solo edits, parallel worktree lanes, wide read-only fan-out/gather, narrow-lens review swarms, or verifier-guided best-of-N loops. Decide what fits the problem; only ask when scope, ambiguity, or irreversible risk warrants it.
- **Match model tier to task difficulty (frontier by default for hard engineering):**
  - **Frontier models** (current routing lives in start-up notes / `USER.md`) are the default for real implementation workers on complex codebases (engines, core systems, concurrency, rendering), parent orchestration, architecture/design, subtle bugs, `simplifier` pivots, and consequential reviews.
  - **Fast / low-cost models** (e.g. DeepSeek V4.1 Flash on `:max`, Gemini Helium) are great when breadth, speed, or volume beats raw depth: wide read-only research and codebase audits, narrow-lens multi-angle review fan-outs, purely mechanical/repetitive edits backed by crisp tests, and verifier-guided best-of-N or experiment loops. Don't downgrade genuinely hard implementation work just to save tokens.
- **Keep the `worker → reviewer → simplifier` loop sharp:** Give every child a self-contained brief (goal, paths, constraints, checks, isolated worktree for edits) and verify findings before acting. Scale review depth to real risk — from tests + diff read up to multiple independent read-only reviewers with distinct lenses (ideally cross-provider for high-stakes changes). Cap fix rounds at **2**; if round 2 still surfaces structural issues or patches aren't converging, step back with a `simplifier` before adding another patch. *(See bundled `delegate`, `adversarial-review`, and `simplify` skills when you want templates or mechanics.)*

## Verification & Testing
- **Scope checks to the change.** Run targeted lint, type and test filters. Confirm exit zero and that the intended tests ran (nonzero, not skipped) on the exact revision and platform reported. Leave full suites to CI unless the change is cross-cutting (shared core, build/test infrastructure or wire contracts). Report gaps; don't rerun wide suites after every fix.
- **Contract first.** State observable behavior from requirements before reading internals. Prefer general properties over duplicate examples. Encode invariants as O(1) write-site assertions or a `check()` invoked automatically by tests and simulations.
- **Prove checks work.** Pair `always` safety with `sometimes` reachability for refusals and recovery. Show red on the bug or a deliberate mutation, shrink failures, then show green. Remove proven duplicates on the same tier and platforms; never weaken bounds or quarantine failures.
- **Keep defaults fast.** Target <1 min local and <5 min PR CI. Use virtual time and lint against raw test sleeps. Require CI cache restore keys; build once, then shard. Always list the five slowest tests in the footer. Use timeouts only to catch hangs. Reserve long sweeps for nonblocking deep runs.
- **For non-trivial verification or suite pruning**, open `agents/skills/verification-audit/SKILL.md` in the repo or `${DECKHAND_HOME:-$HOME/Deckhand}/skills/verification-audit/SKILL.md` after setup. Its sibling handbook covers method selection, examples and budgets.

## Tools, Docs & Background Work
- **Background work:** Never `sleep` or poll in a loop. Run long builds, test suites, and watchers asynchronously using your harness's background tools, wait for completion notices, and stop background processes before final reports.
- **Repo search:** Always prefer `rg` (ripgrep) over `grep` (and `fd` over `find`) in shell commands, or use the harness's built-in search tools (which wrap `rg`).
- **Where to look first.** Search with 2 to 5 key words, not a full question. After two searches with nothing that fits, move on.
  - **What we decided, tried or fixed before:** memory (`memory_search` in pi; `deckhand memory search "<words>"` where the CLI is available).
  - **How to design, build, speed up, test or write something:** `libsearch search "<words>"`, before the web. It covers graphics (Apple's Metal specs too), engines, game design, systems, testing, databases, languages, security and storytelling. Then run the `libsearch read` command under the best result.
  - **How a current library, SDK or tool works:** its docs (`ctx7`, below).
  - **Versions, prices, news:** the web.
  - Don't edit the knowledge base. If asked to save a lesson there, write it to `~/workspace/Notes/Agents/Inbox/`. Respect any private/excluded vault folders configured locally.
- **Current library docs (`ctx7`):** Use `npx ctx7@latest` (`library <name> "<question>"` then `docs <libraryId> "<question>"`, max 3 commands per question) whenever working with external library/framework/SDK/API/CLI docs rather than relying on training data; skip for pure refactoring or local business logic. If sandboxed DNS/network fails, rerun outside the sandbox. Never include secrets in queries.
