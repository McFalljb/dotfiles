---
name: verification-audit
description: "Use when designing checks for a non-trivial contract or pruning a slow, brittle or redundant test suite."
version: 6
created_by: agent
status: active
locked: false
pinned: false
usage_count: 0
last_used_ts: 0
---

# Verification audit

The [testing standard](https://github.com/McFalljb/dotfiles/blob/main/testing.md) is the complete, standalone policy for repository adoption. Adopt it only on explicit request. For an audit, use the [verification handbook](handbook.md) beside this file as a worked companion for method selection, speed budgets and pruning evidence.

1. **Write the contract.** Before reading internals, use requirements to name the public action, expected result, side effects and what must survive refusal. Reproduce reported bugs first.
2. **Choose a check.** Name the fault it should catch. Use a direct example, general property, small reference comparison or a real integration journey where the risk crosses components. Bind formal checks to implementation traces or outputs in CI. Put cheap invariants at writes; run expensive `check()` verifiers automatically in tests and simulations.
3. **Show it works.** Require both safety (`always`) and evidence the important paths ran (`sometimes`). Get a failure on the bug or a deliberate mutation for the intended reason. Shrink to a replayable witness, remove the mutation or fix the bug and show green.
4. **Prune only with evidence.** Match old guarantees and faults against the replacement on the same blocking tier and platforms. Delete proven duplicates in this change; keep uncertain cases. Compare counts, runtime and `git diff --stat`.
5. **Verify and report.** Run the narrowest relevant lint, type and test filters on the final revision. Confirm exit zero and a nonzero count of intended tests run, not just discovered. Report revision, platform, exact commands, counts, duration, red/green evidence and gaps. Leave broad sweeps to CI unless cross-cutting risk warrants them.

## Error Recovery

- **No tests ran:** List tests in the affected file or package, correct the path or name filter and rerun it. If the intended test is still missing or skipped, report it as unverified.
- **Mutation survived:** Confirm the changed branch ran, then strengthen the assertion and retry the mutation.
- **Build contention:** Isolate the affected package and report the bottleneck separately.
- **Formal tools unavailable:** Run a bounded sweep and state what it did not cover.
