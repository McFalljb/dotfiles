---
name: perf-swarm
description: "Unattended multi-lane (1-4 lanes) engine perf orchestration - baseline, 1 to 4 disjoint hotspots in parallel worktrees, parallel review, batched combined re-baseline with per-pass attribution and selective drop, repeat for a set number of rounds."
version: 3
created_by: user
status: active
locked: false
pinned: false
usage_count: 0
last_used_ts: 0
evidence: ""
disable-model-invocation: true
---

# perf-swarm

You are the coordinator: the main session, which alone launches subagents, runs verdicts and integrates. Each
**round** takes 1 to 4 top disjoint hotspots through parallel research, post-research file ownership assignment, build,
CPU/static checks and adversarial review, then merges all accepted lanes into `perf/<session>` and runs **one combined
verdict bench**, using per-pass attribution to keep every winning lane and drop only any lane that regressed or
hitchhiked. `iterations` is the number of rounds. Lanes never touch the GPU: every bench and capture runs in the
coordinator's quiet window under one machine-wide lock.

Settings come from the invocation: `repo`, `platform`, `quality`, `conditions`, `output`, `iterations` (rounds,
default 2), `max_hours` (default 4), optional `target_steady_ms` (stop early once best steady <= `target_steady_ms`),
`profile`, and optional per-role model overrides (`--model-worker`,
`--model-researcher`, `--model-reviewer`, `--model-reviewer-alt`, `--model-look-reviewer`, `--model-simplifier`;
defaults live in [`~/.agents/shared/perf/models.json`](~/.agents/shared/perf/models.json)). Schema:
[`~/.agents/shared/perf/TARGET.md`](~/.agents/shared/perf/TARGET.md).

Read before the first round, and again when a decision falls under them:
[`~/.agents/shared/perf/PERF_PRINCIPLES.md`](~/.agents/shared/perf/PERF_PRINCIPLES.md) (the bar, the sketch, caches, vendored
code, the unattended rules) and
[`~/.agents/shared/perf/VISUAL_AND_ANTICHEAT_GATE.md`](~/.agents/shared/perf/VISUAL_AND_ANTICHEAT_GATE.md) (when a verdict
exits 3 or 4, and before briefing a look review).

**STATE.md** in the session directory is your memory: the baseline, the best run, each round's lanes, reviews,
verdicts and merges, exhausted hotspots. Bring it up to date at the end of every step; after a compaction, resume from
it.

## Setup

1. **Make the session.** `session` is `swarm-<yyyymmdd>-<quality>` in lower case; its directory is
   `<repo parent>/.perf/<session>`. Create the integration worktree `<repo parent>/<repo name>-worktrees/<session>` on
   a new branch `perf/<session>` from the repo's main, then
   `~/.agents/shared/perf/bin/perf_target.py resolve --profile <profile> --repo <repo> --worktree <integration worktree> --session <session> --session-dir <session dir> [the settings and --model-* overrides given] > <session dir>/target.json`.
   A refused setting is the user's to change: report it and stop. Completion: `target.json` exists and the worktree
   is clean on `perf/<session>`.
2. **Prove the instrument.** `~/.agents/shared/perf/bin/perf_quiet.sh <target.json>` prints `quiet` (if not, say what is
   running and ask the user to clear it, while they are still here), and the profile's `visual.capture_cmd` captures
   one view. Completion: both hold.
3. **Baseline & diagnostic dossier.** `verdict.sh <target.json> <integration worktree> <session dir>/runs/r0` (beside
   this file), followed immediately by `~/.agents/shared/perf/bin/perf_dossier.sh <target.json> <session dir>/runs/r0`
   (static Metal AIR IR + native sizes, uncapped upward 1.4x scale probe with separate P-state spot-check, merged with
   Metal vertex/fragment stages, `Pass_Log` counts, and hitch causes into `runs/r0/dossier.json` and
   `runs/r0/DOSSIER.md`).
   Completion: `verdict.sh` exits 0; `runs/r0/score.json` says `baseline`; `runs/r0/DOSSIER.md` and `visual/noise.json`
   exist; STATE.md has the baseline commit (`pre_r1`), the score's parts and hotspots.

## A round

Before each round: stop and go to Finish when any of these holds:
- `max_hours` has passed;
- `target_steady_ms` is set and the best run's `steady` is `<= target_steady_ms`;
- the last two rounds integrated nothing;
- the last round's kept gain was under `2x` the deadband with no hitch or gate gain.
Log `budget` when stopping early, with the hotspots left. Read subagent models dynamically from `target.json`
(`.models.<role>`).

4. **Cut the lanes (1 to 4).** From the best run's `score.json` hotspots, select **1 to 4** largest **disjoint target
   passes, tightly coupled subsystems, or hitch sites** that are not exhausted (two rounds on a hotspot with nothing
   integrated exhausts it). Only include a lane if it is either (a) a single pass or tightly coupled subsystem costing
   at least `0.75 ms` (`5%` of steady), or (b) a hitch site (when `pmax_ms` is over 1.5x `p50_ms`, one lane targets the
   worst hitch site). Give each lane its exact target pass/phase/subsystem/hitch site and its baseline ms, ordered largest
   hotspot first, so every lane's needle is individually visible in the combined bench. Do **not** assign owned files
   yet — wait until research finishes so designs decide file ownership. Completion: STATE.md lists 1 to 4 lanes ordered
   largest hotspot first, with no target pass or hitch site listed twice (if none qualify, stop and go to Finish).
5. **Research & assign owned files.** For each lane whose hotspot has no `<session dir>/research/<hotspot>.md`, launch
   `deckhand.researcher` (model `.models.researcher`; brief:
   [`~/.agents/shared/perf/RESEARCH_SOURCES.md`](~/.agents/shared/perf/RESEARCH_SOURCES.md), Brief, populated with
   `<session dir>/runs/r0/DOSSIER.md` and `score.json`), all in one turn. After
   research completes, pick each lane's design and assign owned paths **from each lane's chosen design, largest hotspot
   first**, keeping owned paths pairwise disjoint so smaller lanes cannot veto the #1 hotspot's shared-file
   architectural win (if a smaller lane's chosen design needs a file owned by a larger lane, choose a disjoint design or
   defer/drop that smaller lane for this round). Completion: every active lane has a note holding up to three sketched
   designs and pairwise-disjoint owned paths recorded in STATE.md.
6. **Build (parallel, zero GPU).** For each active lane create `<repo name>-worktrees/<session>-r<round>-<slug>` on
   branch `perf/<session>-r<round>-<slug>` from `perf/<session>`'s head, and launch a `deckhand.worker` (model
   `.models.worker`) with [`LANE_BRIEF.md`](LANE_BRIEF.md) filled in (linking `runs/r0/DOSSIER.md`), all active lanes in
   one turn. Lanes run static/CPU/remote tests, `perf_scorecard.py worker` (pure CPU, zero GPU), and exact counts only —
   no GPU benches. Completion: every lane has reported `candidate <SHA>` with passing worker scorecard/unit/static
   checks, or `no-candidate` with the reason.
7. **Worker structural scorecard & parallel adversarial review.** For each `candidate`, run (or verify) Part 1 of the
   split scorecard:
   `~/.agents/shared/perf/bin/perf_scorecard.py worker --target <target.json> --worktree <lane worktree> --base <fork SHA> --out <session dir>/lanes/<round>-<slug>-scorecard.json`
   (pure CPU, zero GPU: `net_lines`, `perf_anticheat.py`, `shader-check.py`, report-only `metal-stats.py --diff`,
   flag-only `core.zone`/`core.count` anti-deletion check, and CPU-only suites with Metal suites marked
   `skipped_gpu`; exit 3: out, log `gate`). For every clean candidate, launch `deckhand.reviewer` in parallel (model
   `.models.reviewer`, or `.models.reviewer_alt` if same as `.models.worker`; brief:
   [`~/.agents/shared/perf/REVIEW_BRIEF.md`](~/.agents/shared/perf/REVIEW_BRIEF.md), including the lane's `scorecard.json` and
   all its flags). Verify each finding yourself. Confirmed
   findings go back to the lane's own worker once, followed by a second review of the fix alone. Launch
   `deckhand.simplifier` (model `.models.simplifier`, skill `simplify`) when that second review still finds structure
   wrong, or when a candidate adds more than 300 net lines; apply its simplification through the same worker. A
   candidate still open after that is out (log `blocker`). Completion: every lane is `reviewed` (clean SHA) or `out`.
8. **Batched integration, lock-gated Metal structural check & combined verdict.** Save `perf/<session>`'s pre-round SHA
   (`pre_sha`). Merge all `reviewed` lane branches into `perf/<session>` (`git merge --no-ff`; if a merge conflicts
   despite disjoint paths, park the smaller-predicted lane for next round and log `choice`). With no lane running:
   - First run Part 2 of the split scorecard under `target.lock`:
     `~/.agents/shared/perf/bin/perf_scorecard.py coordinator --target <target.json> --worktree <integration worktree> --base <pre_sha> --out <session dir>/runs/r<round>-batch/scorecard-coordinator.json`
     (runs targeted Metal `tests/gfx` structural checks when `.glsl` or `engine/gfx/` changed; `skipped_unchanged`
     otherwise; exit 3: drop the offending graphics lane before running the full bench).
   - Then run **one combined verdict**:
     `verdict.sh <target.json> <integration worktree> <session dir>/runs/r<round>-batch --baseline <session dir>/runs/r0 --best <best run> --base-ref <pre_sha>`.

   | Exit | Meaning | Do |
   |---|---|---|
   | 0 | combined score better (or clean deletion tie), all gates passed | inspect **per-pass attribution** below |
   | 4 | the look changed | meant by one of the lanes: blind verdict (`models.look_reviewer`) + `perf_visual.sh approve`, then re-run `verdict.sh`; not meant: drop the lane touching that rendering path and re-verify |
   | 75 | no usable measurement | retry once; three in a row: log `instrument` and go to Finish |
   | 10 / 1 / 3 / other | not better, gate failed, or build/test failed | run **selective drop** below |

   **Per-pass attribution & selective drop (anti-hitchhiking):**
   - Compare every merged lane's declared target pass/phase/hitch site in `r<round>-batch/score.json` against `<best run>/score.json`:
     - **Happy path:** every merged lane's target pass improved (or reduced code at a tie) and zero gates failed → **keep the entire batch in 1 bench run!** Run `perf_kept.sh` for the batch and update `<best run>`.
     - **Hitchhiker or culprit detected:** if one or more lanes failed to move their own target pass (flat while adding code) or caused a segment/pmax/test/look failure → reset `perf/<session>` to `pre_sha`, drop ONLY the offending lane(s) (re-merge the remaining winners, or bisect once if two lanes interacted), and run **one** confirmation `verdict.sh`. Record dropped lanes with measured vs predicted numbers in STATE.md.
   Completion: `perf/<session>` holds only lanes whose attribution and combined verdict are clean (exit 0), and STATE.md
   names the new best run.
9. **Close the round.** Remove the round's lane worktrees (the branches stay for the report). Write the round's line in
   STATE.md: lanes, predicted against measured, kept or dropped and why, the score. Completion: `git worktree list`
   shows only the integration worktree for this session.

## Finish

After the last round, or an early stop:

1. **Cumulative cross-lane review & simplification.** Stop every background task you started. If `perf/<session>`
   advanced past the baseline commit (`pre_r1`), run one cumulative cross-lane adversarial review of the whole session
   diff (`pre_r1..head`) across lanes using `deckhand.reviewer` (model `.models.reviewer`, or `.models.reviewer_alt` if
   same as `.models.worker`; brief: [`~/.agents/shared/perf/REVIEW_BRIEF.md`](~/.agents/shared/perf/REVIEW_BRIEF.md)), plus
   `deckhand.simplifier` (model `.models.simplifier`, skill `simplify`) on that whole-session diff (`pre_r1..head`).
   Verify findings yourself; if any confirmed fix or simplification is applied to `perf/<session>`, run one confirmation
   `verdict.sh` against baseline and best before keeping it, and log any open findings in STATE.md and `ATTENTION.md`.
   Completion: cumulative review and simplifier pass are complete and recorded in STATE.md (or skipped if
   `pre_r1 == head`).
2. Write `<session dir>/REPORT.md`: the baseline and the best (score and every part); each kept change (round, lane,
   SHA, hotspot, class, predicted against measured, look: unchanged, approved or motion-unverified); the largest gain on
   one hotspot; lanes that went out and why, with their branches; reviews run (including the cumulative cross-lane
   review and simplifier pass) and findings still open; every open ATTENTION.md entry by kind; cleanup commands for the
   lane branches. Completion: REPORT.md names every lane of every round and every open ATTENTION.md entry.
3. Report to the user: `perf/<session>` and its head, the score and parts, the open entries that need them, look
   changes first. Nothing is pushed or merged: that is the user's call, through the repo's own gate.
