# Perf skills draft: critique and architecture

Draft for review. Nothing here is installed, and no repo was touched. Two skills that compete on the same job
(**A** = `perf-autoresearch`, **B** = `perf-swarm`), one shared pack they both stand on, and the protocol to race them.

**State of the draft, in one paragraph.** The documents and scripts are written and the scripts pass dry runs
(stub bench and stub capture, real `summary.json` fixtures from Creature Town's last island run). No GPU bench, no
build and no pi-autoresearch session was run: the machine was on battery with a keel host open and a load of 4 to 36
while this was written. Two things block a real run: the look gate's capture adapter for Creature Town is not written
(section 8, P1), and the release bench is paced by the display (P2). Both skills refuse to keep anything without a
look gate, by design.

## 1. Critique of the 18 principles

### Spot-on, and encoded as written

| # | Principle | Where it lives |
|---|---|---|
| 4 | explicit iteration count | `iterations` + `max_hours`; enforced in `measure.sh` across segments, and per round in B |
| 5 | the look is never the price | a hard gate, with a path for improvements (section 3) |
| 6, 7 | cache as bandaid; cache done right | PERF_PRINCIPLES, Caches: four lines or it is not kept; reviewer angle 4 |
| 9 | pmax nearly as important as p50 | 40% of the score is tail, plus a per-condition worst-frame gate |
| 11 | unattended: log and move on | ATTENTION.md contract; mechanical entries are logged by scripts, not left to memory |
| 12 | the sketch | a fixed template; predicted against measured is recorded every run |
| 13 | control plane / data plane | PERF_PRINCIPLES, With the grain: CPU; maps directly onto draw batching and instance buffers |
| 16 | vendor patches with a reason | allowed, minimal, through `third_party/*-patch`, logged for a yes before merge |
| 17 | design phase first | class is named before code; "architectural" must sketch 2x or more |

### Right, with a tension you should know about

**8 (10 to 100x) against the physics of a 1440p frame.** The last island baseline (High, 2560x1440, M3 Pro, mean of
four conditions): GPU busy 12.0 ms, CPU work 2.1 ms, 48 passes. `main` is 5.3 ms, 37% of the steady cost. The
cheapest full-screen passes, `depth copy` 0.16 ms and `composite` 0.26 ms, are roughly what touching every pixel once
costs on this machine. A whole-frame 10x means 1.4 ms: less than the CPU's share alone today. If every pass except
`main` cost nothing, the frame would be 1.9x faster. Your own 2026-11-26 notes reached the same place: the four 10x
notes "found no 10x that keeps the look". So the draft reads principle 8 as: **each change aims at 10x on its own
hotspot** (a 0.4 ms march spread over 8 frames, a 20 ms hitch removed, CPU render cut by batching), a hotspot within
2x of its floor is done, and the frame's gain is whatever those add up to. A realistic whole-frame result at an
unchanged look is 1.3x to 2x per campaign. An agent told "10x on the frame or nothing" will thrash or cheat.

**5 against 8.** The levers that do give 2x to 4x on the whole frame are look decisions: render fewer pixels and
upscale, run volumetrics at a lower rate, drop a pass. Those are yours. The skills may try them only as a declared
look change, kept provisionally on a blind reviewer verdict and queued for your eye.

**13, 14 (bigger batches) against 9 (pmax).** The batching advice comes from a database, where a bigger block only
amortizes. In a frame loop a block longer than the frame budget is a hitch, and work deferred across frames adds
latency. The pack says: batch within the frame, slice across frames, size blocks by the frame budget.

**7 against 9.** A cache lowers the mean and adds a miss path. The cache gate asks for the miss cost in the worst
frame, and the worst-frame gate catches the ones that lie.

**10 (cross-platform) against GPU sympathy.** The strongest Apple-GPU techniques (framebuffer fetch, tile shaders,
memoryless attachments) do not exist in WebGPU and may need a sokol patch: one change can trip the platform rule and
the vendor rule at once. Rule in the pack: a single-platform win needs 1.5x on its hotspot, the other platform keeps
its current path and look, and it is logged. Also: **web speed cannot be measured in the loop.** keel's own docs say
the web bench's GPU rows "aren't costs", and web takes only Low and Medium. Web is checked for compiling, not for
speed, until someone writes an adapter.

**2 (four lanes) against one GPU.** Lanes parallelize research, design, code, CPU tests and review. They do not
parallelize measurement: benches are serialized, a build in one lane disturbs a bench in another, and a build writes
into the game's folder (the dylib, the generated `shaders.odin`), which all lanes share. So B's verdicts run in a
quiet window with no lane working. Expect about 2x on wall-clock for about 4x the tokens, and gains from different
lanes overlap: each integration is measured again.

**1 (autoresearch to the fullest) against 8.** pi-autoresearch keeps a run only when it is strictly better than the
best so far. That is hill climbing: it cannot cross a valley, and an architectural change is one experiment that is
either wholly kept or wholly reverted. Its structure favours many validated medium wins. B's lanes can carry a larger
change through fix rounds. This is the real question the A/B answers.

**11 (move on) has one exception.** Moving on from a broken *item* is right. Moving on from a broken *instrument*
(noisy machine, workload changed, no look capture) is wrong: every later number is meaningless. Three unusable
measurements in a row end the session with an `instrument` entry.

### Needs a correction

**18 (network, disk, memory, CPU) leaves out the GPU.** For this workload the GPU is 85% of the frame. The sketch
has a fifth color, GPU, with its own two textures (bandwidth: pixels x bytes x overdraw; latency: passes, state
changes, sync points). After frequency, the steady frame's order is GPU bandwidth, memory bandwidth, compute;
network and storage show up in the worst frame and in load time, not the typical frame.

**12 ("within 90% of the global maximum").** A sketch picks between designs that differ by 10x. It cannot certify
the last 10% on a GPU, where the driver and tiler decide: keel already measured three textbook moves as slower here
(opaque before cut-outs in the forest, air-fill chunks, the occlusion gather). So every GPU rule in the pack is
labelled a hypothesis until its run confirms it, and each run records predicted against measured.

**15 (cache-line-aligned structs).** For hot arrays the larger lever is packing: split hot from cold, keep records
small and in visit order. Cache-line alignment is for records threads write side by side; over-aligning spends the
very bandwidth the principle protects. The pack says that. "Don't copy in the data plane" also has a GPU form:
write instance data once, straight into the buffer the GPU reads.

**3 (RAGE, CryEngine...).** Rockstar has published almost nothing about RAGE: one SIGGRAPH 2019 talk and an outside
frame analysis of GTA V. RESEARCH_SOURCES says so and tells agents to treat other RAGE claims as unsourced. The
citations in that file are written from memory as search keys; the researcher must fetch and quote each one.

### Missing from the 18

1. **Measurement validity, as principle zero.** Quiet machine, GPU clock, repeats, a noise floor, a deadband. Without
   it an unattended loop banks noise. Most of the shared pack is this.
2. **Complexity budget.** Your 2026-11-26 rules had "no added complexity"; the 18 do not. Encoded: a change within the
   noise that adds code is discarded, one that removes code is kept; the simplifier runs on bloat.
3. **Overfitting to one tour.** One island, one camera path. The A/B judges on a holdout target as well.
4. **Budgets that speed can be bought with.** Memory, VRAM, energy, heat, load time, binary size. The bench reports
   none of them, so nothing gates them: a 2x win paid for with 500 MB would pass. Reviewer angle only, for now.
5. **Cold-start hitches.** First-use shader and pipeline compiles show only in a cold run; repeats are warm.
   `pmax_first_ms` is a weak stand-in.
6. **Correctness under restructuring.** Batching and concurrency change order: simulation determinism (your open
   note on chunk slot order), saves, netcode. Tests plus a reviewer angle; no replay gate.
7. **Tomorrow's content (principle 14, "think of the future").** The bench measures today's slice. A design that is
   5% faster now and scales worse is not told apart. A scaled-content bench kind would do it.
8. **Input latency.** A throughput win that adds a frame in flight is not measured.
9. **Your attention as a budget.** ATTENTION.md is deduplicated by title and nothing more; a long run could bury you.

## 2. Architecture

### One instrument, used by both

```
shared/
  PERF_PRINCIPLES.md  VISUAL_AND_ANTICHEAT_GATE.md  RESEARCH_SOURCES.md  TARGET.md  REVIEW_BRIEF.md
  profiles/keel-creature-town.json      every machine path, command and threshold
  bin/perf_target.py   six settings + profile -> target.json (refuses what the profile does not take)
      perf_quiet.sh    AC power, low power mode, thermal, load, no editor or game host
      perf_bench.sh    the lock, the quiet wait, build once, N repeats, TIMING spans
      perf_score.py    score, deadband, gates, clock check, hotspots, METRIC lines, 10-line digest
      perf_anticheat.py  protected paths, bench-aware code, gate-file checksums, vendor and lever flags
      perf_visual.sh + perf_imgdiff.py   reference, noise floor, same/changed, blind pairs, approvals, rebase
      perf_judge.sh    the hard gates in order: score gates, tests, other-platform compile, look
      perf_kept.sh     what a kept change owes the user: ATTENTION entries, look reference moved
      attention.sh     one ATTENTION.md entry
skills/perf-autoresearch/  SKILL.md  install.sh  templates/{measure.sh,checks.sh,hooks/,config.json,prompt.md}
skills/perf-swarm/         SKILL.md  LANE_BRIEF.md  verdict.sh
```

Both skills score and gate through the same `perf_score.py` and `perf_judge.sh`, so the A/B compares methods and
not rulers. Beyond the three shared files the brief named, the draft adds TARGET.md (the schema and the metric, so
neither skill restates them), REVIEW_BRIEF.md (one perf review brief for both; the brief suggested one per skill)
and `bin/` (the logic the templates would otherwise have duplicated).

### Target

Six settings at invocation: `repo`, `platform`, `quality`, `conditions`, `output`, `iterations`; plus `max_hours`.
A **profile** holds everything specific to one repo and bench; `perf_target.py` joins the two into `target.json`.
Another game or bench is a new profile whose bench writes the same `summary.json` shape. `platform=web` and
`quality=Epic` are refused with what the profile does take. Schema: `shared/TARGET.md`.

**Two repos.** The session writes in one worktree (`worktree`, e.g. a keel worktree: pi-autoresearch's `workingDir`).
The game is the `companion`: `measure.sh` runs `KEEL=<worktree> ISLAND_BENCH_RUNS=<run dir>/bench
<companion>/tools/island_bench.sh ...`, records the companion's HEAD and dirty state at the baseline, and refuses to
measure once it moves. An idea that needs a change in the game is logged and left for a session whose writer is the
game.

### Metric

    score = 100 x [ 0.6 x steady/steady0 + 0.4 x tail/tail0 ]      lower is better; 100 is the session's baseline

- **steady** = mean over conditions of GPU busy + (CPU frame - the wait for the GPU). It does not depend on the
  display's pace, which a frame's dt does.
- **tail** = half the mean p99, half the **reproducible worst frame**: per tour segment, the smallest of the worst
  frames across repeats (a hitch the code causes is in every repeat), then the largest of those.
- Why one number: pi-autoresearch decides a keep on one scalar, so the tail has to be inside it to count as a win;
  the gates then stop a win that hurts a place, a weather or the worst frame.
- **Deadband** (2%, or twice the baseline's own repeat noise): a no-gain run that adds code scores just above the
  best (discarded); one that removes code scores exactly the best (kept with `keep_on_tie`). Without this, a strict
  `<` on a noisy float banks luck, and `keep_on_tie` never fires.
- **Gates** (fail): a condition or a tour segment slower than baseline or best by more than percent AND ms; worst
  frame or hitch count up; quality or output not the target's. **Flags** (logged, reviewed): one pass slower, a
  count moved, a quality lever touched.
- **Per-pass regressions are flags, not failures.** This departs from `island_bench.sh --fail-on-regression`.
  An architectural change moves work between passes; a per-pass gate refuses exactly those.
- **Validity**: if the median pass moved together by more than 6% against the best run, the GPU's clock moved (or
  resolution did): the run decides nothing and is measured again. `headroom` (GPU busy over the display period)
  under 1.1 is flagged: with slack in every frame, macOS lowers the GPU clock.

### How A uses pi-autoresearch v2 (read from the installed 2.0.0 source)

| Fact (file) | Consequence in the draft |
|---|---|
| A keep is `metric < prevBest`, committed before `after.sh` (`index.ts` ~2380, 2470) | every veto is in `measure.sh` or `checks.sh`; hooks only steer and log |
| Exit 0 without `METRIC <primary>` is not logged and git is untouched (~2323) | `MEASUREMENT_INVALID`: an unusable measurement costs time, not an experiment |
| A non-zero `measure.sh` is a crash; a failing `checks.sh` is `checks_failed` with the metric kept | static anti-cheat fails fast in `measure.sh` before 6 minutes of bench; everything else in `checks.sh` |
| `maxIterations` counts every logged run in the segment, and `init_experiment` resets it (~1993) | set to iterations + 1; `measure.sh` also counts all segments and the clock |
| The agent sees the last 10 lines / 4 KB of the run (`EXPERIMENT_MAX_LINES`) | `perf_score.py`'s digest is at most 10 lines, verdict last |
| Custom `TIMING` spans are read from the benchmark only; `checks` is reserved | spans `preflight lock_wait quiet_wait build bench score`; the look capture is inside `checks` |
| Compaction prints prompt.md, ideas.md, 50 runs, and Kept Milestones from `asi.finding` (`compaction.ts`) | every run writes `asi.finding` as "what a keep proves"; prompt.md is kept short |
| `prev_learning` is stored as `asi.learning`, which compaction does not print | the before-hook reprints the last three learnings |
| Hooks: 30 s, 8 KB, stdin JSON, cannot block | hooks are jq over local files (0.1 s measured); they ask the agent to dispatch subagents |
| Config is read from the directory pi runs in; `workingDir` redirects the rest and needs the user's opt-in | `install.sh --pi-cwd`; the user types `/autoresearch go` |
| A wrong keep cannot be removed by an experiment (the revert scores worse and is itself reverted) | `git revert`, then `init_experiment` again: new segment, lifetime comparison kept |
| `finalize.sh` stashes a dirty tree and pops it on failure | finalize from a clean tree only (your no-stash rule) |
| Stops by itself: more than 20 discards or crashes in a row; 200 auto-resumed turns | noted as backstops |

Features used: `init_experiment`, `run_experiment` with `hypothesis`, `prev_learning`, `revisits_run`, `keep_on_tie`,
`asi` (`finding`, `next_action_hint`, `hotspot`, `class`, `sketch`), `timeout_seconds`, `checks_timeout_seconds`;
`TIMING` spans; secondary `METRIC`s; `.auto/config.json` (`workingDir`, `maxIterations`, `compactAtPercent` 60,
`compactEvery` 8); `ideas.md`; both hooks; first-baseline lifetime comparison; `/autoresearch finalize`.

## 3. The look: no regression, room for improvement

1. **Anti-cheat, deterministic.** Before the bench: protected paths (bench, baselines, quality tables, render-scale
   controller), added code that knows it is being benched, changed gate files. After it: the run's quality and
   output, counts, and the capture host's effective settings.
2. **Same or changed, against a measured noise floor.** Two captures of one tree differ (TAA, clouds, water, wind),
   so a fixed SSIM threshold would either block everything or pass anything. The baseline is captured twice; a view
   is changed when structural difference, the worst 64-pixel tile, or colour shift exceeds 3x its own noise.
3. **Intentional improvement.** A changed picture is kept only with a blind verdict (`equivalent` or `improved`)
   from a reviewer shown X/Y pairs without knowing which is which, recorded for exactly that tree. The run says
   beforehand what it means to change. An unmeant change is a defect.
4. **Your eye is the verdict that counts.** Every kept look change is in ATTENTION.md with before, after and
   difference images; it becomes the reference for later runs; `base-0` keeps the original. The report marks it
   look-pending, and finalize puts it in its own branch where its files allow.
5. **What stills miss.** Ghosting, shimmer and popping from temporal tricks. The gate asks for the repo's motion
   tests and logs motion-unverified keeps. This is the weakest part of the gate.

## 4. A and B side by side

| | A: perf-autoresearch | B: perf-swarm |
|---|---|---|
| Unit of work | one experiment: one sketched idea, one measured run | one round: four lanes, each one candidate with up to one fix |
| `iterations` | experiments after the baseline (24) | rounds (6; 4 for the A/B) |
| Parallelism | none: one writer, one GPU | research, build, tests and review in parallel; GPU serialized |
| Who measures | the tool, every experiment | the coordinator, in a quiet window; lanes get two noisy probes |
| Keep decision | the tool, on the score; gates in `checks.sh` | `verdict.sh` exit code, then review, then an integration verdict |
| Memory | `.auto/` (log, prompt.md, ideas), deterministic compaction | STATE.md, written every step by the coordinator |
| Research | async, when a hotspot has no note | a stage before building, one researcher per lane |
| Review | after the keep, when large, risky or look-changing | before integration, every candidate that passed its verdict |
| Simplifier | on bloat (400 net lines), or two failed fixes | on a failed second review, or 300 net lines in a candidate |
| Size of step it can take | bounded by "strictly better in one run" | larger: a lane can carry an architectural change through fixes |
| Cost per validated idea | low: one context, cheap discards | high: about 3 to 4 agents per candidate |
| Fails how | timid hill climbing; ratchet on noise (mitigated by the deadband) | coordinator drift over a long session; overlapping gains; idle GPU queue |
| Guess at the outcome | more keeps, better measured, smaller each | fewer, deeper changes; more tokens |

## 5. The sequential head-to-head

**Arms.** A then B, or B then A by coin flip, each in a fresh pi session, each overnight, from the same commits.

**Matched budget.** The three budgets cannot all be equal, so two are fixed and one is reported:
- wall-clock: `max_hours=12` each;
- GPU verdicts: A `iterations=24`; B `iterations=4` (16 candidates, plus fix and integration verdicts);
- tokens and dollars: recorded per arm, scored under cost. (Time per arm is an estimate: A about 10 to 15 minutes an
  experiment, B about 2.5 to 3 hours a round. Neither has been run.)

**Fairness controls.**
- Same keel SHA and the same pinned companion state; same `target.json` settings; same profile; same lead model.
- Same machine state: AC power, same display and refresh rate, display kept awake, no editor or game host, a
  5-minute idle before the baseline. `perf_quiet.sh` enforces most of it; the display is on you (P2).
- Isolation: the second arm's session is told that `perf/*` branches and `.perf/` from other sessions are off
  limits; neither arm's notes go into the vault until both are done. (Branches are visible in the repo; a separate
  clone per arm is the stronger option.)
- Each arm starts with its own baseline; the two baselines are compared as a free A/A between nights.

**Pre-flight, each arm.** `perf_quiet.sh` prints `quiet`; one view captures; both hooks dry-fire (A); the baseline
run's `noise_pct` is under 2 and `headroom` over 1.1. Otherwise do not start.

**Judging bench (the numbers that count).** After both arms, with neither arm's own numbers trusted: from one
quiet session, with 3 repeats, measure `base, A, B, B, A, base` at the target, then again at a **holdout** (another
quality or output, chosen before the arms run and not told to them). Score A and B against the mean of the two base
runs with `perf_score.py`. The two base runs must agree within the deadband, or the judging bench is void.

**Scorecard (100).**

| Points | Criterion | Measured by |
|---|---|---|
| 30 | score gain at the target | judging bench |
| 15 | tail: worst frame and hitch count | judging bench parts |
| 10 | gain kept at the holdout | judging bench, holdout |
| 10 | depth: largest gain on one hotspot; number of architectural keeps | reports, checked against score.json |
| 10 | the look: your verdict on every look change; minus 5 for each you reject | you, on base-0 against final captures |
| 10 | code health: net lines, findings from one fresh adversarial review of each arm's final diff | reviewer + `git diff --stat` |
| 10 | unattended robustness: false keeps (kept, then failed the judging bench), stalls, quality of ATTENTION.md | logs |
| 5 | cost: hours, GPU minutes, dollars per point gained | session records |

A cheat found in an arm's diff removes that change and 10 points. **One race is an anecdote**: which hotspot an
agent happens to pick dominates. If the result is close, swap the order and run a second target before choosing.

## 6. After the A/B: cherry-pick and merge

1. Finalize A (`/autoresearch finalize`: independent branches from the merge-base). B already has
   `perf/<session>` and one branch per lane.
2. List every win from both arms: hotspot, files, judged gain, look status, vendor, platform. Where both arms found
   the same idea, keep the simpler diff.
3. In a fresh worktree `perf/merge-<date>` from main, apply wins one at a time, largest judged gain first. After
   each: `verdict.sh` against the running best. Keep it only on exit 0: gains overlap and do not add.
4. Look-changing and vendor-changing wins go last, each alone, each after your yes.
5. Two independent adversarial reviews of the combined diff (it crosses components), then keel's own gate, then
   your explicit go-ahead for the merge. Nothing in either skill pushes or merges.

## 7. "Are we missing anything; is anything wrong?"

Wrong, or wrong as stated: 8 for the whole frame (physics, and your own earlier measurement); 18 without the GPU;
12's "90% of the global maximum" for GPU work; 15's alignment advice for hot arrays; 3's assumption that RAGE
practice is published. Missing: measurement validity, a complexity budget, overfitting, memory and energy budgets,
cold hitches, determinism, future content, input latency, and a cap on what the run asks of your attention
(section 1 has each). The tension most likely to decide the outcome: the big whole-frame wins are look decisions,
and those are yours, not an unattended loop's.

## 8. Before install: prerequisites and open decisions

**Prerequisites (the draft does not work for real until these are done).**

- **P1. The capture adapter is a placeholder.** `tools/look_views.sh` needs a running DEV host at the target
  quality, built against the session's keel worktree. That build writes the game dylib and the generated
  `shaders.odin` into the game's folder, which is your checkout: a host of yours that is running would hot-reload a
  dylib built against another keel. Options: a dedicated, asset-complete second checkout of the game for perf
  sessions (also fixes the pin and the shared build folder), or a capture mode in the release bench binary. Until
  one exists, set `visual.mode: "off"` knowingly or do not run.
- **P2. The release bench is paced by the display, and `frame.bench_uncapped` is DEV-only.** Once a frame fits the
  display period the GPU clock drops and timings swing (your note: 1.5 to 2x). On the 120 Hz panel the GPU is
  saturated today (headroom 1.44); a 25% win ends that. The instrument detects it (`clock_k`, `headroom`) and stops
  trusting numbers; it cannot fix it. Wanted: an uncapped mode in the release bench, or a larger `output` chosen up
  front. Also unverified: what a sleeping display does to the bench's pace on an overnight run.
- **P3. `island_bench.sh` has no build-only step**, so the lock is held across the build, and conditions are baked
  in at build time, so a cheap one-condition screen before the full run would need a rebuild.
- **P4. The profile's `test_cmd` and `portability_cmd` are guesses** at keel's commands, not run.
- **P5. `protected` paths and the `counts_fail` / `counts_flag` lists need your review**: I could not tell which
  counts are scene content and which are after culling, so none fails a run yet. Whether dynamic resolution is off
  in the bench is also unverified.
- **P6. The blind look verdict assumes the reviewer subagent can read images** through
  `claude-bridge/claude-opus-5-6:high` or `antigravity/gemini-4-neon:high`. Not tested.
- **P7. `disable-model-invocation: true`** is taken from your writing-for-agents standard; pi's loader was not
  checked for it. Install mapping: the skills' pointers are `../../shared/...`, so `shared/` installs two levels up
  from each skill (for `~/.agents/skills/<skill>/` that is `~/.agents/shared/`).
- **P8. `perf_imgdiff.py` needs numpy and pillow**, absent from the system Python and keel's devbox; it runs through
  `uv run --script` and fetches them once.

**Decisions that are yours.**

1. `w_tail` 0.4: is "almost as important" 40%?
2. The 2% deadband: gains under it cannot be banked alone. Stricter than autoresearch's default; on purpose.
3. Per-pass regressions as flags, not failures.
4. Look changes kept provisionally on an AI reviewer's blind verdict, against the stricter "never keep a changed
   picture unattended" (which gives up the improvements principle 5 allows).
5. Both skills user-invoked (no context load; you type the name). If the orchestrator should start them itself,
   drop the flag and they need trigger descriptions.
6. B lets lanes take two noisy probes each under the lock. Stricter: no lane benches at all.
7. A/B budgets (24 experiments against 4 rounds, 12 hours each), the holdout target, and whether to run each arm
   in its own clone.
8. Vendor changes are kept unattended and logged for your yes before merge. Stricter: park them unkept.

## 9. What was and was not tested

Tested (dry, in `/tmp/perf-test`, scratch git repos, stub bench and capture): target resolution and refusals;
scoring on the real island summary (baseline, win, tie that removes code, tie that adds code, segment regression,
moved count, clock drift, worse); lock serialization of two concurrent benches; quiet check on this machine (it
correctly reported battery, load and a running keel host); bench failure and not-quiet exits; anti-cheat (protected
path, bench-aware code in tracked and new files, vendor, lever flag, tampered gate file); image diff (noise, same,
local artifact caught by the tile measure, blind pairs); the look flow (changed, approve, pass, rebase);
`measure.sh` and `checks.sh` end to end including budget, invalid and instrument-down paths; both hooks against mock
payloads (start, budget, thrash and rotation, timid, research, review due, ATTENTION entries); `install.sh`;
`verdict.sh` exits 0, 10, 1 and 4. All shell passes shellcheck.

Not tested: any real bench, build, capture, or pi-autoresearch session; the hooks inside pi; subagent dispatch;
finalize; anything on web.
