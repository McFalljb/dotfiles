---
name: gpt-worker
description: Second-opinion helper on GPT-6 Astra (xhigh thinking) via pi on the openai-codex provider (Codex credits) — parallel research, independent investigation, and double-checking findings, diagnoses or analyses from other workers. Not the primary implementer (that is opus-worker). Use freely when a second independent look would help, or when the user asks for GPT/astra/pi help.
---

# GPT-6 Astra researcher / double-checker (via pi)

Runs a research, investigation or double-check task in a separate `pi` process using `openai-codex/gpt-6-astra` at `xhigh` thinking. It is slow, so always run it in the background. You stay the orchestrator: brief it, verify its output, and relay results.

## Steps

0. **Role.** Typical uses: independently re-derive a worker's conclusion from the raw data, red-team a diagnosis or research result, explore an alternative hypothesis in parallel, or check numbers. Give it the claim to test, not the answer you hope for. It may prototype code in a worktree to test an idea, but production fixes go to `opus-worker`.
1. **Isolate.** For code changes, create a git worktree on a new branch from the right base (`git worktree add -b <branch> <path> <base>`). Never point the worker at a main checkout with the user's uncommitted edits. Investigations that don't change code can run read-only in the repo.
2. **Write a complete brief** to `<scratchpad>/gpt-worker-<slug>/brief.md`:
   - Goal and success criteria (what "done" means, verifiably).
   - Known context: file paths, relevant commits, prior findings, data locations.
   - Binding constraints: work only in `<worktree path>`; commit locally only, with no push, merge or PR; no deploys, no ssh to production hosts unless explicitly allowed and scoped; never read or print `.env`, keys or secrets; follow the repo's AGENTS.md (tests at the highest practical boundary, narrowest test target during dev, `cargo xtask test` once at the end).
   - Deliverable: write `<scratchpad>/gpt-worker-<slug>/REPORT.md` with what changed, the exact commit SHA(s), the exact commands run with pass/fail results, and open risks.
   - Stop and report on blockers or ambiguity rather than guessing.
3. **Run in the background** (Bash `run_in_background: true`):
   ```bash
   cd <worktree> && pi -p --provider openai-codex --model gpt-6-astra --thinking xhigh \
     --name gpt-worker-<slug> --exclude-tools ask_user \
     @<scratchpad>/gpt-worker-<slug>/brief.md \
     "Carry out the task in the attached brief. Write REPORT.md as specified when done." \
     > <scratchpad>/gpt-worker-<slug>/run.log 2>&1 < /dev/null
   ```
   Independent tasks can run in parallel, each in its own worktree.
4. **When it finishes,** read REPORT.md (and run.log if the report is missing). Check the worktree (`git -C <worktree> log --oneline <base>..`, `git diff --stat`) and confirm the claimed commit and tests are real. Rerun the narrowest relevant test if anything looks off. Relay the outcome to the user: commit, what it does, test evidence, and risks. Merging and deploying stay with the user/main session.
5. **Follow-ups:** continue the same session with
   `pi -p --provider openai-codex --model gpt-6-astra --thinking xhigh --session gpt-worker-<slug> "<follow-up>"`
   (or start fresh with the previous REPORT.md attached).

## Notes
- If it fails with an auth error, tell the user to run `! pi auth check --provider openai-codex`. Never print credentials.
- Keep the user posted briefly while it runs; don't poll in a tight loop, since background Bash notifies on completion.
- Headless runs must exclude `ask_user` and take stdin from `/dev/null`; otherwise GPT can block forever waiting for an answer. If a run shows no output and no CPU or network for 15+ minutes, kill it and rerun.
