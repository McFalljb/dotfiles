# Lens: Backends, APIs & Workers

Load when auditing or optimizing HTTP/gRPC servers, background workers, message consumers, or service-to-service pipelines.

## Hard safety rule: target host & tool checks

- **Local or disposable host ONLY.** Never aim load generators (`wrk2`, `oha`, `k6`, `hey`) at staging, shared, or production endpoints without explicit user approval via `ask_user`. Record the host URL in the Run Card.
- **Check tool availability first** (`command -v oha wrk2 k6`); never install packages or run `sudo` unprompted. If no open-loop generator is installed, state the fallback explicitly (e.g. a small script pacing fixed arrival intervals rather than closed-loop tight loops).

## Deterministic counts & telemetry to capture first

- **External I/O counts per request:** DB queries, downstream HTTP/gRPC calls, cache round-trips, disk ops, serialized/parsed payload bytes.
- **Concurrency & queueing:** DB/HTTP connection-pool utilization & wait time, worker queue depth, event-loop lag / thread-pool starvation, lock contention.
- **Memory & GC:** allocations/req, bytes/req, peak RSS, GC pause frequency.
- **Latency distribution (never mean alone):** `p50`, `p95`, `p99`, `p99.9` measured with an **open-loop** arrival rate (e.g., `oha -q <rps> --latency-correction`, `wrk2 -R <rps>`, `k6` `constant-arrival-rate`) — closed-loop benchmarks hide **Coordinated Omission** stalls.
- **Profiling:** USE method (Utilization, Saturation, **Errors first**) + On-CPU and Off-CPU profiles (Off-CPU exposes pool/lock/DNS/I/O waits that CPU flame graphs hide).

## High-ROI architectural & structural levers (slowest first)

1. **Network & service waterfalls (10–100×):**
   - Collapse serial independent I/O (`await a(); await b();`) into bounded concurrent calls (`Promise.all` / `errgroup` / `asyncio.TaskGroup` with explicit concurrency cap, cancellation propagation, and per-call timeout) or a single batch RPC.
   - Reuse HTTP/DB/gRPC clients & TLS keep-alive pools instead of creating per-request clients/sockets.
   - Shrink payloads: project needed fields, paginate with explicit bounds, stream large bodies instead of buffering in RAM, compress only where payload size pays for CPU.
2. **Control plane vs. data plane & self-paced batching:**
   - Validate, authorize, and rate-limit once at the boundary; batch downstream writes or telemetry flushes on bounded size/time windows with explicit backpressure rather than unbounded reactive fan-out.
3. **Unblock the event loop & remove contention:**
   - Move CPU-heavy crypto, compression, huge JSON parsing, regexes, or sync FS calls off single-threaded event loops (Node / Python `asyncio`).
   - Replace coarse global locks with per-key/sharded locks or single-owner queues; separate hot atomic counters by cache line.
4. **Cut serialization & allocation churn:**
   - Eliminate parse → re-serialize pass-through hops (forward raw bytes/streams when only routing or checking headers).
   - Precompile schemas, validators, templates, and regexes at startup; reuse bounded buffer pools carefully on hot paths.

## Safety floor & traps (must pass review)

- **DB connection-pool exhaustion & deadlock under parallel `await`:** parallelizing `await queryA(); await queryB();` grabs $N$ pool connections per request; under concurrent traffic every request holds 1 connection and waits for a 2nd → pool deadlock even when a single-request bench looks 2× faster! Never parallelize queries over the same bounded DB pool without sizing proof or a single combined SQL query.
- **Partial side-effects & uncanceled siblings:** when parallelizing `a` and `b`, if `a` fails, `b` may already have committed side effects or keep running in the background. Only parallelize read-only or idempotent ops, and cancel siblings via `AbortSignal` / `context.Context` on first failure.
- **Batching crash-loss / redelivery window:** batching queue acks or buffered writes turns a process crash into loss or duplicate redelivery of the whole window — prove idempotency or durability budget before batching.
- **Bounded concurrency & 4-Line Cache Gate:** cap every fan-out over variable-length input; enforce all 4 Cache Gate lines (including tenant/permission scoping and multi-instance invalidation) and verify `p99` stays within SLO.

## Local knowledge pointers (when configured in `AGENTS.md`)

- Local playbook: `systems-profiling-and-latency.md` (USE method, On/Off-CPU flame graphs, Coordinated Omission, HdrHistogram)
- `libsearch search "<topic>" --book designing-data-intensive-applications`
- `libsearch search "<topic>" --book building-microservices`
- `libsearch search "<topic>" --book lets-go-further` / `--book 100-go-mistakes` / `--book concurrency-in-go`
