# Autoresearch: {{session}}: {{repo_name}}, {{platform}} {{quality}} at {{output}}

## Objective

Make a frame of {{repo_name}} cost less on {{bench_name}} ({{conditions}}), with the look held or improved. Aim for 10x
on each hotspot you touch; the frame's gain is what those add up to. {{iterations}} experiments after the baseline, at
most {{max_hours}} hours, unattended: nobody answers until it is over.

Read once before the first sketch, and again when a decision falls under them:
`{{shared}}/PERF_PRINCIPLES.md` (the bar, the sketch, the grain, caches, vendored code, unattended rules),
`{{shared}}/VISUAL_AND_ANTICHEAT_GATE.md` (before a change that can move a pixel, and when a gate refuses a run),
`{{shared}}/RESEARCH_SOURCES.md` (the hotspot's row, when one is picked). Prior art here: {{prior_art}}.

## Metrics

- **Primary**: `score` (unitless, lower is better, 100 = the baseline): 70% steady GPU and CPU work a frame, 30% tail
  (p99 and the reproducible worst frame), plus hard gates on conditions, segments, `pmax` and hitches. Definition,
  deadband and gates: `{{shared}}/TARGET.md`.
- **Secondary**: `raw_score steady_ms gpu_ms cpu_ms p50_ms p99_ms pmax_ms pmax_first_ms hitches_per_10k gate_fails`.

## How to Run

`run_experiment` only, with `timeout_seconds: 3600` and `checks_timeout_seconds: 2400` on every call. It runs
`./.auto/measure.sh` then `.auto/checks.sh`, and commits or reverts by itself. Those two, `target.json` and the hooks
are gate files: they stay as they are.

## Each iteration

1. **Pick** the hotspot: the before-hook's steer names where the time is and when to rotate. Completion: one hotspot,
   named as the digest prints it, and what the repo's prior art and its research note already say about it.
2. **Sketch** it (PERF_PRINCIPLES.md, The sketch). Completion: a class, a floor, a chosen design with a predicted ms,
   and a kill-if. A sketch that predicts under 2x on its hotspot goes to `.auto/ideas.md`, unless it removes code.
3. **Build** the one design in the files in scope. Completion: it compiles, and the diff holds that idea alone. A new
   or widened cache has its four lines (PERF_PRINCIPLES.md, Caches); a change meant to move pixels says so.
4. **Run**: `run_experiment` with
   - `description`: what changed, and "look: unchanged" or what should change in the picture and where;
   - `hypothesis`: why it wins, with the predicted number;
   - `prev_learning`: what the previous run's output taught, measured against its prediction;
   - `asi`: `hotspot` (the digest's name), `class`, `sketch` (floor and prediction in one line), `finding` (what a
     keep of this run proves: it is the line that survives compaction), `next_action_hint`;
   - `keep_on_tie: true` when the change removes code; `revisits_run: <n>` when retrying run n.
5. **React** to the result (below). Every third run, bring What's Been Tried up to date.

## Reacting

| Result | Do |
|---|---|
| KEEP | Carry the measured number against the prediction into the next `prev_learning`. Do what the after-hook's steer asks (a review, a look entry). Marginal confidence under 1.0x: the next run measures the unchanged tree (`description: "verify #n"`); if its `raw_score` is back within the deadband of the earlier best, treat #n as A kept run found wrong. |
| DISCARD | The code is gone; `.auto/runs/<n>/change.patch` has it. Record why in the next `prev_learning`. |
| CHECKS FAILED, `GATE` lines | A place, a weather or the worst frame got slower, or a test failed. Fix the cause and retry with `revisits_run`, or drop the idea. |
| CHECKS FAILED, look changed | Meant: get the blind verdict, approve, re-apply the patch, run again with `revisits_run` (VISUAL_AND_ANTICHEAT_GATE.md, Verdict on a change). Not meant: it is a defect; find it or drop the idea. |
| CRASH, anti-cheat | The change touched what the measurement stands on. Reach the gain another way. |
| CRASH, build or bench | Fix it if it is one line; otherwise drop the idea. |
| The baseline itself crashes or fails checks | Nothing has changed yet, so the tree or the instrument is broken: log it (`instrument`) and go to Finish. |
| `MEASUREMENT_INVALID` (not logged) | The machine, not the change. Call `run_experiment` again with the same arguments. |
| `INSTRUMENT DOWN` or `BUDGET` | Stop experimenting. Go to Finish. |

**A kept run found wrong** (a confirmed review finding you cannot fix in one experiment, or a keep that was noise):
`git revert <sha>` and commit it, log it (`choice`), then call `init_experiment` again with the same name and metric:
the next run is the new baseline, and the budget keeps counting.

## Subagents

Models are configured dynamically in `.auto/target.json` (from `{{shared}}/models.json` + run overrides). Verify every subagent report before acting on it.

- `deckhand.researcher` (model `{{model_researcher}}`, async): when the steer says a hotspot has no note. Brief: RESEARCH_SOURCES.md, Brief. Save the report as `.auto/research/<hotspot>.md`; its designs go through your own sketch.
- `deckhand.reviewer` (model `{{model_reviewer}}`, or `{{model_reviewer_alt}}` when same as author): when the after-hook says REVIEW DUE (wait synchronously on BLOCKING REVIEW DUE; async on normal REVIEW DUE), and for blind look verdicts (`{{model_look_reviewer}}`). Brief: `{{shared}}/REVIEW_BRIEF.md`.
- `deckhand.simplifier` (model `{{model_simplifier}}`): when the steer says BLOAT, and when one hotspot has taken two fix attempts. Save its report as `.auto/simplify/<n>.md`; a simplification that ties is a keep with `keep_on_tie`.

## Unattended

Log with `{{shared}}/bin/attention.sh .auto <kind> "<title>" "<line>"...` (PERF_PRINCIPLES.md, Unattended): a blocked
item (`blocker`, then the next item), an unsure choice (`choice`, with the alternative), a cache (`cache`), a
single-platform win (`platform`). Vendor changes, look changes, flags and streaks are logged for you.

## Files in Scope

{{files_in_scope}}

## Off Limits

{{protected}} and the gate files. The companion checkout `{{companion}}` is read-only: an idea that needs a change
there goes to `.auto/ideas.md` and ATTENTION.md (`blocker`). Vendored code ({{vendor}}) only under PERF_PRINCIPLES.md,
Vendored code. Nothing is pushed, merged or deployed.

## What's Been Tried

<Kept: run, hotspot, what it removed, predicted against measured. Dropped: the idea, why, and what would justify
coming back. Sketches that were wrong by more than 2x, and what the machine turned out to be doing.>

## Finish

When the budget is spent or the instrument is down:

1. Bring What's Been Tried up to date and prune `.auto/ideas.md` to what is still worth a run.
2. Write `.auto/REPORT.md`: the baseline and the best (score and every part); each kept run (number, SHA, hotspot,
   class, predicted against measured, look: unchanged, approved or motion-unverified); the largest gain on one
   hotspot; reviews run and findings still open; every open ATTENTION.md entry by kind; the branches a finalize
   should make, with each look-changing or vendor-changing keep in its own.
3. Commit `.auto/`, and end your turn. Completion: REPORT.md names every kept run in the log and every open
   ATTENTION.md entry.
