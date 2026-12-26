# Lens: Systems & Native Compute (Odin, C, C++, Rust, Go)

Load when auditing or optimizing native binaries, parsers, compilers, simulations, storage engines, or CPU/memory-bound compute loops.

## Build & safety discipline

- **Measure release builds only** (`-O2`/`-O3`, `cargo --release`, `odin build -o:speed`, `go test -bench`). Never extrapolate from debug/unoptimized timings.
- **Safety floor:** disabling bounds checks (`-no-bounds-check`, `unsafe` bypassing validation, unchecked indexing) to buy speed is a **Safety Floor violation** and rejected.
- **Sanitizers & race checks (per language):**
  - **C / C++ / Odin:** run ASan/UBSan (`-fsanitize=address,undefined` / `odin test -sanitize:address`) whenever touching pointers, slices, arenas, or manual memory.
  - **Go:** run `go test -race` on concurrent changes **plus** explicit ownership review on `sync.Pool` buffers (`-race` does NOT catch single-threaded use-after-`Put`!).
  - **Rust:** run `cargo test` (plus Miri or nightly sanitizers if installed when touching `unsafe`; note stable Rust lacks built-in ASan — avoid adding `unsafe` unless strictly justified and verified).

## Deterministic counts & profiling (check tool availability first)

Never install packages or run `sudo` unprompted; check tools first:

- **Memory & allocation counts:** heap allocations per op/batch (`-benchmem`, allocator counters), bytes allocated, bytes touched per item (cache lines = `bytes / line_size`; check `sysctl -n hw.cachelinesize` on macOS — **128 B on Apple Silicon**, 64 B on x86), memcpys, peak RSS.
- **Work counts:** items processed, comparisons/hash probes, syscalls, lock acquisitions/contention, IPC / LLC misses / branch misses (when hardware counters are available).
- **Profiling tools:** macOS `sample`, `xctrace`/Instruments, `/usr/bin/time -l`; Linux `perf stat`/`perf record`; Go `go test -bench=. -benchmem -cpuprofile -memprofile` + `go tool pprof` + `-gcflags="-m"` (escape analysis); disassembly (`objdump` / LLVM remarks) when checking vectorization or aliasing.

## High-ROI architectural & structural levers (slowest first)

1. **Memory layout & cache locality (2–20× — ~100 ns per DRAM miss):**
   - **Split hot from cold fields:** pack inner-loop fields tightly into dense cache lines; move debug names, cold flags, and metadata to parallel arrays or cold structs.
   - **Match AoS vs. SoA to access pattern:** use SoA / flat dense arrays for sequential scans and SIMD; keep AoS for random single-key lookups (blind SoA turns 1 cache miss into $K$ misses).
   - **Existential tables over hot booleans/enums:** iterate dense contiguous arrays of active items instead of branching on `if item.active` across sparse arrays or pointer-chasing trees/lists.
2. **Eliminate per-item heap allocation & copies (2–10×):**
   - Group allocations by lifetime (**permanent / request-or-frame transient / scratch**) using arenas, bump allocators, or slab pools (`virtual-address reserve + commit` or bounded arenas).
   - Respect language calling/escape semantics: in Go, passing pointers/out-pointers can **force heap escapes** (verify with `-gcflags="-m"`); in C/C++/Rust, avoid accidental copies of large structs and read binary/wire formats directly in place where lifetime is clear.
3. **Control plane vs. data plane & compiler-independent hot loops:**
   - Pull branches, validation, and dynamic dispatch (`virtual` / interface calls / closures) out of inner loops into a batch coordinator; push `for` loops down over dense uniform slices.
   - Extract hot inner loops into standalone functions taking **primitive slice/scalar arguments (no `self` pointer)** so the compiler does not have to prove struct-field non-aliasing to register-allocate or auto-vectorize.
4. **Concurrency across batches & SIMD:**
   - Parallelize across **disjoint chunks/shards**, joining once per batch — never lock per item.
   - Pad or separate per-thread hot write counters to the machine's cache-line stride (64 B x86, **128 B Apple Silicon**) to eliminate false sharing.
   - Pursue explicit SIMD or instruction tuning only after the sketch and profiler prove the loop is compute-bound (not memory/I/O-bound).

## Safety floor & traps (must pass review)

- **Borrowed-view & pooled-buffer lifetimes:** every zero-copy slice, borrowed view, or `sync.Pool` buffer MUST provably outlive its last reader (`-race` does NOT catch single-threaded use-after-`Put` or post-arena-reset dangling slices!).
- **Scratch arena aliasing:** never allocate a function's return value in the same scratch arena used for its own temporaries (when a scratch pool supports passing excluded/conflict arenas, always pass the output arena so the two never alias).

## Local knowledge pointers (when configured in `AGENTS.md`)

- Local playbooks: `data-oriented-design-and-mechanical-sympathy.md`, `memory-allocators-and-lifetimes.md`
- `libsearch search "<topic>" --book performance-analysis-and-tuning-on-modern-cpus-2nd-ed`
- `libsearch search "<topic>" --book agner-fog-1-optimizing-software-in-c`
- `libsearch search "<topic>" --book is-parallel-programming-hard-perfbook-2026`
- `libsearch search "<topic>" --book odin-book-1-8` / `--book 100-go-mistakes`
