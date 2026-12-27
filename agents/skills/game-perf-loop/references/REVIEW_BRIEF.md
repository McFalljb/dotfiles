# Adversarial Code Review Brief Template

Dispatch `deckhand.reviewer` (cross-provider from worker) with every `<...>` filled.

```markdown
# Adversarial Perf Review: <slug> (Round <r>)

- **Worktree / Diff:** `<lane_worktree>` (`git diff <base_sha>..<candidate_sha>`)
- **Target bottleneck:** `<target_kind>: <target_name>` (baseline `<baseline_ms>` ms, predicted `<predicted_ms>` ms)
- **Worker scorecard:** `<session_dir>/lanes/r<r>-<slug>-scorecard.json` (inspect all flags!)
- **Principles:** `<skill_dir>/references/PRINCIPLES.md` and `<skill_dir>/references/QUALITY_AND_ANTICHEAT.md`

## Review Checklist (read-only)
1. **Correctness & safety:** lifetime/memory bugs, race conditions, stale state, edge cases across day/night/rain/snow transitions, scene reload, or camera snaps.
2. **Visual quality bar:** will this cause blur, pop-in, missing grass/foliage/props/particles, shadow acne, banding, ghosting/shimmer in motion, or broken weather? Note intentional improvements or harmless minor shifts separately from regressions.
3. **Anti-cheat & quality levers:** any disguised quality downgrade, bench detection, or missing invalidation on quality/resolution/weather change?
4. **Memory & cache hygiene:** if a cache/pool was added, verify all 4 cache-gate lines (hard cap, invalidation, miss/tail cost, no unbounded growth).
5. **Real win vs complexity:** does the change match the claimed bottleneck class (`arch`/`struct`), or is it complex micro-churn that should be simplified or dropped?
6. **Test discipline:** are any added tests fast (<1s), free of raw sleeps, and actually testing the invariant (not tautological)?

## Output Format
- **Verdict:** `APPROVE` | `CHANGES_REQUESTED` | `REJECT`
- **Findings:** ranked `P0` / `P1` / `P2` with exact `file:line`, failure scenario, and concrete fix.
- **Visual risk:** `none` | `expected-improvement` | `minor-acceptable` | `needs-look-review` | `regression-risk`
```

*(For the Blind Quality-Bar Look Reviewer prompt on visual exit `4`, use the template in [`QUALITY_AND_ANTICHEAT.md`](QUALITY_AND_ANTICHEAT.md).)*
