# Verification handbook

Start with a sentence a caller could dispute: **given this state, after this action, what must change, and what must stay the same?** Write it from requirements before reading the implementation. Include errors and visible side effects. If the answer is ambiguous, settle it before encoding today's behavior as the rule.

## Choose the smallest check that can expose the fault

| Risk | Check | What to look for |
|---|---|---|
| One known boundary or regression | Direct example at the public API | The wrong result or effect on the broken revision |
| Many inputs, one rule | Generate inputs and assert 1–3 properties | Include edges explicitly; count cases that satisfy each precondition |
| History matters | Compare real operations with a simple reference after every step | Enumerate short histories; use stateful generation for longer ones |
| Arithmetic, packing, policy | Sweep a small domain or ask a solver for a counterexample | Match actual widths, signedness, overflow and preconditions |
| Ordering, races, crash recovery | Explore a single protocol rule under different schedules | Replay traces against the implementation or validate its traces in CI |
| Components can agree in isolation but fail together | Exercise a real user journey across the suspect boundary | Observe the durable or user-visible result, not mock calls |

Pick a property with an independent answer. A codec round-trip can miss matching bugs in both directions; add a known wire value if compatibility matters. For idempotence, compare effects as well as return values. When exact output is costly, change the input in a way that predicts a relation: permuting a list must not change its minimum. Include empty input separately if it has a different contract.

Put cheap internal invariants at the write site. Run more expensive `check()` verifiers automatically in tests and simulations. Neither replaces the caller's view: a queue can have a valid size and still return the wrong item.

## Worked example: a bounded FIFO queue

**Contract.** Capacity is two. `push(x)` appends and returns `ok`, or returns `full` without changing the queue. `pop()` removes the oldest item, or returns `empty` without changing the queue. `size()` counts pending items.

Use a plain list as the reference, not a second ring buffer. Enumerate all sequences of length 1 through 4 over `push(A)`, `push(B)`, `pop()` (120 histories). Start each with a fresh queue and list. Include invalid attempts; generating only legal moves never tests refusal.

```text
for each action in a history:
    if push(x) and list length < 2: append x; expected = ok
    else if push(x):                expected = full
    else if list is empty:          expected = empty
    else:                           expected = remove first list item
    actual = apply action to real queue
    assert actual == expected and queue.size() == list length
    queue.check()     # e.g. head in range, 0 <= count <= capacity
```

- **Always:** check the result and size after every action. Observe hidden changes by following a refusal with reads.
- **Sometimes:** across the run, require nonzero counts for empty pops, full refusals, successful pops after refusal, and successful pushes after freeing a full slot. Count actual outcomes in the same history. A run with no refusals is not evidence about refusal handling.

**Make it fail.** Deliberately overwrite the oldest slot on a full push while still returning `full`. Size and status stay correct. A failing history might include an initial empty pop. Delete it, then try deleting each remaining action. The shortest witness for this fault through this API is:

| Action | Expected | Faulty |
|---|---|---|
| `push(A)` | `ok` | `ok` |
| `push(B)` | `ok` | `ok` |
| `push(B)` | `full` | `full` |
| `pop()` | `A` | `B` |

It takes two writes to fill, one refusal to corrupt and one read to expose it. Reject **before** writing, then replay the witness and rerun all 120 histories with the reachability checks. Keep the witness as a replay input if the fast check won't always cover it. Depth four does not establish correctness after repeated wraparound.

For larger lifecycles, start with 2–3 objects and depth 2–4 in a compiled test. Add a second owner or a reused identifier when aliasing matters. If the shortest interesting trace no longer fits, seed that prefix or generate longer histories rather than dropping the reachability requirement.

## Bind formal checks to real code

For a byte-sized counter, suppose increment must saturate at 255. Ask an SMT solver whether **any** byte makes the candidate result differ from `min(255, x + 1)` computed in wider arithmetic. Wrapping addition gives `x = 255`: actual `0`, expected `255`. Check that the assumptions admit 255. A solver finding no counterexample covers only the encoded formula; compare the real function against the wider reference for all 256 inputs in CI. For this small a domain the sweep alone usually suffices.

For concurrency, model one rule, such as “an acknowledged write survives restart.” In Quint or TLA+, distinguish pending from durable writes, allow crashes between steps and require a trace reaching acknowledgement, crash and readback. Map each step to a real operation or scheduling hook. Replay that trace in CI and compare the read value, or check recorded implementation events against legal model transitions. Fail on unmapped events or zero traces. Record bounds and excluded failures. If tooling is unavailable, enumerate the small schedules you can drive and report the gap; a detached spec is not a test.

## Spend integration time on real risks

Choose journeys by consequence, likelihood and what smaller checks cannot see. For a changed persistence boundary, use an isolated temporary store and the real serializer and storage adapter. Write through the public API, wait for acknowledgement, restart against the same store and read through a new client. Assert the exact value. A clean restart tests reopening, not crash durability: to claim the latter, force termination at the intended boundary in an isolated test process and verify it occurred. Clean up even on failure. Keep a short critical journey blocking on affected platforms; leave input permutations to cheaper checks.

## Keep failures reproducible and the fast path useful

- Record the exact revision (plus any local patch), platform, tool versions, command/filter, seed, bounds, clock or schedule, and expected versus actual result. Save the concrete input or event trace: generators change. Remove chunks, then individual steps and simplify values while preserving the **same** failure. Replay on broken and fixed code. A surviving mutant calls for checking reachability first, then the assertion.
- Target **under 1 minute locally, under 5 minutes in PR CI**. Start with 20–32 generated cases plus fixed edges; adjust to observed faults. Use virtual time or tiny injected timeouts (e.g. 20–50 ms), never raw sleeps. Wait for events, not elapsed time.
- Keep bounded regressions deterministic. Put large exhaustive sweeps, long fuzz runs and full mutation matrices in nonblocking deep or nightly jobs. Promote minimized failures into the fast tier.
- Lint for raw sleeps, use CI cache restore keys, build once then shard, and show the five slowest tests. Use generous timeouts for hangs (e.g. 30 s per test, 10–12 min per PR job), not as speed assertions. Track runtime, suite size and faults caught rather than a coverage quota.

## Prove a test is redundant before deleting it

List each old test's distinct guarantees and known faults. With both checks present, run old and replacement separately against each historical bug or targeted mutation on the **same revision, blocking tier and platforms**. Confirm each fails for the intended reason and both pass without the fault. For the queue, a size-only check misses the overwrite; a history check that catches it but never exercises empty pops cannot replace an underflow test. Keep unique cases and anything whose replacement is unverified. A nightly check cannot replace a PR gate.

Remove proven duplicates in the same change. Inspect `git diff --stat` and report test-count and runtime deltas under comparable conditions. Never weaken bounds or quarantine failures. On the exact final revision, rerun the narrow affected filter and confirm exit zero **and** the intended tests actually ran (nonzero, not skipped). Report the command, revision, platform, counts, duration and outstanding CI checks. Don't carry a green result across edits or platforms.
