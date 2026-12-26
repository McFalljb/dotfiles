# The look gate and the anti-cheat gate

What a perf change must leave untouched, and how a change to the picture is judged when nobody is watching. Both perf
skills enforce it with `bin/perf_anticheat.py`, `bin/perf_score.py` and `bin/perf_visual.sh`; reach for this file
before a change that can move a pixel, when a gate refuses a run, and when briefing a look review.

## Anti-cheat

A win counts only when the same pictures of the same world cost less. **Cheating** is any gain that comes from the
measurement instead: a smaller or easier workload, a lower effective quality, or code that knows it is being timed.

**Refused before the bench runs** (static, `perf_anticheat.py`):

- a change to a `protected` path: the bench and its scripts, the baselines, the quality and platform tables, the
  render-scale controller, the capture tools;
- an added line that knows the bench (`anticheat.fail_patterns`): a branch on a bench flag or a bench variable;
- a session gate file (`measure.sh`, `checks.sh`, `target.json`, the hooks) whose checksum left `gate.sha256`.

**Refused after the bench** (dynamic, the score's gates in [TARGET.md](TARGET.md)):

- the run's quality or output differs from the target's;
- a count in `counts_fail` moved; the capture host's effective settings differ from the reference's
  (`settings.json`, when the capture adapter writes one).

**Flagged** (kept if everything else passes, sent to ATTENTION.md and to the reviewer):

- an added line near a quality lever (`anticheat.flag_patterns`: render scale, level-of-detail and cull distances,
  frame caps), a vendor path, a count in `counts_flag` that moved, one pass slower while the frame is faster.

A flag is a question the diff must answer: fewer instances drawn is a win when they were hidden and a cheat when they
were visible. Say which in the run's description; the look gate and the reviewer check it.

## The look gate

### Reference and noise floor

Two captures of one tree are rarely identical (temporal anti-aliasing, moving clouds, water, wind), so **same** is
measured against that. At the baseline `perf_visual.sh baseline` captures the fixed views twice: the first is the
**reference**, and the difference between the two is the **noise floor**, per view. `base-0` keeps the session's
first reference for the user's final comparison.

### Same or changed

`perf_visual.sh check` captures the candidate's views and compares each with the reference on three measures:
structural difference over the whole image, the worst 64-pixel tile (a local artifact a mean hides), and mean colour
shift. A view is **changed** when a measure exceeds the larger of `noise_mult` x its noise and its floor. All views
same: the gate passes and nothing is logged.

### Verdict on a change

A changed picture is kept only with a verdict of `equivalent` or `improved` for exactly that tree:

1. **Say what you meant.** Before the run, an experiment that should change the picture says so in its description:
   what changes, where, and why it is the same or better. A change to the picture that was not meant is a defect:
   find it.
2. **Get a blind verdict.** `check` writes each changed view as a blind pair (`blind/<view>.X.png`, `.Y.png`; the
   order is in `key.json`, which the reviewer is not given) and a x8 difference image. Dispatch `deckhand.reviewer`
   (model from `target.json` `.models.look_reviewer`, one that reads images) with the
   brief below. Unblind with `key.json` yourself.
3. **Record it.** With the candidate change applied (after a failed check, `git apply <run>/change.patch`):
   `perf_visual.sh approve <target> <run> equivalent|improved <model> "<the reviewer's one-line reason>"`, then
   measure again (perf-autoresearch: `run_experiment` with `revisits_run`).
4. `regressed`, `different-unclear`, or a reviewer who preferred the reference: the change is not kept. Log nothing;
   the run's record says why.

A kept look change is logged (`visual` in ATTENTION.md) with the before, after and difference paths, becomes the new
reference (`perf_visual.sh rebase`), and is flagged look-pending in the final report. **The user's eye is the verdict
that counts**: a reviewer's `improved` only lets the session continue. Keep a look change in its own commit and files
where possible, so it can be dropped without the wins beside it.

```markdown
# Blind look review: <session> run <n>

Two captures of each view of a game, X and Y, from two builds, plus a difference image (x8). You are not told which
build is which. Views: <paths to blind/*.X.png, *.Y.png, *.diff.png>.

The look these must hold: <one paragraph from the game's art direction>.

For each view answer: what differs, and where (name the region); is the difference visible at normal size without
the difference image; which of X or Y is closer to the look, or are they equivalent.
Look hardest at: silhouettes and thin geometry, shadow edges and contact, fog and distance haze, water and foam,
foliage density and cut-out edges, banding in sky and gradients, noise or dither patterns, missing objects.

Verdict per view, then overall: `equivalent` | `X better` | `Y better` | `different-unclear`, with one line of
reason. Do not guess which build is newer or faster.
```

### What stills miss

Changes that spread work over frames (reprojection, slicing, lower-rate updates) fail in motion: ghosting, shimmer,
popping, lag behind the camera. For those the still views are necessary and not enough:

- run the repo's motion and temporal tests in `checks.test_cmd`'s scope;
- say in the run's description what was checked in motion and how;
- log it (`visual`) as motion-unverified when no test covers it. The final report lists every such keep.

### The capture adapter

`visual.capture_cmd` is the profile's: it starts a capture host of the candidate at the target's quality, writes
`<view>-<hour>.png` for each of `visual.views` x `visual.hours` into `{shot_dir}` (and `settings.json`, the host's
effective quality table, when it can), and stops every process it started. It runs under the machine-wide lock. With
no working adapter the look gate cannot pass and no run is kept: `visual.mode: "off"` in target.json is the user's
to set, and logs every keep as look-unverified.
