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
- **Scope tests to the change:** Run targeted lint, type, and unit checks covering only the files and contracts you touched — not full test suites — and don't rerun wide suites after every fix round. Leave full suites to CI / the merge gate unless the change is cross-cutting (shared core, build/test infra, or wire/protocol contracts), and state plainly what you left for CI.
- **Invariants in code first:** Encode data-structure and state-machine invariants as O(1) write-site assertions or a `check()` verifier run automatically by tests and simulations.
- **Contracts over internals, spec first:** State the contract or invariant from requirements/docs *before* reading implementation internals, and test observable public boundaries so behavior-preserving refactors stay green. Prove each new check goes red on the bug or kills a deliberate mutant, and pair `always` safety checks with `sometimes` reachability so branches, refusals, and recovery paths actually run.
- **High-signal, low-footprint oracles:** Prefer general properties (round-trip, idempotence, refusal-preserves-state, reference twin, metamorphic relations) over duplicate example cases. Shrink failing sequences to minimal steps before pinning, delete proven-overlapping tests on the same tier/platform in the same change, and never weaken bounds or quarantine failures — track suite size, runtime, and faults caught as trends, not rigid coverage quotas.
- **Deep verification playbook:** When the problem warrants it — pure math/bit-packing/policies (tiny SMT proof or small-domain sweep), tricky stateful lifecycles (compiled small-scope exhaustive search of 2–3 objects or stateful PBT), concurrency/protocols (tiny single-aspect, CI-bound Quint/TLA+ trace replay or validation — no unbound write-once specs), or shrinking a bloated suite — read `~/workspace/Notes/Library/Software/Systems-and-Engineering/sources/modern-verification-handbook.md`.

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
