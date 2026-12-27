# Quality-Bar Visual Gate & Anti-Cheat Gate

Performance wins must keep — or raise — the game's visual quality bar on the real workload.

## Anti-cheat (static & dynamic)
A win never comes from shrinking the workload, degrading quality levers, or detecting the benchmark.

- **Hard fail before bench (`scripts/anticheat.py`, exit `3`):**
  - Any edit to `protected` paths (bench scripts, baselines, quality tables, `tunables.json`, capture tools).
  - Any added line matching `anticheat.fail_patterns` (code branching on bench flags/env).
  - Any session gate file whose SHA-256 drifted from `gate.sha256`.
- **Hard fail after bench (`scripts/score.py` / `scripts/visual.sh`):**
  - Effective `quality`, `output`, or host `settings.json` drifted from baseline.
  - Any `counts_fail` metric moved beyond tolerance.
- **Flagged for reviewer & `ATTENTION.md` (does not auto-fail):**
  - Edits touching quality levers (`anticheat.flag_patterns`: `render_scale`, `lod_bias`, `cull_dist`, etc.) or `vendor` paths.
  - Moved `counts_flag` metrics (e.g., fewer `draws` or `instances` is a win when truly occluded/offscreen, a cheat when visible objects vanished — the reviewer + visual gate settle which).

## 3-Tier Quality-Bar Visual Gate (`scripts/imgdiff.py` + `scripts/visual.sh`)

We guard the **visual quality bar**, NOT pixel-for-pixel identity. Higher visual quality is always welcome, and small imperceptible or bar-holding shifts (e.g., subtle dither, shadow-filter rounding, TAA phase, math-order changes) are completely fine.

| Tier | Trigger | Exit | What happens |
|---|---|---|---|
| **Tier 1: Catastrophic** | Missing capture, resolution change, `settings.json` drift, blank/solid/nearly-black frame, NaN/magenta corruption, or extreme collapse (`dssim > catastrophic_dssim`, default `0.35`) | `6` (or `5`) | **Instant auto-fail.** Drop the offending rendering lane; do not waste a look reviewer. |
| **Tier 2: Auto-Pass** | Every view stays within `max(noise_mult * noise, floor)` (`dssim_floor: 0.008`, `tile_floor: 0.06`, `shift_floor: 0.015`) | `0` | **Auto-pass at zero LLM cost.** Small/noise differences never interrupt the loop. |
| **Tier 3: Quality-Bar Review** | Non-catastrophic difference crosses the auto-pass band on >= 1 view | `4` | `imgdiff.py` writes blind pairs (`blind/<view>.X.png`, `.Y.png` with hidden `key.json`) + side-by-side contact strip (`<view>.compare.png`: Base \| Candidate \| 6x Diff). Dispatch the blind look reviewer below. |

### Quality-Bar Look Review Protocol (on exit `4`)
1. `imgdiff.py` uses **one consistent randomized `X`/`Y` ordering across every view** (recorded in `blind/key.json`) and `visual.sh` binds `evidence.json` to the exact `(treehash, ref_digest, shots_digest)`.
2. Dispatch `deckhand.reviewer` (model `.models.look_reviewer`, vision-capable) with the brief below and ONLY the `blind/*.X.png`, `blind/*.Y.png`, and `*.diff.png` paths — **never reveal `key.json` or which build is faster/newer**.
3. Unblind the reviewer's verdict with `blind/key.json`:
   - **`improved`** (candidate is visibly better — sharper, cleaner shadows/lighting, less shimmer/aliasing, or fixed visual defect) → **KEEP!** Run `scripts/visual.sh approve <target> <run> improved <model> "<reason>"`. `kept.sh` rebases the visual reference to the improved look.
   - **`equivalent`** (indistinguishable at normal size) → **KEEP!** Approve as `equivalent`.
   - **`acceptable-minor`** (small visible shift — e.g. subtle shadow penumbra, dither pattern, slight specular/fog phase — that **clearly preserves the full art quality bar** with zero degradation) → **KEEP!** Approve as `acceptable-minor`, log in `ATTENTION.md` + `REPORT.md` with contact strip for user visibility.
   - **`regressed`** (visibly degraded: blurrier, pop-in, missing grass/foliage/props/particles, banding, shadow acne, broken rain/snow/fog, washed-out contrast) → **DROP** the rendering lane.
   - **`different-unclear`** (noticeable aesthetic trade-off where neither is clearly better) → **DROP** during unattended runs (log in `ATTENTION.md` with contact strip so the user can opt in later).
4. After approving (while the worktree still matches `evidence.json`), run `scripts/judge.sh --visual-only <target> <run>` — verifies the bound approval without re-running the GPU benchmark or reshuffling `blind/`.

### Blind Look Reviewer Brief Template
```markdown
# Blind Quality-Bar Look Review: <session> round <r>

You are shown blind pairs `X` and `Y` of game views (across day, night, and weather slots) plus a 6x amplified diff image. You are NOT told which build is baseline or candidate.

Art direction & quality bar:
<target.visual.art_direction>

Views to inspect:
<list of blind/<view>.X.png, blind/<view>.Y.png, <view>.diff.png>

Remember: we want to **preserve or raise visual quality**, NOT enforce pixel identity.
Small harmless shifts (dithering, sub-pixel alignment, subtle shadow/lighting rounding) that maintain the full quality bar are ACCEPTABLE. Genuine visual improvements are GREAT.

For each view, inspect silhouettes, foliage/grass density, shadow quality & contact, water & foam, lighting & contrast, sky/fog smoothness, and rain/snow weather readability:
1. What differs and where? Is it noticeable at normal 1:1 viewing size without the diff map?
2. Does either X or Y look **higher quality**, are they **equivalent**, is it an **acceptable-minor** bar-holding difference, or did one **regress** (blur, pop-in, missing objects/particles, banding, artifacts)?

Return one line per view, then an overall verdict:
`X better` | `Y better` | `equivalent` | `acceptable-minor` | `different-unclear`
followed by a one-line reason. Never guess which build is newer or faster.
```

### Temporal & motion note
Stills catch static quality, not ghosting/shimmer/pop-in during motion. When a lane changes temporal reprojection, caching across frames, LOD hysteresis, or sliced updates, require the lane's worker to run motion/temporal checks if the repo has them, and note `motion-unverified` in `REPORT.md` when no automated motion check exists.
