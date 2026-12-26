# Lens: Scripts, CLIs, Batch/ETL & Build/Test Pipelines

Load when auditing or optimizing Python, TypeScript/Node, Bash/shell, CLI utilities, ETL pipelines, startup/import latency, or slow build/test suites.

## Hard safety rule: external side effects

- Before running any script repeatedly (`warm-up + runs`), confirm it has **zero live external side effects** (no emails, paid third-party API calls, live S3/cloud writes, or writes outside the worktree) — use dry-run mode, local fixtures/stubs, or `ask_user`.

## Deterministic counts & profiling (check tool availability first)

Never install packages or run `sudo` unprompted; check available tools first and fall back cleanly to built-in language profilers:

- **Counts:** outer × inner loop iterations, hash vs. linear lookups, subprocess spawns (`fork`/`exec`), filesystem `stat`/`open`/`read` calls, DB/API calls per input item, input bytes vs. bytes copied, peak RSS (`/usr/bin/time -l` on macOS, `/usr/bin/time -v` on Linux).
- **Built-in profilers (zero extra installs):**
  - **Python:** `python3 -m cProfile -s cumtime`, `python3 -X importtime` (CLI startup!), `tracemalloc`. Optional if installed: `py-spy`.
  - **Node/TS:** `node --cpu-prof`, `node --heap-prof`, `performance.now()` phase timers.
  - **CLI/Shell:** `hyperfine` if installed (else a timed loop of ≥10 runs for fast ops / ≥3–5 for slow jobs after warm-up). Note: macOS `dtruss`/`fs_usage` require root and are blocked under SIP — prefer language-level counters or Linux `strace -c` when available.

## High-ROI architectural & structural levers (slowest first)

1. **Kill per-item I/O & subprocess loops (10–1000×):**
   - Replace shell loops spawning `jq`/`sed`/`awk`/`python`/`curl`/`git` per line or file with a single bulk invocation, bounded `xargs -P`, or one streaming Python/compiled pass.
   - Replace per-row DB inserts, HTTP fetches, or file opens with chunked bulk APIs, persistent sessions (`requests.Session` / `httpx.Client` / `undici`), and batched commits.
2. **Eliminate accidental $O(N^2)$ (10–1000×):**
   - Convert repeated `x in list` / `.find()` / `.includes()` inside loops into `set`/`dict`/`Map` lookups or sort-merge joins.
   - Replace quadratic string/array concatenation (`s += chunk`, `[...acc, item]` in `reduce`) with buffer lists + single `"".join()` / `push()` / `Buffer.concat()`.
   - Hoist loop-invariant work: `re.compile`, JSON/schema init, config parsing, filesystem globs, date/timezone formatters.
3. **Stream instead of materialize:**
   - Replace whole-file `read().splitlines()` / `json.load()` on large datasets with streaming/chunked iterators so peak RSS stays $O(\text{chunk})$.
   - Skip redundant decode/re-encode passes when forwarding raw bytes/lines.
4. **Use the runtime's native data plane:**
   - **Python:** move hot numeric/tabular loops from `for` / `df.iterrows()` to built-in C primitives (`collections.Counter`, `itertools`, `bisect`, `heapq`, `array`, SQLite in-memory, `numpy`/vectorized ops, or bounded `ProcessPoolExecutor` for CPU-bound chunks).
   - **TS/Node:** prefer typed arrays / `Buffer`, stable object shapes in hot loops, `fs.createReadStream`.
   - **Directory walks:** use `os.scandir` / `DirEntry` stats over `listdir` + `stat`; prune ignored trees (`.git`, `node_modules`, `target`) before descending.
5. **CLI startup, imports & build/test suites:**
   - Defer heavy top-level imports (`pandas`, `boto3`, `torch`, giant SDK barrels) into the subcommands that need them (`python3 -X importtime` / Node module timing).
   - **Test-suite speedups** (only when the user explicitly targets test-suite/CI speed, where test fixtures/harnesses are the target): replace per-test migrations/container boots with transaction rollbacks or session-scoped fixtures, shard independent suites across bounded workers, and fix broken build cache keys — **always verify zero test-order dependence** (run in randomized order) and zero weakened assertions!

## Safety floor & traps (must pass review)

- **Preserve exact output & ordering:** verify output order, tie-breaking, duplicate handling, exit codes, and streaming flush contracts via differential output checks on identical inputs.
- **Preserve failure semantics & atomicity:** batching must still report which item failed; never leave half-written output files (write to a same-directory temp file + `fsync` + atomic `rename`).
- **Bound memory & parallelism:** cap worker pools (`min(cpu_count, N)`) and chunk sizes so larger inputs never OOM.

## Local knowledge pointers (when configured in `AGENTS.md`)

- `libsearch search "<topic>" --book cpython-book-2020-08-17`
- `libsearch search "<topic>" --book fluent-python`
- `libsearch search "<topic>" --book data-structures-and-algorithms-in-python`
- `libsearch search "<topic>" --book the-algorithm-design-manual`
- `libsearch search "<topic>" --book secrets-of-the-javascript-ninja`
