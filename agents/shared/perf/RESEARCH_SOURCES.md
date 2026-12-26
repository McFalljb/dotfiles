# Research sources: the playbook

Where published engine practice applies to each hotspot, for the design phase of a perf change. Reach for it when a
hotspot is picked (find its row), when briefing `deckhand.researcher` (Brief, at the end), and when a sketch needs a
design nobody has tried here yet.

Three rules for everything below:

- **Prior art in the repo comes first.** Read the target's `prior_art` paths for the hotspot before any outside
  source: what was measured here, kept, and dropped. A lever this engine already measured as slower is revisited only
  with a reason the earlier run did not have.
- **A lever is a hypothesis.** Each "sketch this" is a candidate for the sketch's designs line; the run decides.
- **A title is a search key, written from memory.** The researcher fetches the source and quotes the passage a
  design rests on, with its year and platform, before the design is built.

## By hotspot

Hotspot names are the digest's (keel's pass and phase names; another engine's profile maps its own).

| Hotspot | Sketch this | Sources |
|---|---|---|
| `main` (opaque scene) | hidden-surface removal kept working: opaque, cut-out, blended order and cut-out coverage; fewer bytes per pixel and attachments; instancing and state sort; culling done before submission (clusters, occlusion); shader taps and precision; a depth or visibility prepass only if the sketch beats HSR | Apple TBDR; WWDC20 10602, 10632; Wihlidal 2016; Haar and Aaltonen 2015; Collin 2011; idTech 666 |
| `main blended` (transparents, particles, cloud composite) | overdraw in pixels x layers; lower-rate target with depth-aware upsample; sorting and batching; skip regions that composite nothing | Jimenez 2014; Sousa 2013; Bauer 2019 |
| `taa`, `motion` | history taps and formats; one resolve doing anti-aliasing and upscaling; reactive mask in place of extra passes | Karis 2014; Pedersen 2016; Yang, Liu and Salvi 2020 |
| `shadow static`, `shadow live`, `point shadows` | cache the static cascade and redraw only what moved; cull casters per cascade; texel density by distance; scroll cascades instead of redrawing | Lauritzen 2011; Kaplanyan 2010; Wihlidal 2016 |
| `clouds *`, `sky map clouds` | march at low rate and reproject; one march amortized over frames; sky and transmittance lookups in place of per-pixel marching | Schneider 2015, 2017, 2022; Hillaire 2020; Bauer 2019 |
| `air fill *`, `ground fog *` (volumes, fluid) | froxel grid sized by the sketch; temporal integration; solver iterations and grid size as the bandwidth; update rate under the frame rate | Wronski 2014; Hillaire 2015; Stam 1999; Harris 2004 |
| `foam`, `mirror *`, `refraction copy`, water | one copy of the scene serving refraction and other readers; planar mirror cost against its coverage; simulate at fixed low resolution | Tessendorf 2001; Sousa 2011 |
| `occlusion *` | half-rate with a bilateral upsample; fewer taps with temporal accumulation; fold the blur into another pass | Jimenez 2016 (GTAO) |
| `probe *` | update a slice of probes a frame under a budget; skip probes nothing changed near | Hillaire 2015; idTech 666 |
| `bloom *`, `composite`, `depth copy`, `tiles`, `map` | merge full-screen passes that share a target; load and store actions; narrowest formats; each of these is close to one full-screen touch, so its floor is near | Jimenez 2014; O'Donnell 2017; Apple TBDR |
| `cpu work`: `render`, `r.foliage`, `r.groups`, `r.write` | control plane and data plane split: cull and sort in batches, write instance data once into a packed buffer; hot and cold field split; jobs over disjoint chunks | Collin 2011; Acton 2014; Gyrling 2015; Tatarchuk 2015; van Muijden 2017; Wohllaib 2021 |
| `cpu work`: physics, scripts, ticks | batch across bodies and entities; solver and broadphase in the library's grain before any patch to it | Catto 2024 (Solver2D, SIMD Matters); Acton 2014 |
| hitch site (a tour segment) | what happens in that frame: chunk load, asset upload, pipeline or shader compile, a rebuild, an allocation; budget it per frame or move it earlier | Ruskin 2019; Epic 2025 (shader stutter); Ladavac 2018 |
| streaming, load, save (storage) | read in large sequential blocks; decode off the frame; formats read in place | TigerStyle; Ruskin 2019 |
| netcode (network) | bytes per tick and round trips per decision; delta and quantize; batch per tick | Fiedler; Ford 2017 |

## Sources

**Apple GPUs and tile-based deferred rendering**
- Apple, "Tailor Your Apps for Apple GPUs and Tile-Based Deferred Rendering" (developer documentation).
- WWDC 2020: "Harness Apple GPUs with Metal" (10602); "Optimize Metal Performance for Apple silicon Macs" (10632);
  "Bring your Metal app to Apple silicon Macs" (10631); "Optimize Metal apps and games with GPU counters" (10603).
- WWDC 2019, "Delivering Optimized Metal Apps and Games" (606). WWDC 2023, "Optimize GPU renderers with Metal".
- Apple, "Metal Best Practices Guide" (load and store actions, render-pass merging).
- Imagination, "PowerVR Performance Recommendations". Arm, "Mali GPU Best Practices Developer Guide".

**WebGPU and the engine's graphics layer**
- W3C, "WebGPU" and "WebGPU Shading Language" (limits, optional features). Brandon Jones, "WebGPU Best Practices".
- `sokol_gfx.h`'s own documentation: the feature set shared by every backend is the portable grain.

**Engines**
- Frostbite: O'Donnell, "FrameGraph: Extensible Rendering Architecture in Frostbite" (GDC 2017); Wihlidal,
  "Optimizing the Graphics Pipeline with Compute" (GDC 2016); Hillaire, "Physically Based and Unified Volumetric
  Rendering in Frostbite" (SIGGRAPH 2015), "A Scalable and Production Ready Sky and Atmosphere Rendering Technique"
  (EGSR 2020); Collin, "Culling the Battlefield: Data Oriented Design in Practice" (GDC 2011).
- Decima (Guerrilla): Schneider, "The Real-Time Volumetric Cloudscapes of Horizon Zero Dawn" (SIGGRAPH 2015), "Nubis"
  (SIGGRAPH 2017), "Nubis, Evolved" (SIGGRAPH 2022); van Muijden, "GPU-Based Run-Time Procedural Placement in Horizon
  Zero Dawn" (GDC 2017); de Carpentier and Ishiyama, "Decima Engine: Advances in Lighting and AA" (SIGGRAPH 2017).
- RAGE (Rockstar): Bauer, "Creating the Atmospheric World of Red Dead Redemption 2" (SIGGRAPH 2019). Rockstar has
  published little else: Courrèges, "GTA V - Graphics Study" (2015) is an outside frame analysis. Treat any other
  claim about RAGE's internals as unsourced.
- CryEngine: Mittring, "Finding Next Gen: CryEngine 2" (SIGGRAPH 2007); Kaplanyan, "CryENGINE 3: Reaching the Speed
  of Light" (SIGGRAPH 2010); Sousa et al., "Secrets of CryENGINE 3 Graphics Technology" (SIGGRAPH 2011); Sousa,
  "Graphics Gems from CryENGINE 3" (SIGGRAPH 2013).
- Others: Haar and Aaltonen, "GPU-Driven Rendering Pipelines" (SIGGRAPH 2015); Sousa and Geffroy, "The Devil is in
  the Details: idTech 666" (SIGGRAPH 2016); Karis, "High-Quality Temporal Supersampling" (SIGGRAPH 2014); Karis et
  al., "Nanite: A Deep Dive" (SIGGRAPH 2021); Jimenez, "Next Generation Post Processing in Call of Duty: Advanced
  Warfare" (SIGGRAPH 2014); Jimenez et al., "Practical Real-Time Strategies for Accurate Indirect Occlusion"
  (SIGGRAPH 2016); Wronski, "Volumetric Fog" (SIGGRAPH 2014); Pedersen, "Temporal Reprojection Anti-Aliasing in
  INSIDE" (GDC 2016); Wohllaib, "Procedural Grass in Ghost of Tsushima" (GDC 2021); Ruskin, "Marvel's Spider-Man: A
  Technical Postmortem" (GDC 2019); Gyrling, "Parallelizing the Naughty Dog Engine Using Fibers" (GDC 2015);
  Tatarchuk, "Destiny's Multithreaded Rendering Architecture" (GDC 2015); Ladavac, "The Elusive Frame Timing"
  (GDC 2018); Epic, "Game engines and shader stuttering" (Unreal Engine tech blog, 2025).

**Papers**
- Lauritzen, Salvi and Lefohn, "Sample Distribution Shadow Maps" (I3D 2011). Olsson, Billeter and Assarsson,
  "Clustered Deferred and Forward Shading" (HPG 2012). Yang, Liu and Salvi, "A Survey of Temporal Antialiasing
  Techniques" (Eurographics 2020). Stam, "Stable Fluids" (SIGGRAPH 1999). Harris, "Fast Fluid Dynamics Simulation on
  the GPU" (GPU Gems, 2004). Tessendorf, "Simulating Ocean Water" (SIGGRAPH course, 2001).
- Image difference: Wang et al., "Image Quality Assessment: From Error Visibility to Structural Similarity" (2004);
  Andersson et al., "FLIP: A Difference Evaluator for Alternating Images" (HPG 2020).

**Data-oriented design and mechanical sympathy**
- TigerBeetle, `TIGER_STYLE.md` (the sketch, batching, control and data plane, the resource order).
- Acton, "Data-Oriented Design and C++" (CppCon 2014). Albrecht, "Pitfalls of Object Oriented Programming"
  (GCAP 2009). Fabian, "Data-Oriented Design" (2018). Drepper, "What Every Programmer Should Know About Memory" (2007).
- Giesen, "A Trip Through the Graphics Pipeline 2011". Catto, "Solver2D" and "SIMD Matters" (box2d.org, 2024).
- Fiedler, "Gaffer On Games" (snapshot compression, state synchronization). Ford, "Overwatch Gameplay Architecture
  and Netcode" (GDC 2017).

## Brief

For `deckhand.researcher` (skill `research` has the launch call). One hotspot a brief.

```markdown
# Research: a 10x design for <hotspot> in <engine> on <platform>, <quality>

## Question
What designs do shipped engines and the papers use for this job, and which fits this engine's constraints with the
largest predicted gain? The bar is architectural: work that no longer happens, 2x or more on the hotspot.

## What it costs here
<from `<session dir>/runs/r0/DOSSIER.md` and `score.json`: the hotspot's ms and share, Metal `vertex_ms`/`fragment_ms`
split, `Pass_Log` counts (`draws`, `tris`, `dispatches`, `pixels`, `Mpx/ms`), top static Metal AIR IR & native binary
size entries, reproducible hitch cause (`hitch_cause` / `hitch_primary`), and the advisory upward 1.4x scale probe with
its P-state `always_max` badge>
<what the code does today, in five lines, with file paths>

## Constraints
- The look may not get worse (stills at fixed views, and in motion). Say where each design risks it.
- Graphics API: sokol_gfx over Metal on Apple GPUs (tile-based deferred), and WebGPU: say which designs need a
  feature WebGPU lacks.
- Prior art here, already measured: <paths, and one line each for what was kept or dropped>.

## Start from
<this playbook's row for the hotspot: the levers and sources>

## Deliver
Up to three designs, best first. For each: the source (title, year, platform, the passage quoted), the sketch
(PERF_PRINCIPLES.md's template filled with this engine's numbers), what it removes, its risk to the look, its
portability, and the first experiment that would prove or kill it.
```
