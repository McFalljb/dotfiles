---
name: plan
description: "Evidence-first planning skill that runs parallel codebase audit, local Obsidian/libsearch lookup, and external primary research (when needed) to produce an orchestration-ready wave/lane plan with disjoint file ownership and exact narrow test filters."
version: 3
created_by: agent
status: active
locked: false
pinned: false
usage_count: 0
last_used_ts: 0
evidence: ""
---

# Evidence-First Orchestration Plan (`/skill:plan`)

Use this skill to design any non-trivial feature, subsystem, refactor, or multi-PR effort so the plan is grounded in actual repo code, local vault knowledge, and primary docs — never guessed from memory — and feeds directly into `/skill:execute-plan`.

1. **Clarify before fanning out:** Restate the goal, target repo(s), and non-negotiable constraints. If product intent, scope boundaries, or major tradeoffs are ambiguous, ask 2–3 concise questions (via `ask_user` if blocking) and wait for answers before drafting.
2. **Run mandatory parallel read-only discovery (all in one turn):**
   - **Codebase audit:** Map exact files, state owners, callers, ADRs/docs, existing tests, and the **exact narrow test filter commands** (single file / test name / package) for the affected area.
   - **Local knowledge lookup:** Run `libsearch search "<2 to 5 key words>"` for each main topic, then the `libsearch read` command under what fits.
   - **External primary research (only when external APIs, libraries, protocols, or prior art apply):** Run `deckhand.researcher` or `npx ctx7@latest` for current versions, specs, and benchmarks with dates/URLs.
   - *(Choose frontier vs. fast/low-cost models by depth vs. breadth — never force fast/flash models on deep architectural or subtle research.)*
3. **Verify assumptions against the real tree:** Confirm every file path, symbol, ADR, and test command referenced by scouts exists (`rg` / `read_file`) before writing the plan. Never invent APIs, engine flags, or unbuilt features.
4. **Write the orchestration-ready plan** (to `docs/plans/<slug>.md` or the user-specified path) containing:
   - **Goal, invariants & non-goals** (what must hold; what is explicitly out of scope).
   - **Verified findings & citations** (codebase paths/ADRs, vault playbooks/books, external doc versions).
   - **Ordered waves & disjoint lanes:** Group work into sequential waves where parallel lanes have **pairwise-disjoint owned files** (no two concurrent workers edit the same file). Every lane specifies:
     - Goal & owned file paths
     - Observable contract / invariant to prove first (spec-before-test)
     - **Exact narrow test filter command** (explicitly forbidding full repo test suites)
     - Recommended model tier (frontier default for hard engineering) and review depth (diff read / 1 reviewer / 2 independent narrow-lens reviewers)
   - **Open decisions & tradeoffs** requiring user sign-off before execution.
5. **Optional pre-execution adversarial check (for large or high-risk plans):** Launch one fresh-context read-only `deckhand.reviewer` against the draft plan + live repo to catch missed callers, ADR conflicts, or over-engineering before writing code; resolve confirmed findings in the plan.
6. **Present & stop:** Show the plan via `desk_show`, summarize the wave count, riskiest seams, and open decisions in 5–8 lines, and wait for user approval before running `/skill:execute-plan`.

## Error Recovery
- If discovery reveals a prerequisite bug, missing engine capability, or conflicting ADR, surface it as an explicit Wave 0 or open decision instead of hiding it inside a feature lane.
- If a scout or `ctx7`/web lookup fails or hits a paywall/anti-bot block, record the exact gap under "Unverified / Risks" and ask the user before proceeding on assumptions.
- If a plan grows tangled or touches too many coupled owners, run a quick read-only `deckhand.simplifier` check on the plan before presenting it.
