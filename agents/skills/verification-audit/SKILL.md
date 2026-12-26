---
name: verification-audit
description: "Design high-signal invariants, property/small-scope/SMT checks, and prune slow or redundant example tests using the modern verification handbook."
version: 4
created_by: agent
status: active
locked: false
pinned: false
usage_count: 0
last_used_ts: 0
evidence: "Deckhand telemetry showed build.sh test p50 regressed +995% (7s -> 78s) and tdd skill had 0 uses; aligns skills with updated AGENTS.md Verification & Testing rules."
---

# Verification Audit & Test-Suite Pruning

Use this skill when designing verification for a non-trivial change or shrinking a slow, bloated, or brittle test suite (replaces generic example-heavy TDD). Reference `~/workspace/Notes/Library/Software/Systems-and-Engineering/sources/modern-verification-handbook.md` for deeper patterns.

1. Read the requirements/docs first (before implementation internals) and verify the public contract or invariant in writing so tests check observable boundaries rather than mirroring private helpers.
2. Put invariants in production code first: add O(1) write-site assertions or a `check()` verifier invoked automatically by tests and simulations.
3. Choose the strongest, smallest oracle for the domain:
   - Pure math, bounds, bit-packing, or policy rules: tiny SMT proof (Z3) or exhaustive small-domain sweep.
   - Tricky stateful lifecycles (caches, undo/redo, queues, eviction): compiled small-scope exhaustive search over 2–3 objects to depth 2–4 against a simple reference twin + `check()`.
   - Behavioral contracts: 1–3 general properties (round-trip, idempotence, refusal-preserves-state, metamorphic relations) paired with `always` safety and `sometimes` reachability counters.
   - Concurrency or crash recovery: tiny single-aspect, CI-bound Quint/TLA+ spec with trace replay or validation (never unbound write-once specs).
4. Prove the check has teeth: assert it fails on the real bug or kills a deliberate mutant, and shrink any failing sequence to minimal steps before pinning.
5. Prune subsumed bloat in the same change: verify the stronger invariant/property catches every fault the old examples caught on the same blocking tier and platforms, then delete the redundant example tests (`git diff --stat` to confirm net reduction; never weaken bounds or quarantine failures).
6. Run only the targeted test filter covering what you changed (e.g. `odin test <pkg> -define:ODIN_TEST_NAMES=<name>` or `npx vitest run <file>`) and verify exit 0; leave full suite sweeps to CI and report runtime/count deltas plainly.

## Error Recovery
- If a mutant survives a new property or test, strengthen the oracle or add a `sometimes` reachability assertion rather than stacking duplicate examples.
- If a full test suite is slow (e.g. build/test lock contention), isolate the single package/test filter first and log suite runtime regressions as a separate cleanup item.
- If formal tooling (Z3/Quint) is unavailable in the environment, fall back to a compiled small-domain exhaustive sweep and note the gap.
