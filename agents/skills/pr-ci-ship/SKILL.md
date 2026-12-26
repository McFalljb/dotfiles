---
name: pr-ci-ship
description: "Open PRs, watch GitHub CI asynchronously with bash_bg (zero sleep/polling loops), triage red runs, and clean up worktrees after user merge approval."
version: 2
created_by: agent
status: active
locked: false
pinned: false
usage_count: 0
last_used_ts: 0
evidence: "Deckhand 14-day telemetry showed 236 bash:gh pr polling hits and 185 bash:sleep polling hits (6.3h cumulative)."
---

# PR Creation, Async CI Watch & Merge Gate

Use this skill whenever opening a PR, waiting on GitHub Actions / CI checks, triaging red CI, or cleaning up after merge. Eliminates `sleep` and `gh pr` polling loops.

1. Confirm targeted local checks for the changed files pass and the worktree branch is clean (`git -C <wt> status --short`).
2. Push the feature branch and open (or update) the PR with `gh pr create --fill` or an explicit short summary + test evidence. Never push directly to `main`.
3. Watch CI asynchronously — never run `sleep` or poll `gh pr checks` in a loop:
   - If the repo provides a CI helper (e.g. `~/Deckhand/bin/dh-ci <pr>`), run it in `bash_bg`.
   - Otherwise run `gh pr checks <pr> --watch --fail-fast` in `bash_bg`.
   - End your turn or continue other work; native completion wakes you when CI finishes.
4. When CI finishes red:
   - Inspect only the failing job log (`gh run view <run_id> --log-failed`).
   - Route confirmed fixes back to the original worker via `subagent({ action: "resume", ... })`, running only targeted tests covering the fix before pushing.
   - If a failure is clearly an unrelated flake, rerun failed jobs once (`gh run rerun <run_id> --failed`) and watch again in `bash_bg`.
5. When all required checks are green on the latest commit, report the PR link, head SHA, and check summary to the user and ask for explicit go-ahead before merging.
6. After merge (and only with user approval), clean up your own worktree and local branch per `worktree-discipline`.

## Error Recovery
- If `gh pr checks --watch` exits early because no checks have registered yet, schedule one short `wake_later` (30–60s) and start a single `bash_bg` watch — never spin in a `sleep` loop.
- If `gh` authentication or network fails, stop and report the exact error without working around it.
- If CI fails twice on the same area, step back before pushing another blind patch and check whether a `deckhand.simplifier` pass or local reproduction is needed.
