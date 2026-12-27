# Standardized Profile Schema (`bench/perf-profile.json`)

Any Keel game (or engine repo) can opt into `game-perf-loop` automatically by placing `bench/perf-profile.json` at the repo root. When `--profile` is omitted, `scripts/target.py resolve` checks `<repo>/bench/perf-profile.json` first, then built-in profiles in `config/profiles/`.

## Starting from the template
Copy [`config/profiles/keel-game-template.json`](../config/profiles/keel-game-template.json) to `<your-game>/bench/perf-profile.json` and fill in:

- **`mode`**: `"game"` (optimizing game scripts/scenes/assets) or `"engine"` (optimizing Keel engine code measured via a companion game).
- **`companion_env` / `companion_rel`**: Optional companion repo (e.g., `KEEL_DIR` / `../../keel` for a game repo, or `CREATURE_TOWN_DIR` / `../projects/creature-town` for Keel engine). Never hardcode user home paths — use env vars or paths relative to `--repo`.
- **`platforms.native`**:
  - `qualities`: valid quality tiers (e.g., `["Low", "Medium", "High", "Ultra"]`).
  - `conditions`: default tour conditions run every verdict (e.g., `["day_clear", "night_clear", "day_rain", "night_rain"]`).
  - `optional_conditions`: extra valid conditions selectable via `--conditions` (e.g., `["dusk_clear", "day_storm", "day_snow", "night_snow"]`).
  - `bench.cmd` / `bench.rerun_cmd`: shell command that runs the tour and writes `summary.json` (plus optional `frames.csv` and `frames.rows`) into `bench.out`.
  - `bench.report_cmd`: optional command (e.g., `tools/bench_report.py`) that writes `report.json` beside `summary.json` for deterministic hitch-stretch attribution.
  - `bench.repeats`: number of repeats per verdict (default `2`).
- **`score`**:
  - `steady_mode`: `"max"` (pipelined `max(gpu, cpu)`, immune to Apple Silicon CLPC P-core DVFS during GPU waits) or `"sum"`.
  - `budget_ms`, `w_tail` (default `0.3`), `deadband_pct` (default `1.5`), `clock_pct` (default `6.0`), `max_thermal` (`"fair"`), `wait_phases`.
- **`gate`**:
  - Frame/hitch thresholds: `condition_pct`/`condition_ms`, `segment_pct`/`segment_ms`, `cpu_headroom_ratio`, `pmax_pct`/`pmax_ms`, `hitch_add_per_10k`/`hitch_pct`, `pass_mode` (`"flag"` or `"fail"`).
  - Memory & boot budgets (applied whenever the bench reports `rss_mb`, `vram_mb`, or `boot_ms`): `rss_flag_pct`/`rss_flag_mb`, `rss_fail_pct`/`rss_fail_mb`, `vram_flag_pct`/`vram_flag_mb`, `vram_fail_pct`/`vram_fail_mb`, `boot_fail_pct`/`boot_fail_ms`.
- **`visual`**:
  - `mode`: `"quality-bar"` (recommended) or `"off"`.
  - `scene`: scene name passed to Keel (`--scene <scene>`, default `"slice"`).
  - `views`: landmark view names. Custom games define poses in `<game>/bench/capture_views.json` as `{"view_name": [player_x, player_z, eye_x, eye_y_off, eye_z, tgt_x, tgt_y_off, tgt_z]}`.
  - `slots`: `<hhmm>:<weather>` list (e.g., `["1300:clear", "2300:clear", "1330:rain", "1100:snow"]`) so day, night, and active weather are all checked.
  - `noise_mult`, `dssim_floor` (`0.008`), `tile_floor` (`0.06`), `shift_floor` (`0.015`), `catastrophic_dssim` (`0.35`).
  - `art_direction`: 2–3 sentences describing what the game's visual quality bar requires (injected directly into the blind look reviewer brief).
- **`protected` / `vendor` / `anticheat`**: static guardrails enforced before every bench run.

## Summary JSON contract (minimum fields emitted by any game bench)
`bench.out/summary.json`:
```json
{
  "quality": "Ultra",
  "uncapped": true,
  "meta": {
    "output": "2560x1440",
    "kinds": "slice_tour:Ultra:day_clear+night_clear:uncapped",
    "rss_mb": 612.4,
    "vram_mb": 420.0,
    "boot_ms": 1480.0
  },
  "conditions": {
    "day_clear": {
      "gpu_busy_ms": 8.4,
      "cpu_frame_ms": 4.2,
      "top_phases": [["gpu wait", 1.1]],
      "p50": 8.6, "p99": 10.2, "max": 13.5,
      "passes": { "shadow": 1.8, "main": 4.1, "water": 1.2 }
    }
  },
  "segments": {
    "day_clear/village": {
      "cond": "day_clear",
      "gpu_busy_ms": 8.8, "cpu_frame_ms": 4.4,
      "p50": 8.9, "max": 13.5,
      "counts": { "draws": 420, "grass_blades": 180000 }
    }
  }
}
```
Optional `bench.out/report.json` (from `bench_report.py`) enriches `score.json` with deterministic per-stretch hitch attribution (`bound`, `cause`, `triggers`, `snap`-filtered).
