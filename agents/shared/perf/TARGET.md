# The perf target, the score and the gates

Reference for both perf skills: what a session is aimed at, how one run becomes one number, and what a run must not
break. `bin/perf_target.py` and `bin/perf_score.py` are the implementation; this file is the meaning.

## The six settings

| Setting | Values | Default |
|---|---|---|
| `repo` | the main checkout of the repo the session may write (it works in a worktree of it) | required |
| `platform` | `native`, `web` | `native` |
| `quality` | `Ultra`, `High`, `Medium`, `Low` (the ones the platform takes) | `Ultra` |
| `conditions` | a comma list of the profile's conditions | all of them |
| `output` | the bench's render size, `WxH` | the profile's |
| `iterations` | a count: experiments after the baseline (perf-autoresearch), rounds of four lanes (perf-swarm) | 8, 2 |

A seventh, `max_hours` (4), ends a session that the count alone would let run on. Subagent models are resolved
dynamically from `models.json` -> profile `models` -> CLI overrides (`--model-worker`, `--model-researcher`,
`--model-reviewer`, `--model-reviewer-alt`, `--model-look-reviewer`, `--model-simplifier`) into `target.json`
`.models`. A setting the profile does not take is refused with what it does take; a refused setting is the user's to
change, never the session's.

## The profile and target.json

A **profile** (`profiles/<name>.json`) adapts one repo and its bench: every machine path, command and threshold lives
there. `perf_target.py resolve` joins a profile and the settings into the session's **target.json**, which every script
reads and nothing rewrites during the session.

| target.json | Meaning |
|---|---|
| `worktree` | the session's single writer: the only tree a change lands in |
| `companion` | a second checkout the bench needs (the game, when the engine is the writer), read-only and pinned: a run refuses to measure once it moves |
| `bench.cmd`, `bench.rerun_cmd`, `bench.out`, `bench.repeats` | build-and-run, run-again (defaulting to `--uncapped` pacing in `keel-creature-town`), where the summary lands, runs a measurement |
| `lock` | the machine-wide lock every build into the companion, bench and capture holds |
| `score`, `gate`, `quiet` | the numbers below |
| `checks.test_cmd`, `checks.portability_cmd` | the repo's tests for a change; the other platform's compile check |
| `visual` | the capture adapter, the look thresholds, and `mode` (`required`; `off` is the user's to set) ([VISUAL_AND_ANTICHEAT_GATE.md](VISUAL_AND_ANTICHEAT_GATE.md)) |
| `protected`, `vendor`, `anticheat` | paths a change may not touch, paths it may touch only with a reason, patterns |

Commands take `{worktree} {companion} {quality} {conditions} {output} {run_dir} {shot_dir}`.

## The summary contract

A bench fits any profile once each run leaves a `summary.json` of this shape (Creature Town's
`tools/island_bench.py` writes it; `frames.csv` with `cond` and `dt_ms` columns is optional and feeds the hitch count):

- `meta.output`, `quality` (optional: `meta.thermal_start`, `meta.thermal_end`, `meta.kinds`, top-level `uncapped: true`)
- `conditions.<c>`: `gpu_busy_ms`, `cpu_frame_ms`, `p50`, `p99`, `max`, `passes.<name>` (ms), `top_phases` (`[name, ms]`); optional additive fields `pass_stages.<pass>` (`{vertex, fragment}` ms on Metal), `pass_stats.<pass>` (`{draws, pipelines, instances, tris, dispatches, workgroups, pixels, size, compute}`), and `hitch_causes.<cause>` (`{count, max_ms, sum_excess_ms}`)
- `segments.<c>/<place>`: the same, plus `cond`, `counts.<name>`, and optional additive `pass_stages`, `pass_stats`, and `hitches` (`{budget_ms, frames, over_budget, causes, worst}`) — `perf_score.py` folds repeats and records reproducible `hitch_cause` / `hitch_primary` (or `"unstable"` when repeats disagree) on `hitch site` hotspots

## Score

One number, lower is better, 100 at the session's baseline:

    score = 100 x [ (1 - w_tail) x steady / steady0  +  w_tail x tail / tail0 ]        w_tail = 0.3

- **steady**: controlled by `score.steady_mode` (`"sum"` default, or `"max"` for pipelined GPU/CPU overlap):
  - `"max"`: the mean over conditions of `max(gpu_weight x gpu_busy_ms, cpu_frame_ms - wait_phases)`. Models true
    pipelined frame cost and avoids false regressions on Apple Silicon when CLPC downclocks low-duty-cycle P-cores
    during `gpu wait` on quiet hosts (while `gate.cpu_headroom_ratio` / `gate.cpu_budget_ms` still guard CPU headroom).
  - `"sum"`: the mean over conditions of `gpu_weight x gpu_busy_ms + (cpu_frame_ms - wait_phases)` (legacy / CPU-only).
- **tail**: half the mean p99 dt, half the **reproducible worst frame**: for each tour segment the smallest of its
  worst frames across the repeats (a hitch the code causes is in every repeat; one the machine causes is in one), then
  the largest of those. The worst frame is worth nearly as much as the typical one, so it sits in the score itself.
- **Deadband**: a run within `deadband_pct` (1.5%, or twice the baseline's own repeat-to-repeat noise if larger) of the
  best has not shown a gain. If it removes code it scores exactly the best, a tie that `keep_on_tie` keeps; if it adds
  code it scores just above the best and is discarded. Gains under the deadband bank only when stacked into one change.
- The parts print beside it: `steady_ms gpu_ms cpu_ms p50_ms p99_ms pmax_ms pmax_first_ms hitches_per_10k`
  (`pmax_first` is the first repeat's worst frame, the nearest thing to a cold run; `hitches` counts frames over
  `budget_ms`).

## Gates

A run fails, whatever its score, when against the baseline or against the best run so far:

- a **condition** or a **tour segment** has its steady cost up more than its percent AND its ms threshold (a place or
  a weather made slower does not hide in a better mean); under `steady_mode: "max"`, a condition whose CPU work rose
  past `condition_pct` AND `condition_ms` also **fails** if CPU exceeds `gpu * cpu_headroom_ratio` or `cpu_budget_ms`,
  and otherwise emits an informational CLPC DVFS **flag** while safely GPU-bound;
- a condition's reproducible worst frame is up more than `pmax_pct` and `pmax_ms`, or its hitch count by more than
  `hitch_add_per_10k`;
- a count in `counts_fail` moved more than `counts_pct`; the run's quality or output is not the target's.

A single **pass** slower is a flag by default, never a failure: an architectural change moves work between passes, and
gating each pass would refuse exactly those. Counts in `counts_flag` that moved are flags too. Flags reach
ATTENTION.md and the reviewer.

## Validity

A measurement is **invalid**, and decides nothing, when the machine was not quiet, the lock did not come free, the
GPU's passes all moved together (`clock_k`, the median pass ratio against the best run, off 1 by more than
`clock_pct`: a change moves a few passes, the GPU's clock moves them all), or **any** repeat hit a macOS thermal state
worse than `score.max_thermal` (default `"fair"`, so `"serious"` or `"critical"` in any repeat's `meta.thermal_start`
or `meta.thermal_end` invalidates the run; per-repeat thermal transitions are stored in `thermal_per_repeat`). Between
repeats, `perf_bench.sh` runs a bounded cooldown check up to `quiet.between_wait_s` (default `60` s), logging thermal
state and load to `env.txt` and proceeding with a warning rather than discarding a finished `rep-1`. Elevated
`"fair"` thermal states are inserted first in `flags` so the digest never truncates them.

Compare runs also record `cand_noise_pct` (half-range spread across candidate repeats); spread above
`max(2 * deadband_pct, score.max_repeat_spread_pct)` (default `6.0%`) emits a **flag** without invalidating the run.
An invalid run is measured again; three in a row stop the session. On display-paced runs, `headroom` (GPU busy over the
display period) under `min_headroom` is flagged because display slack lowers GPU clocks; on uncapped runs
(`summary.uncapped == true` or `uncapped` in `meta.kinds`), `headroom` is still reported numerically while the
display-vsync saturation flag is suppressed.
