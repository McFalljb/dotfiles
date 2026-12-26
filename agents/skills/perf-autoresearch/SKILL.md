---
name: perf-autoresearch
description: "Unattended single-lane engine perf loop on pi-autoresearch v2 - one sketched hypothesis per experiment, gated on the look and the worst frame."
version: 2
created_by: user
status: archived
locked: false
pinned: false
usage_count: 0
last_used_ts: 0
evidence: ""
disable-model-invocation: true
---

# perf-autoresearch

Sets up a pi-autoresearch session that optimizes one repo against one perf target, starts it, and closes it out. The
loop itself runs from the session's `.auto/prompt.md`, which this skill installs: after setup, that file is the
playbook and this one is done until Finish.

Settings come from the invocation: `repo`, `platform`, `quality`, `conditions`, `output`, `iterations` (default 8),
`max_hours` (default 4), `profile`, and optional per-role model overrides (`--model-worker`, `--model-researcher`,
`--model-reviewer`, `--model-reviewer-alt`, `--model-look-reviewer`, `--model-simplifier`; defaults live in
[`../../shared/perf/models.json`](../../shared/perf/models.json)). Full schema:
[`../../shared/perf/TARGET.md`](../../shared/perf/TARGET.md). A setting left out takes its default; `repo` is required.

## Setup

1. **Make the session's worktree.** `session` is `ar-<yyyymmdd>-<quality>` in lower case. Create
   `<repo parent>/<repo name>-worktrees/<session>` on a new branch `perf/<session>` from the repo's main, the way the
   repo's `AGENTS.md` says worktrees are made. Completion: `git -C <worktree> status` is clean on `perf/<session>`.
2. **Install the session.** Run
   `install.sh --profile <profile> --repo <repo> --worktree <worktree> --session <session> [the settings given] --pi-cwd <the directory this pi session runs in>`
   (beside this file). A refused setting is the user's to change: report it and stop. Completion: it prints
   `installed:` and the two placeholders left in `.auto/prompt.md`.
3. **Finish the playbook.** In `<worktree>/.auto/prompt.md` write `{{bench_name}}` (what the bench flies and
   measures, from the profile's bench command) and `{{files_in_scope}}` (the source directories a perf change may
   touch, each with one line on what it holds, read from the repo's architecture docs). Completion:
   `grep -c '{{' .auto/prompt.md` prints 0.
4. **Prove the instrument.** In the worktree, with `<shared>` the path `jq -r .shared .auto/target.json` prints:
   - `<shared>/bin/perf_quiet.sh .auto/target.json` prints `quiet`. If it does not, say what is running and ask
     the user to clear it: the user is still here, and the loop cannot ask later.
   - `jq -r .visual.capture_cmd .auto/target.json` is a command that runs: capture one view with it. A profile whose
     adapter is still a placeholder has no look gate, and the loop would keep nothing: stop and tell the user.
   - Fire each hook once with a mock payload (skill `autoresearch-hooks`, step 5): the before-hook prints the Start
     steer; both exit 0.
   Completion: all three hold.
5. **Commit and hand over.** Commit `.auto/` on `perf/<session>`. Tell the user the session, its target line and
   its budget, and that typing `/autoresearch go` starts it (a redirected working directory activates only on the
   user's command). Completion: the commit exists and the user has the command.

## The loop

`/autoresearch go` loads `.auto/prompt.md` and fires the before-hook, whose Start steer calls for `init_experiment`
and the baseline run. From there the playbook, the hooks' steers and the gates run it until the budget is spent.
Dashboard: `/autoresearch dashboard`. Pause: Esc; resume: `/autoresearch resume`.

## Finish

When the loop has ended (budget, instrument down, or the user stopped it):

1. Read `.auto/REPORT.md` and `.auto/ATTENTION.md` with the user; walk every open entry, look changes first with
   their before and after captures. Completion: each entry is answered or left open by the user's choice.
2. For each kept run the user rejects: `git revert <sha>` on `perf/<session>`. Completion: the branch holds only
   what the user accepts.
3. From a clean tree, run `/autoresearch finalize`. Group so that each look-changing or vendor-changing keep has its
   own branch where its files allow; groups may not share a file, so keeps in one file form one branch. Completion:
   the finalize script's summary lists the branches and its union check passed.
4. Report the branches, the baseline and best score with every part, and the cleanup commands. Merging is the user's
   call, through the repo's own gate.

## How pi-autoresearch v2 behaves here

What the scripts and playbook are built around; reach for it when a run does something unexpected.

- **A keep is decided on the score alone and committed before any hook runs.** So every veto is in `measure.sh`
  (refuses to measure) or `checks.sh` (fails the run); hooks steer and log.
- **`maxIterations` counts every logged run in a segment**, the baseline, crashes and failed checks included, and a
  new `init_experiment` starts the count again. `install.sh` sets it to iterations + 1, and `measure.sh` counts
  across segments and the clock itself.
- **A run that exits 0 with no `METRIC score=` line is not logged and the tree is left alone.** That is how an
  unusable measurement (`MEASUREMENT_INVALID`) costs nothing but time.
- **A strict `<` on a noisy float would bank noise**, and `keep_on_tie` would never fire. The score's deadband
  reports a no-gain run as exactly the best (a tie, when it removes code) or just above it (when it adds code).
- **The agent sees the last 10 lines of `measure.sh`** and the last 80 of a failing `checks.sh`; the digest is
  ordered for that.
- **`TIMING` spans are read from `measure.sh` only** (`preflight`, `lock_wait`, `quiet_wait`, `build`, `bench`,
  `score`); `checks` is timed as one span by the tool.
- **Compaction rebuilds context from `prompt.md`, `ideas.md`, the last 50 runs and Kept Milestones** (each kept
  run's `asi.finding`). `prev_learning` lands in `asi.learning`, which that summary omits: the before-hook reprints
  the last three.
- **The loop stops by itself** at `maxIterations`, after more than 20 discards or crashes in a row, and at 200
  auto-resumed turns.
- **Config lives where pi runs** (`<pi cwd>/.auto/config.json`); everything else lives in the worktree's `.auto/`,
  which is committed after every run and left out of finalized branches.
