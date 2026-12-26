# Lane brief

The brief for one perf-swarm lane's `deckhand.worker`. Fill every `<...>`; skill `delegate` has the launch call.

```markdown
# Perf lane <round>-<slug>: 10x on <hotspot> in <repo name>

## Goal and success criteria
Cut what <hotspot> costs a frame at <platform> <quality>, <output>, with the look held or improved. Today:
<ms> (<share>% of steady), <vertex | fragment | cpu | hitch>-bound; counts: <the relevant counts>.
Done is one committed candidate whose sketch predicts 2x or more on this hotspot and whose checks below pass, or a
`no-candidate` report saying what the sketch and the probes showed. A truthful `no-candidate` is a good result: the
coordinator measures every candidate, and a weak one costs the GPU window others need.

## Context
- Principles, read whole before the sketch: <shared>/PERF_PRINCIPLES.md. Before a change that can move a pixel:
  <shared>/VISUAL_AND_ANTICHEAT_GATE.md.
- Research for this hotspot (designs, sources, prior art here): <session dir>/research/<hotspot>.md.
- The code: <the files and entry points that do this hotspot's work>.
- The baseline's diagnostic dossier (Metal vertex/fragment stages, `Pass_Log` counts, `Mpx/ms`, static AIR IR, hitch
  attribution, advisory 1.4x scale probe): `<session dir>/runs/r0/DOSSIER.md` and `<session dir>/runs/r0/score.json`.
  The session target: `<session dir>/target.json`.

## How to work
1. **Sketch** (PERF_PRINCIPLES.md, The sketch) with this engine's counts: the floor, up to three designs, the chosen
   one with its predicted ms, and a kill-if. Under 2x predicted: report `no-candidate` now.
2. **Build** one design alone, in the paths you own — do not bundle unrelated optimizations into this lane.
3. **Check without the GPU**: run Part 1 of the split scorecard (pure CPU, zero GPU):
   `<shared>/bin/perf_scorecard.py worker --target <session dir>/target.json --worktree <lane worktree> --base <fork SHA> --out <session dir>/lanes/<round>-<slug>-scorecard.json`
   (runs `perf_anticheat.py`, `shader-check.py`, report-only `metal-stats.py --diff`, flag-only `core.zone`/`core.count`
   anti-deletion check, and CPU-only suites while recording Metal suites as `skipped_gpu`), plus any narrow test command
   for what you changed (`<narrow test command>`), exact counts before and after (draws, instances, bytes, calls), and
   static wiring proof (for every new input, uniform, or state field your change reads, cite the real production
   caller's `file:line` that populates it). Counts are free and deterministic: lead with them. If any `core.zone` or
   `core.count` call was removed, justify why in your report (e.g., pass deleted).
4. **Do NOT run GPU benches or start a game host**: the GPU is reserved for the coordinator's quiet batched verdict
   window so lanes never contend with each other.
5. **Commit** locally on your branch — make one commit for each self-contained change so each commit can be reverted on
   its own.

## Binding constraints
- Work only in <lane worktree> on branch <branch>, forked at <fork SHA>. Commit locally; no push, merge or PR.
- **One design per lane**: implement only your chosen design; do not bundle unrelated optimizations.
- **Self-contained commits**: make one commit for each self-contained change that can be reverted on its own.
- **Static wiring proof**: for every new input, uniform, or state field your change reads, cite the real production
  caller's `file:line` that populates it in your report (not a test or default value).
- You own: <owned paths>. A change needed outside them: stop and report it (it belongs to another lane).
- Off limits: <protected paths>. Vendored code (<vendor paths>) only under PERF_PRINCIPLES.md, Vendored code, with
  the reason in your report.
- A new or widened cache carries its four lines (PERF_PRINCIPLES.md, Caches) in your report.
- Nobody is watching: on a blocker, report it; when unsure of a choice, make the best one and report it with the
  alternative. Ask the supervisor only when the brief itself is wrong.
- Before reporting: <the repo's lint, type and test commands for what changed>, each with its result. Stop every
  process you started.

## Deliverable
Your agent prompt's report format, plus:
- `candidate <SHA>` or `no-candidate`;
- class (architectural | structural | micro) and the sketch as written, with predicted ms;
- counts before and after (draws, instances, bytes, calls — no GPU probes) and `<round>-<slug>-scorecard.json` result
  (including any report-only `metal-stats.py --diff` deltas or removed `core.zone`/`core.count` justifications);
- static wiring proof: the real production caller's `file:line` for every new input, uniform, or state field read (or
  `none`);
- look: `unchanged`, or what should change in the picture and where, and what you checked in motion;
- caches, vendor changes and single-platform paths, each with its reason; choices you were unsure of.
```
