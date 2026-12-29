# Modern high-signal, low-footprint verification

The goal is to catch consequential faults with checks people can afford to run, understand and maintain. A test that executes every line can still accept the wrong answer. An agent that reads a buggy implementation and writes matching expectations can turn that bug into a requirement. Start from the caller's contract instead. Name a plausible fault, then demonstrate that the check rejects it.

Count the cost of building, running, debugging and updating a check. One public example can settle a boundary dispute. One property can replace a table of similar examples. Neither can tell you whether two real components agree unless you exercise the boundary between them.

**Changing code?** Use [Repository checks](#repository-checks) and the [acceptance criteria](#acceptance-and-review). **Adopting this policy?** Follow the [adoption steps](#adopt-this-standard) only on explicit request. Reading this document does not authorize edits.

## Repository checks

This section records **current evidence**. The rules and budgets below are **policy**, not claims about what this repository already enforces.

- **Prerequisites:** Not yet recorded. Include tool versions, services, fixtures and safe setup requirements.
- **Coverage and gaps:** Unverified. Name the behaviors and platforms covered, exclusions, missing checks and policy targets not yet enforced.

| Scope and tier (local, blocking CI, deep) | Platform and working directory | Exact command and filter | Last evidence (revision, result, counts, duration) |
| --- | --- | --- | --- |
| Not yet mapped | — | — | Not run |

## Adopt this standard

1. Inspect contributor instructions, existing testing policies (including case variants such as `TESTING.md`), build manifests, test discovery rules, scripts and CI jobs. Trace each command to what it actually selects, on which platforms and whether it blocks a merge.
2. Merge into the existing policy in place, preserving its path, local instructions and stronger requirements. If none exists, copy this document to `testing.md` at the root. Resolve conflicting requirements with the maintainer; don't create competing policies.
3. Fill in **Repository checks** with the actual local and CI commands for lint, types, builds and tests where applicable. Include a concrete narrow filter and how to replay a failure. Validate safe, representative checks and confirm the intended tests ran. Label commands found but not run, failures and unknowns honestly; never guess a command or infer a pass from configuration.
4. Add or update this pointer in the root `AGENTS.md`, adjusting the path and casing. On repeat adoption update existing sections and the pointer in place. Don't duplicate text or churn evidence just to record another visit. Unchanged inputs should produce no diff.

```markdown
Before changing code, read [the testing standard](testing.md). Follow its local commands, verify the affected behavior and report evidence and gaps.
```

Adoption is documentation work. Don't install tools, deploy, change gates or rewrite the suite. Report missing prerequisites and proposed follow-ups instead.

## Nine portable rules

1. **Put invariants in code.** Assert cheap facts at writes; run expensive `check()` verifiers automatically in tests and simulations.
2. **Buy the most certainty per unit of work.** Prefer cheap proof or exhaustion, then general properties, over piles of similar cases.
3. **Check the caller's contract.** Observe results, errors, state and effects, not a mirror of internal calls.
4. **Write the spec first.** Derive expectations before reading internals. Show red on the bug or a deliberate fault, then green without it.
5. **Demand reachability.** Pair what must *always* hold with what must *sometimes* happen, including refusal and recovery.
6. **Test histories, not just actions.** Compare bounded sequences against a simpler independent reference, step by step.
7. **Connect models to code.** Keep protocol models to one aspect and bind their traces to the implementation in CI.
8. **Use relations and counters for fragile outputs.** Predict what a controlled input change should do and count whether the relevant work actually happened.
9. **Keep the smallest useful evidence.** Pin minimized failures. Prune only proven overlap on the same tier and platforms. Track trends, not quotas.

## Six layers: choose the cheapest adequate signal

These are options, not six mandatory suites. Start with the cheapest layer that can see the fault. Add another only for a distinct risk. Keep direct examples for specific boundaries, compatibility values and reported regressions.

### 1. Parse once and model invalid states out

Validate untrusted inputs where they enter. Pass a validated value inward rather than repeating checks at every caller. Represent a request as *pending*, *succeeded with a result* or *failed with an error* instead of independent flags that allow impossible combinations. Use types where available, otherwise a checked constructor and a small set of transitions. Test malformed inputs and refusal effects at the boundary. Types alone don't validate bytes read from disk.

### 2. Check invariants where state changes

Put constant-time assertions next to writes, at the point where the invariant must hold again. A free count stays within capacity; an item cannot have two owners. Have tests and simulations automatically invoke a full `check()` for more expensive facts such as agreement between indexes. Don't rely on assertions that disappear in release builds for input validation.

Pair **always** (no double allocation) with **sometimes** (two callers actually contend, one is refused, and a later retry succeeds). Count actual outcomes, not generated intentions. A generator that discards all contested requests can make a broken allocator look perfect.

### 3. Exhaust small domains or ask for a counterexample

For a saturating byte increment, compare the real function on all 256 inputs with `min(255, x + 1)` in wider arithmetic. Wrapping at 255 is easy to miss by sampling. For larger discrete domains, ask an SMT solver such as Z3 or Bitwuzla whether any input makes the implementation's bit-vector expression disagree with the specification.

Match widths, signedness, overflow and preconditions. Confirm the assumptions admit meaningful inputs, especially boundaries. Pin the solver version and budget each query (start with 5 seconds). A timeout, `unknown` or unavailable solver **fails a required proof gate**. A bounded sweep can aid diagnosis, never substitute for that gate.

An unsatisfiable counterexample query proves only the encoded claim. Compare real outputs in CI. A discrete proof doesn't cover floating-point rounding, compiler behavior or foreign calls. Test those boundaries directly. For changing user experiences, check observable interactions rather than formalizing incidental layout.

### 4. Generate inputs and compare independently

- **Property:** assert a general law such as idempotence, including side effects. Generate explicitly at and around edges; count cases satisfying each precondition.
- **Differential or model-based check:** compare the implementation to a simpler reference twin, not a second copy of its algorithm. Start with 2–3 objects and histories of depth 2–4 in a fast loop. Include illegal attempts, reused identifiers and conflicting owners. Seed a longer prefix or generate longer histories if recovery is unreachable.
- **Metamorphic check:** when an exact answer is costly, predict a relation between runs. Permuting a list must preserve its minimum. Define empty input separately. A relation can admit a constant wrong answer, so include an independent anchor. A codec round trip alone can hide matching bugs in both directions.

### 5. Model one protocol rule and check real traces

For “an acknowledged write survives restart,” start with one writer, one key, one write and at most one crash. Distinguish pending and durable writes. Allow crashes between steps and require a reachable acknowledgement → crash → readback trace. Explore the schedules directly or model just this rule in TLA+ or Quint. Bind the model to code in CI in one of two directions:

- **Replay (model → code):** drive real operations in the modeled order, force the crash at the selected step and compare the observed acknowledgement and readback with the model's predictions.
- **Trace checking (code → model):** record real operations, results and ordering. Require a legal sequence of model transitions that explains the entire trace, not just each event in isolation.

Fail on unmapped events, mismatches or zero relevant traces. Prefer existing events or small test hooks over invasive tracing that changes scheduling. Record bounds and excluded failures. Conformance of sampled traces is not proof of every execution.

### 6. Simulate deterministically, then cross the real boundary

For long interactions, control the clock, randomness, task or message order and injected faults from a recorded seed. Explore lost replies, retries, reorderings and restarts at meaningful steps. Check invariants after each step. Save the actual choices and events as well as the seed; generators change. Shrink and replay failures.

Keep a thin **real journey** blocking on affected platforms where a simulator could be wrong. Choose by impact, likelihood and what smaller checks miss. For persistence, write through the public API with the real serializer and adapter, await acknowledgement, reopen the same isolated store and read through a new client. Assert the exact value. To claim crash safety, force and verify termination of an isolated process at the intended boundary; a clean restart tests only reopening. Clean up even on failure.

## Decision matrix

| Risk | Primary check | Complement | Avoid relying on |
| --- | --- | --- | --- |
| Schemas and codecs | Parse valid and invalid inputs; round-trip canonical values | Known wire bytes and compatibility fixtures | Encoder and decoder agreeing with each other |
| Math and bit packing | Exhaustion or SMT against wider arithmetic | Real boundary values, rounding and foreign-call checks | Random happy paths or ideal numbers alone |
| State machines | Bounded histories against a reference twin | Write assertions, refusal and recovery counters | Only legal actions from a fresh state |
| Concurrency and interprocess communication | One protocol rule with CI trace checks | Seeded schedules and a real process handoff | Sleeps or a detached model |
| Permissions and policy | Enumerate roles, resources and actions against an independent decision table | Default denial and absence of forbidden effects | Reusing production predicates as expectations |
| Transactional business APIs | Check conservation and retry effects against a simple ledger | Lose a reply after commit; retry against a real transaction boundary | Return codes without checking durable effects |
| Persistence and migration | Upgrade a real fixture from the oldest supported version and read it back | Interrupt migration, reopen and verify the specified recovery outcome | Fresh databases and clean shutdown alone |
| UI and rendering | Check semantic state, layout relations and draw counts | A small set of real interactions or stable visual references | Large incidental snapshots or counters alone |
| Physics | Compare a simple scene with a known solution and stated tolerance | Symmetry or conservation where applicable; count contacts | Exact floating-point equality across platforms |
| Ranking | Check ordering and tie rules on a small independent reference | Permute input where order should not matter; count eligible candidates | A single golden list with accidental tie order |

## Recipes in familiar stacks

Use the repository's existing runner. These are examples of what to measure, not required dependencies or commands.

| Stack | Example | Optional tools |
| --- | --- | --- |
| TypeScript / Node / UI | Control two promises. Resolve the older request last, confirm both completed and check the UI still shows the newer result. | fast-check for request sequences; Playwright for a real browser journey. |
| Python | Compare shopping-cart edits with an integer-cents ledger after each step. Shrink a failure to a short sequence and replay it. | Hypothesis for stateful generation and shrinking. |
| Rust | Compare handle histories with a reference map. After slot reuse, a stale handle must not mutate the new owner. | proptest for histories; Kani for bounded checks of the handle logic. |
| Go | Use channels to cancel before and after commit. Check the documented result and count durable writes. | rapid for operation sequences; Go race detector for data races on executed paths, not transaction correctness. |
| C / C++ | Exhaust a packed field against wider arithmetic. Check known layouts and malformed buffers at the public decoder. | libFuzzer for decoder inputs; AddressSanitizer for memory errors, UndefinedBehaviorSanitizer for undefined operations, ThreadSanitizer in a separate race-checking build; CBMC for bounded C assertions. |
| Odin | Replay a seeded scene at a fixed timestep. Count contacts and compare a simple collision with its expected outcome within tolerance. | Odin's native test runner for a headless simulation; a real frame on the target renderer for a smoke check. |

## Worked example: one shared slot

**Contract.** A claim on an empty slot succeeds. Any claim while occupied returns `busy` without changing ownership. Only the owner can release it; other releases are refused without effect.

Use a reference owner (empty, A or B), starting empty for each history. Try all 340 histories of one to four actions from `claim(A)`, `claim(B)`, `release(A)`, `release(B)`. Compare each result with the reference transition. Require nonzero counts for refused releases and for a busy refusal followed in the same history by a successful owner release and a new claim.

```text
claim(A) → ok     claim(B) → busy     release(A) → ok     claim(B) → ok
```

Deliberately assign B while returning `busy`. A status and occupancy check at the second step still passes. The third step now refuses A: **red**. Remove the last action and the failure remains; removing any of the first three loses this witness. Restore refusal before assignment. Replay those three steps, then all 340 histories with reachability checks: require **green**. The fourth step demonstrates recovery. This bound says nothing about longer histories or simultaneous calls.

## Keep the fast path deterministic and slim

Target **under 1 minute locally** and **under 5 minutes in pull request CI**. Improve an existing suite in this order:

1. **Remove runner waste first.** Measure setup, build and test time separately. Require CI cache restore keys. Build once, then shard. Use virtual time and wait for events. Lint against raw test sleeps. Use test-runner timeouts to catch hangs, not as speed assertions. Solver queries have separate budgets. List the five slowest tests in the run footer.
2. **Prove overlap, then prune.** Map each old guarantee and fault to its replacement. On the same revision, blocking tier and platforms, run both checks separately: both must fail for the intended reason on the historical bug or mutation and pass without it. Delete proven duplicates in this change; keep unique or uncertain cases. Compare test counts, runtime and diff size under comparable conditions. Never weaken bounds, quarantine failures or replace a blocking check with a nightly one.
3. **Separate depth and track trends.** Start fast checks with fixed edges and 20–32 seeded cases; adjust to observed faults. Reserve long sweeps, fuzzing and full mutation runs for nonblocking deep or nightly jobs. Promote minimized failures to deterministic fast regressions. Track runtime, suite size and faults caught over time. Use coverage to find gaps, not as a substitute for fault detection.

**Applying this to the shared slot:** First, reuse the compiled test binary, not mutable slot state. Then remove a standalone three-step takeover regression only if the blocking history check reproduces its failure and passes after repair on every affected platform. Keep the simultaneous-claim test: sequential histories cannot expose two callers winning a race. Run additional long histories nightly and track new faults and runtime.

## Acceptance and review

- **Contract:** Before reading internals, state the initial state, public action, required result, visible effects and what must survive refusal. Resolve ambiguity from requirements. Reproduce reported bugs before fixing them.
- **Evidence of detection:** For each new check, show red for the intended reason on the bug or a temporary mutation. If it survives, confirm the branch ran, then strengthen the assertion and retry. Remove chunks, steps and values while preserving the same failure. Save the concrete input or trace, seed, bounds, clock or schedule and expected versus actual result. Replay on broken code, fix the bug or remove the mutation, then show green on the witness and affected checks.
- **Scope:** Run the narrowest relevant lint, type and test filters on the final revision. Leave broad suites to CI unless shared code, build/test infrastructure or a wire contract makes the risk cross-cutting; explain any wider run.
- **Execution:** Require exit zero **and** a nonzero count of intended tests executed, not merely discovered or skipped. If missing, list tests in the affected scope, correct the filter and retry.
- **Report:** Give the exact revision plus local changes, platform, tool versions, commands, counts, duration, red/green evidence and gaps. Don't carry results across edits or platforms. Mark failed, blocked, pending and unrun checks explicitly; don't claim completion without the required evidence.

## Optional reading

- [Study of generated tests and behavior changes](https://arxiv.org/abs/2603.23443): over 99% of the newly generated tests **that failed on behavior-changing variants** still passed on the old code. That subset illustrates the risk of testing yesterday's behavior instead of the intended change.
- [Ravi and Coblenz on Python property tests](https://cseweb.ucsd.edu/~mcoblenz/assets/pdf/OOPSLA_2025_PBT.pdf): in their parameter sweep, the first 20 inputs caught 76% of the mutations detected. Measure the value of extra cases locally; this isn't a universal rate for real bugs.
- [Generating properties with human review](https://www.anthropic.com/research/property-based-testing): review the proposed property, not just the generated test code.
- [Antithesis on assertions](https://antithesis.com/docs/product/writing_tests/assertions/): distinguish safety from evidence that a situation occurred.
- [MongoDB on conformance checking](https://www.mongodb.com/company/blog/engineering/conformance-checking-at-mongodb-testing-our-code-matches-our-tla-specs): connect a protocol model to recorded implementation behavior.
- [TigerBeetle on protocol-aware simulation](https://tigerbeetle.com/blog/2026-08-20-protocol-aware-dst/): choose fault points using protocol state.
