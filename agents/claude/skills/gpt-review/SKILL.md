---
name: gpt-review
description: Adversarial code review from GPT-6.1 Sol (high thinking) via pi on the openai-codex provider (Codex credits). Use freely, without asking, on any fix before deploy or merge and on any non-trivial diff; also when the user asks for a GPT/astra/pi review.
---

# GPT-6.1 Sol reviewer (via pi)

Runs a read-only review in a separate `pi` process using `openai-codex/gpt-6.1-sol` at `high` thinking. It is slow (minutes), so always run it in the background and keep working.

## Steps

1. **Pin the target.** Resolve exactly what gets reviewed: repo path (prefer the worktree the change lives in), base and head (`git merge-base origin/main HEAD`, commit SHA, or file list). Note the head SHA so the result is tied to a commit.
2. **Write a brief** to `<scratchpad>/gpt-review-<slug>/brief.md` with:
   - Goal of the change and the requirement it serves (one paragraph).
   - Exact review scope: `cd <repo> && git diff <base>..<head>` (or file paths), plus related files worth reading.
   - Stance: adversarial. Try to break the change; assume it is wrong until shown otherwise.
   - What to look for: correctness bugs, edge cases, concurrency/state issues, financial/ledger safety, missing or weak tests per the repo's AGENTS.md, simplification. Not style nits.
   - Rules: **read-only**. Do not edit, write, commit, push, run deploys, ssh to hosts, or touch `.env`/secrets. Running read-only commands (git, rg/fff, cargo check/test in the given worktree) is fine.
   - Output format: findings ranked most severe first. For each: `file:line`, one-sentence defect, a concrete failure scenario, and confidence (high/medium/low). End with a verdict line: `VERDICT: approve | approve-with-fixes | block`. If nothing real is found, say so; do not pad.
3. **Run in the background** (Bash `run_in_background: true`, from the repo dir):
   ```bash
   cd <repo> && pi -p --provider openai-codex --model gpt-6.1-sol --thinking high \
     --no-session --exclude-tools edit,write,ask_user \
     @<scratchpad>/gpt-review-<slug>/brief.md \
     "Perform the review described in the attached brief." \
     > <scratchpad>/gpt-review-<slug>/review.md 2>&1 < /dev/null
   ```
   Several independent reviews (different scopes or angles) can run in parallel.
4. **When it finishes,** read `review.md` and **verify each finding yourself** against the code before relaying it. Mark each as confirmed, plausible, or rejected (with a reason). Report to the user: the reviewed SHA, the verdict, and the confirmed findings. Don't apply fixes unless the user asks.

## Notes
- `pi` loads the repo's `AGENTS.md`/`CLAUDE.md` automatically, so project rules apply.
- If the run fails with an auth error, tell the user to run `! pi auth check --provider openai-codex`. Never print credentials.
- To ask a follow-up, run another `pi -p` with the previous `review.md` attached (`@review.md`) and the question.
- Headless runs must exclude `ask_user` and take stdin from `/dev/null`; otherwise GPT can block forever waiting for an answer (seen 2026-10-07: four runs hung at 0% CPU with no network). If a run shows no output and no CPU or network for 15+ minutes, kill it and rerun.
