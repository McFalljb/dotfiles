---
name: execute-plan
description: "Execute an approved wave/lane plan autonomously across isolated git worktrees with targeted tests, risk-scaled adversarial review (2-round cap + simplifier), async CI watching, and resumable STATE.md tracking."
version: 2
created_by: agent
status: active
locked: false
pinned: false
usage_count: 0
last_used_ts: 0
evidence: ""
---

# Autonomous Wave & PR Plan Executor (`/skill:execute-plan`)

Use this skill to drive an approved plan (from `/skill:plan` or an existing plan doc) through implementation, verification, review, and PR/CI checks cleanly across compactions and restarts.

1. **Load plan & resume state:** Read the approved plan and check for an existing `STATE.md` (or plan status table) plus `git worktree list` to verify what is already merged, in-flight, or pending. Do not repeat completed waves.
2. **Confirm merge authority & scope:** Verify whether the user explicitly authorized pushing/opening PRs or merging for this run. Never merge or push to `main` without passing checks and explicit go-ahead for that change.
3. **Execute wave by wave (disjoint parallel lanes):**
   - For each lane in the current wave, create an isolated worktree at `<parent>/<repo>-worktrees/<slug>` off latest `origin/main` (one writer per worktree).
   - Brief each `deckhand.worker` (frontier model by default for complex engineering; fast/low-cost only for truly mechanical/bounded slices) with: exact goal, owned paths, invariants/contracts to prove first, and the **exact narrow test filter command** (explicitly forbidding full repo/integration/scene sweeps).
   - Launch independent lanes in parallel (`async: true`); record run IDs, worktrees, and branches in `STATE.md`.
4. **Verify worker output & run risk-scaled review:**
   - Inspect `git -C <wt> log --oneline origin/main..` and `git -C <wt> diff --stat origin/main..` plus verify the worker actually ran its targeted checks with exit 0.
   - Scale review to real risk: routine/reversible → parent diff read; non-trivial → 1 cross-provider `deckhand.reviewer`; consequential → 2 independent read-only reviewers with distinct lenses (narrow-lens fast/low-cost reviewers allowed alongside frontier).
   - Verify every finding yourself; send confirmed fixes back to the **original worker** (`subagent({ action: "resume", ... })`, running only tests covering the fix).
   - Cap review fixes at **2 rounds**; if round 2 still surfaces multiple/structural issues or patches aren't converging, invoke `deckhand.simplifier` before adding another patch and escalate the pivot to the user.
5. **Open PR & watch CI asynchronously (`pr-ci-ship`):**
   - Push the branch, open the PR, and watch CI via `bash_bg` (`~/Deckhand/bin/dh-ci <pr>` or `gh pr checks <pr> --watch --fail-fast`) — never `sleep` or poll `gh pr` in a loop.
   - Triage red CI via `gh run view <id> --log-failed` and route real fixes to the original worker.
6. **Checkpoint & gate:** Update `STATE.md` / plan progress after each wave. Report PR links, head SHAs, test/CI evidence, and any open risks to the user; ask for merge go-ahead (if not pre-authorized), and clean up only your own merged worktrees/branches per `worktree-discipline`.

## Error Recovery
- If a subagent launch fails or hits model quota, report the exact error and current `STATE.md` immediately — never silently fall back to another model or silently drop a lane.
- If a worker modifies files outside its owned paths or hits a merge conflict with another lane, pause the wave, inspect the overlap, and re-serialize cleanly instead of forcing merges.
- If compaction or a server restart interrupts a wave, re-read `STATE.md`, check `git worktree list` and `gh pr list`, and resume from the exact unfinished step without duplicating work.
