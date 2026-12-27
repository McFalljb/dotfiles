---
name: game-perf-loop
description: "Autonomous multi-round game & engine performance loop — baseline tour (day/night/rain/snow), top 1-4 disjoint hotspots in parallel worktrees (research, build, review), batched verdict with per-pass attribution, selective drop, memory guardrails, and quality-bar visual review."
disable-model-invocation: true
---

# game-perf-loop

You are the coordinator: the main session that runs baselines, dispatches up to `max_lanes` (default `4`) parallel hotspot lanes, integrates reviewed wins, and runs every GPU benchmark and visual capture serially under one machine-wide lock.

Each **round** takes the top **1 to `max_lanes` disjoint bottlenecks** (steady frame cost or worst hitch stretch) through:
1. parallel research & post-research disjoint file ownership (largest hotspot wins conflicts),
2. parallel isolated worktree builds (**zero GPU** in workers; fast targeted CPU tests only),
3. static/anti-cheat scorecard + cross-provider adversarial review (`2`-round fix cap + `simplifier`),
4. **one batched combined verdict** with deterministic per-pass attribution (`score.py attribute`) — keeping every proven winner, dropping only hitchhikers or regressions, and looping for `rounds` turns (or until budget/target stops).

Workers never run GPU benchmarks or visual captures; the coordinator owns the GPU under the lock.

## Invocation & parameters

Accepted settings (pass inline or omit for profile defaults):
- `repo` (default: current repo), `profile` (auto-discovers `<repo>/bench/perf-profile.json`, or a named profile in [`config/profiles/`](config/profiles/)),
- `rounds` (number of loop turns, default `3`), `max_lanes` (1–4, default `4`), `max_hours` (default `4`),
- `quality` (profile default, e.g. `Ultra`), `conditions` (e.g. `day_clear,night_clear,day_rain,night_rain,day_snow`), `output` (`WxH`),
- `target_steady_ms` (optional early stop once best steady `<=` target),
- optional model overrides: `--model-worker`, `--model-researcher`, `--model-reviewer`, `--model-reviewer-alt`, `--model-look-reviewer`, `--model-simplifier` (defaults in [`config/models.json`](config/models.json)).

Read before Round 1 and whenever a gate fires:
- [`references/PRINCIPLES.md`](references/PRINCIPLES.md) — optimization bar, 4-line cache gate, memory/VRAM budget, unattended rules.
- [`references/QUALITY_AND_ANTICHEAT.md`](references/QUALITY_AND_ANTICHEAT.md) — **Quality-Bar visual gate** (higher quality and minor bar-holding tweaks are welcome; regressions and cheats are blocked) and anti-cheat rules.
- [`references/PROFILE_SCHEMA.md`](references/PROFILE_SCHEMA.md) — drop-in `bench/perf-profile.json` contract for any Keel game or engine repo.

**`STATE.md`** in `<session_dir>` is your persistent memory: baseline, current best, each round's lanes, predicted vs measured attribution, visual approvals, exhausted hotspots, and open `ATTENTION.md` items. Update it at the end of every step; after compaction, resume from it.

## Setup (once)

1. **Resolve session & integration worktree.**
   - `session` = `perf-<yyyymmdd>-<quality>` (lowercase); `<session_dir>` = `<repo_parent>/.perf/<session>`.
   - Create isolated integration worktree `<repo_parent>/<repo_name>-worktrees/<session>` on branch `perf/<session>` from `HEAD` (never edit the user's main checkout).
   - Run:
     ```bash
     python3 scripts/target.py resolve \
       --repo <repo> --worktree <integration_wt> \
       --session <session> --session-dir <session_dir> \
       [--profile <profile_or_path>] [--rounds <N>] [--max-lanes <1..4>] \
       [--quality <Q>] [--conditions <csv>] [--output <WxH>] [--max-hours <H>] \
       > <session_dir>/target.json
     scripts/provision.sh <session_dir>/target.json
     ```
   - `provision.sh` creates independent isolated engine/game checkouts (with submodules + CoW `assets/`/`cooked/`, never touching live checkouts or the shared Keel host) and pins `<session_dir>/gate.sha256`.
   - Refused settings belong to the user: report the exact error and stop.
   - **Done when:** `<session_dir>/target.json`, `<session_dir>/gate.sha256`, and isolated checkouts exist, and `<integration_wt>` is clean on `perf/<session>`.

2. **Prove the instrument.**
   - Run `scripts/quiet.sh <session_dir>/target.json` (must exit `0` — on AC power, cool, quiet; if not, report why and ask the user to clear it before going unattended).
   - **Done when:** `quiet.sh` exits `0`.

3. **Baseline & diagnostic dossier.**
   - Run `scripts/verdict.sh <session_dir>/target.json <integration_wt> <session_dir>/runs/r0`.
   - Run `scripts/dossier.sh <session_dir>/target.json <session_dir>/runs/r0` (builds `DOSSIER.md` from `score.json`, optional `bench_report.py` hitch stretches, and optional backend shader/pass stats).
   - **Done when:** `verdict.sh` exits `0`; `runs/r0/score.json` has `mode: "baseline"`; `runs/r0/DOSSIER.md` and `visual/noise.json` (when visual mode is on) exist; `STATE.md` records `pre_r1` SHA, score parts, and ranked hotspots.

## Round loop (`r = 1 .. rounds`)

Before starting round `r`, stop and go to **Finish** if any stop condition holds:
- `max_hours` elapsed;
- `target_steady_ms` is set and best `steady <= target_steady_ms`;
- the last two rounds kept zero lanes;
- the last round's kept gain was `< 2x` deadband with no hitch, memory, or visual-quality win.

Log `budget` in `STATE.md` when stopping early. Read subagent models from `target.json` (`.models.<role>`).

4. **Select 1 to `max_lanes` disjoint bottlenecks.**
   - From the current best run's `score.json` (and `DOSSIER.md`), pick up to `max_lanes` largest **disjoint** targets (GPU pass, CPU zone/subsystem, or hitch stretch) that are not exhausted (2 rounds on a target with nothing kept exhausts it; a target that improved and is *still* top-`max_lanes` may continue).
   - Qualify a lane if it is either:
     - a steady pass/subsystem costing `>= 0.5 ms` (or `>= 5%` of `steady`), OR
     - a reproducible hitch stretch (`pmax > 1.5 * p50` or recurring spike in `score.json` `hitch_stretches`).
   - Order largest hotspot first so every lane's target is individually observable in the combined run. Wait until research finishes before locking owned files.
   - **Done when:** `STATE.md` lists 1..`max_lanes` ordered targets (no duplicates), or stops to Finish if none qualify.

5. **Parallel research & disjoint file ownership.**
   - For each lane without `<session_dir>/research/<slug>.md`, dispatch `deckhand.researcher` (`.models.researcher`) in one parallel turn using [`references/RESEARCH_SOURCES.md`](references/RESEARCH_SOURCES.md), `DOSSIER.md`, and current `score.json`.
   - Pick each lane's winning design (architectural > structural; reject micro unless deleting code) and assign **pairwise-disjoint owned paths, largest hotspot first**. If a smaller lane needs a file owned by a larger lane, switch it to a disjoint design or defer it to next round.
   - Write `<session_dir>/runs/r<r>-lanes.json` (`[{slug, target_kind, target_name, predicted_ms, net_lines_est, owned_paths}]`).
   - **Done when:** Every active lane has a chosen design, sketch, and disjoint owned paths in `STATE.md` and `r<r>-lanes.json`.

6. **Parallel worktree builds (zero GPU).**
   - For each active lane, create `<repo_parent>/<repo_name>-worktrees/<session>-r<r>-<slug>` on branch `perf/<session>-r<r>-<slug>` from `perf/<session>` HEAD.
   - Dispatch all active `deckhand.worker` subagents (`.models.worker`) in one parallel turn with [`references/LANE_BRIEF.md`](references/LANE_BRIEF.md) filled in. Workers run fast targeted CPU/static checks and `scripts/scorecard.py worker` — **never GPU benches**.
   - **Done when:** Every lane reports `candidate <SHA>` with clean worker scorecard + tests, or `no-candidate <reason>`.

7. **Worker scorecard & parallel adversarial review.**
   - Verify `scripts/scorecard.py worker` passed for every candidate (exit `3` = anti-cheat/structural fail → drop lane, log `gate`).
   - Dispatch `deckhand.reviewer` in parallel across all clean candidates (cross-provider: use `.models.reviewer`, or `.models.reviewer_alt` if same provider as `.models.worker`; brief: [`references/REVIEW_BRIEF.md`](references/REVIEW_BRIEF.md)).
   - Verify findings yourself. Send confirmed findings back to that lane's worker once, then re-review the fix. If Round 2 still finds structural issues — or net diff exceeds `+300` lines — run `deckhand.simplifier` (`.models.simplifier`, skill `simplify`) and apply via the worker. Still unresolved → drop lane (`blocker`).
   - **Done when:** Every lane is `reviewed (<clean SHA>)` or `out (<reason>)`.

8. **Batched merge, combined verdict, quality-bar look gate & per-pass attribution.**
   - Save `pre_sha` = `perf/<session>` HEAD. Merge all `reviewed` lane branches (`git merge --no-ff`; on unexpected conflict, park the smaller-predicted lane for next round).
   - With zero workers running, run coordinator structural check under lock:
     `scripts/scorecard.py coordinator --target <target.json> --worktree <integration_wt> --base <pre_sha> --out <session_dir>/runs/r<r>-batch/scorecard-coordinator.json` (on exit `3`, drop the offending lane before benching).
   - Run **one combined verdict**:
     `scripts/verdict.sh <target.json> <integration_wt> <session_dir>/runs/r<r>-batch --baseline <session_dir>/runs/r0 --best <best_run> --base-ref <pre_sha>`

   | Exit | Meaning | Action |
   |---|---|---|
   | `0` | Score better (or clean deletion tie), all gates & visual bar passed | Run **attribution** below |
   | `4` | Visual diff crossed auto-pass band (non-catastrophic) | Run **Quality-Bar Look Review** ([`QUALITY_AND_ANTICHEAT.md`](references/QUALITY_AND_ANTICHEAT.md)): dispatch `.models.look_reviewer` on blind pairs `visual/blind/*.X.png` & `.Y.png` (never pass `key.json`). If `improved`, `equivalent`, or `acceptable-minor` → `scripts/visual.sh approve` + `scripts/judge.sh --visual-only` (zero re-bench!), then continue to attribution. If `regressed` or `different-unclear` → drop the rendering lane causing it and re-verify once. |
   | `6` | Catastrophic visual failure (blank/black/NaN/size mismatch) | Drop the rendering lane immediately; log `visual-catastrophic` |
   | `75` | Host not quiet / thermal throttle / invalid clock | Retry once; 3 in a row → log `instrument`, go to Finish |
   | `1 / 3 / 10 / other` | Regression, memory/hitch/test/anti-cheat fail, or not better | Run **selective drop** below |

   - **Deterministic per-pass attribution & selective drop:**
     Write `<session_dir>/runs/r<r>-merged-lanes.json` containing **only the actually merged lanes** with each lane's exact measurable target (`gpu pass`, `cpu zone`, `cpu work`, `segment`, or `hitch site`) and final `scorecard.json` `net_lines`. Run:
     `python3 scripts/score.py attribute --before <best_run>/score.json --after <session_dir>/runs/r<r>-batch/score.json --lanes <session_dir>/runs/r<r>-merged-lanes.json --out <session_dir>/runs/r<r>-batch/attribution.json`
     - All merged lanes `WON` or `TIE_CLEAN` and exit `0` → **keep the entire batch in 1 bench!** Run `scripts/kept.sh`, update `<best_run>`, and refresh `DOSSIER.md` (`scripts/dossier.sh`) for the next round.
     - Any lane `HITCHHIKER`, `REGRESSED`, `UNRESOLVED`, or `DUPLICATE_TARGET` (or exit `1`/`10`) → reset `perf/<session>` to `pre_sha`, drop ONLY the offending lane(s) (re-merge remaining winners), and run **one** confirmation `verdict.sh`. Log dropped lanes with predicted vs measured numbers in `STATE.md`.
   - **Done when:** `perf/<session>` holds only verified winning lanes, `<best_run>` is updated, and `STATE.md` records the round.

9. **Close round.**
   - Remove the round's lane worktrees (`git worktree remove`); keep lane branches until Finish for the report.
   - **Done when:** `git worktree list` shows only `<integration_wt>` for this session.

## Finish

1. **Cumulative review & simplification.** Stop any background tasks. If `perf/<session>` advanced past `pre_r1`, run one cumulative cross-lane `deckhand.reviewer` + `deckhand.simplifier` pass on `pre_r1..HEAD`. If any confirmed fix or cleanup is applied, run one final confirmation `verdict.sh` before keeping it.
2. **Write `<session_dir>/REPORT.md`:** baseline vs final best (steady, GPU, CPU, p99, pmax, hitches/10k, memory/RSS, boot); every kept change (round, lane, SHA, target, class, predicted vs measured, visual status: `auto-pass` / `improved` / `acceptable-minor`); every dropped lane and why; visual before/after contact strips (`visual/*.compare.png`); cumulative review/simplifier findings; open `ATTENTION.md` items; cleanup commands for lane branches.
3. **Report to the user:** branch `perf/<session>` + HEAD SHA, score delta, visual improvements or minor-change notes (if any), and open items. Never merge or push to `main` — that is always the user's call.
