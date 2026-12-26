# Perf principles

How to choose, design and judge an optimization in an unattended perf session. Both perf skills run on it: read it
whole before the first sketch, and come back to the section a decision falls under.

## The bar

Aim for 10 to 100x on the thing you are changing. Every change has a **class**, named before any code:

- **architectural**: work that no longer happens: a pass, a stage, a copy, a sync point, a per-item cost removed, or
  spread over many frames. The sketch predicts 2x or more on its hotspot.
- **structural**: the same work laid along the machine's grain: batched, packed, reordered, reformatted. 1.2 to 2x.
- **micro**: the same structure with cheaper instructions. Under 1.2x. **Timid.** A micro change earns a run only
  folded into a larger one, or as a deletion.

Spend runs on architectural changes first. The best time for them is before profiling, at the design: ask what the
subsystem would look like if it were built for its measured load today.

Every hotspot has a **floor**: the cost left when only unavoidable work remains (each full-screen touch of the
target costs its bandwidth; read that off the baseline's cheapest full-screen pass). State the floor in the sketch. A
hotspot within 2x of its floor is done: move to the next. The frame as a whole has a floor too, so 10x is a
per-subsystem aim and the frame's gain is what those add up to.

## The sketch

Five minutes of arithmetic before code, like a painter's study: four primary colors (network, storage, memory,
compute) and, for a renderer, a fifth (GPU), each in two textures (bandwidth, latency). Roughly right is the goal: it
picks between designs that differ by 10x, and the measurement settles what differs by less.

```
hotspot:   <name as the digest prints it>: <ms> (<share>%), bound by <fragment | vertex | cpu | hitch>
per frame: <N items, from the bench's counts> x <bytes or operations each> = <total>
bounds:    GPU      bandwidth <pixels x bytes x overdraw x taps>      latency <passes, state changes, sync points>
           memory   bandwidth <bytes touched a frame>                 latency <items x cache misses x ~100 ns>
           compute  bandwidth <operations a frame>                    latency <longest serial chain, lock waits>
           storage  bandwidth <MB/s while streaming>                  latency <ms of blocking read on the frame>
           network  bandwidth <bytes a tick>                          latency <round trips before the frame can act>
floor:     <ms if only the unavoidable work remained>
designs:   A <ms by the same arithmetic> | B <ms> | C <ms>   ->  chosen: <one>, predicted <ms>, <x on the hotspot>
kill-if:   <the measurement that proves this sketch wrong>
```

- **Slowest resource first, after frequency.** Network, storage, memory, compute is the order per event; multiply by
  how often each happens a frame before ranking. A cache miss a hundred thousand times a frame outweighs one file read
  a minute. In the steady frame the order is usually GPU bandwidth, then memory bandwidth, then compute; in the worst
  frame it is storage and compilation, then allocation, then uploads.
- **Calibrate on this machine.** Take constants from the baseline (one full-screen touch = the cheapest full-screen
  pass; one draw = CPU render ms over draws) before reaching for textbook numbers.
- **Keep the score.** After the run, write the measured number beside the predicted one. A sketch off by more than 2x
  names what the model of the machine is missing; that is the finding.

## With the grain: CPU and memory

- **Separate the control plane from the data plane by batching.** Decide once per batch (validate, sort, cull, bind);
  then let the CPU sprint through one large, uniform unit of work with every check already done.
- **Bigger blocks amortize fixed costs** (a call, a lock, a state change, a syscall, a draw). Size a block by the
  frame budget: a block that takes longer than a frame is a hitch, so slice it across frames.
- **Do the work the most direct way.** Read data where it lies: no copy, no serialize and parse, no intermediate
  form in the data plane.
- **Pack the hot path.** Per-core memory bandwidth is the limit: split hot fields from cold, keep hot arrays dense
  and in visit order, fixed-size records aligned to their largest field, a cache line per record where threads write
  side by side.
- **Embrace concurrency across batches**, never inside one item: jobs own disjoint blocks; the frame joins them once.

## With the grain: the GPU (tile-based deferred, and WebGPU)

Apple GPUs bin all geometry into tiles, then shade each tile from on-chip tile memory, shading only the front-most
opaque fragment. Each rule below is a hypothesis for this engine until its run confirms it: the repo's prior-art notes
record ones that measured slower here.

- **Keep hidden-surface removal working.** Opaque first, then alpha-tested, then blended. `discard`, alpha-to-coverage
  and shader-written depth turn it off for the pixels they cover: shrink that coverage (tight cut-out geometry over
  large alpha-tested quads).
- **Tile memory is free; system memory is bandwidth.** Each render pass loads and stores its attachments: `Clear` or
  `DontCare` on load and `DontCare` on store for everything not read later. Merge passes that share a target; a pass
  that returns to an earlier target pays the load and store again.
- **Bytes per pixel are the bandwidth.** The narrowest format that holds the look, for attachments and textures;
  packed vertex and instance records (16-bit, 10-10-10-2); count bytes moved per frame in the sketch.
- **Vertices are paid before any fragment.** Triangle and vertex counts cost the binning pass for everything
  submitted: cull and pick levels of detail on the CPU or in a prior pass, and keep triangles larger than a pixel.
- **Shader cost is registers and taps.** Half precision where the value allows, fewer live values at once, fewer and
  more coherent texture reads, work moved to the vertex stage or to a lower-rate target when the result is smooth.
- **Batch state.** Sort by pipeline, then bindings; instance; one pass's draws together. Count `draws`, `pipelines`
  and `uniforms` before and after.
- **No CPU wait on the GPU in the frame.** A readback or a blocking acquire stalls the pipeline.
- **Stay inside what WebGPU has** unless the win pays for two paths (Platforms, below): no framebuffer fetch, tile
  shaders or memoryless attachments there; optional features (timestamp queries, compressed and some float formats)
  vary by device; uniform offsets align to 256 bytes; memory is capped and threads are conditional.

## Hitches

The worst frame matters nearly as much as the typical one.

- A hitch has one cause: find it with the digest's hitch sites and the frames around them before changing code.
- Amortize: compile pipelines and shaders before first use, upload and stream under a per-frame byte budget, slice
  rebuilds across frames, allocate before the frame.
- A change that lowers the mean by adding a rare expensive path (a cache miss, a rebuild, a lazy init) raises the
  tail: sketch the miss path's cost and how often it happens.

## Caches

A cache is often a **bandaid** over a slow system. Before adding one, and when meeting one on a hot path:

1. Why is the underlying computation slow, by the sketch? Fix that first; record the answer.
2. If it still pays: state its **key and invalidation** (what makes an entry wrong, and what removes it then), its
   **memory bound** (bytes, and what evicts), its **bandwidth trade** (bytes read per hit against operations saved),
   and its **miss cost** in the worst frame.
3. Log it (`cache` in ATTENTION.md) with those four lines. A cache without all four is not kept.

Removing a cache that the fixed system no longer needs is a win at a tie.

## The look

Quality and the look never pay for speed; they may improve. Every kept change passes
[VISUAL_AND_ANTICHEAT_GATE.md](VISUAL_AND_ANTICHEAT_GATE.md): read it before a change that can move a pixel.

## Platforms

Prefer the design that runs on every platform the engine ships. Keep a single-platform win only when all three hold:
the other platform keeps its current path and look through the engine's existing platform switch; the gain is 1.5x or
more on its hotspot; and it is logged (`platform` in ATTENTION.md) with what the other platform would need.

## Vendored code

Upstream libraries may change with a strong reason, shown in the sketch: the cost is inside the library, batching the
calls from outside cannot remove it, and upstream has no fix. Then: make the smallest patch, through the repo's own
patch mechanism with the reason in its header; name the reason in the run (`asi.vendor_reason`, or the lane report);
and it is logged (`vendor` in ATTENTION.md) for the user's yes before any merge.

## Unattended

Nobody is watching. Keep moving, and leave a trail the user can act on in five minutes.

- **A problem with one item** (it will not build, a gate keeps failing, the idea needs a decision you cannot make):
  log it (`blocker`) and take the next item.
- **A choice you are unsure of**: make the best one, log it (`choice`) with the alternative and what would flip it.
- **A problem with the instrument** (the machine is not quiet, the workload moved, the look gate cannot capture):
  stop measuring and log it (`instrument`). Nothing measured after it means anything, so this one ends the session.
- **Log with** `bin/attention.sh <session dir> <kind> "<title>" "<line>" ...`: kinds `blocker`, `choice`,
  `instrument`, `visual`, `vendor`, `cache`, `platform`, `gate`, `budget`. Each entry says what happened, the choice
  made, the evidence (paths, SHAs) and what it needs from the user. The hooks and scripts log the mechanical ones
  (vendor paths, look changes, flags, failure streaks, budget); judgement calls are yours to log.
- Everything stays local: commits on the session's branches, nothing pushed, merged or deployed.
