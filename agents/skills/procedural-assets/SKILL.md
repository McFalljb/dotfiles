---
name: procedural-assets
description: "Author procedural game asset recipes (Blender Python/bmesh, parameterized Geometry Nodes, Keel Odin procgen): expose seeds/parameters, bake gameplay metadata (along gradient for fire/seasons/growth, stump/fracture rings, sockets, colliders, LODs), run deterministic multi-seed invariant checks, and render curation sheets. Use for procedural trees, rocks, fences, buildings, or interactive seasonal/destructible assets."
version: 3
created_by: agent
status: active
locked: false
pinned: false
usage_count: 0
last_used_ts: 0
evidence: "Grounded in Keel ADR 0104 (grown meshes), BlenderArena (2026), 3DCodeBench (2026), and ~/workspace/Notes/Agents/Inbox/2026-12-23-game-asset-baseline.md."
---

# Procedural Assets

Author **editable generators** (not one-off triangle soups) whose cooked outputs stay lightweight, deterministic, and gameplay-ready.

Read `blender-core` and `blender-asset-qa` when working in Blender; read `blender-geometry-nodes` when wiring or parameterizing a Geometry Nodes tree; read `game-material-system` for material slots, UVs, trim sheets, and vertex-color masks.

## Choose the generator target
- **Blender Python (`bpy` / `bmesh`) — headless CLI preferred:** default for props, trees, rocks, fences, modular buildings, and hybrid kits combining hand-crafted detail pieces (windows, hinges, leaf clusters, shingles) with procedural assembly. Run `Blender -b --factory-startup --python-exit-code 1 --python recipe.py` directly — it is faster, deterministic, and handles 100+ seed sweeps cleanly (reserve live Blender MCP `session` for interactive look-dev or sculpting).
- **Parameterized Geometry Nodes** — use when tuning an existing node group or delivering live modifier sliders inside `.blend` files.
- **Keel native `engine/procgen` (Odin)** — use when the recipe + seed itself is the game's source asset (ADR 0104: exact arithmetic `+ - * / sqrt`, named dice streams, generator version pinned in recipes).

## Steps

1. **Lock the contract before writing geometry.**
   Define in code or recipe JSON:
   - Parameter interface: named controls with `min`, `max`, `default`, `unit`, `seed`, and `version`.
   - Budgets from the game profile (`art/studio.json`) or brief: real-world bounding box, material slots, texel density, and any explicit triangle limit. **Optimize without sacrificing the look:** keep topology clean (no wasted subdivisions, redundant loops, or excess alpha overdraw) and spend triangles where curves, silhouettes, and foliage actually read; when no triangle limit is set, prioritize visual quality and clean efficiency over hitting an arbitrary low count.
   - Required gameplay metadata (see Step 3).
   Verify the parameter schema and automated invariant checker exist and run before evaluating the first mesh (`Blender -b --factory-startup --python-exit-code 1 --python recipe.py -- --check-schema`).

2. **Build hybrid structure (macro → mid → micro).**
   - Generate macro silhouette with deliberate asymmetry, taper, lean, or proportion variance driven by **split named random streams** (keep trunk/structure streams separate from foliage/detail streams so changing leaf density or age never mutates the silhouette).
   - Arrange mid-scale clusters with negative space rather than uniform scatter; instance hand-crafted hero details (leaf cards, frames, bolts, stones) where the eye lands. For airy stylized canopies (like cherry blossoms), use **trimmed 6-sided (hex) outward/cupped cluster cards** in lush overlapping bough clouds (with minimal deep inner shadow cores only where needed — never plaster cards flat onto visible pom-pom balls).
   - Assign material slots and consistent texel-density UVs inside the generator (aligned along grain, beams, bricks, or trim strips).
   Verify at least 3 distinct seeds build with `exit 0` and zero Blender or compiler warnings.

3. **Bake structural & gameplay metadata into the mesh (Keel & Blender 5.3 rules).**
   Encode structure while generating so runtime gameplay stays fast:
   - **Clean cut / fracture rings:** place an unbroken vertex ring at stump height or panel/plank seams (zero triangles crossing the cut plane) and group triangles contiguously (`stump`, `trunk`, `crown`, or per-panel clusters).
   - **`COLOR_0` packing (critical Keel rule):** Keel (`engine/asset/cook/gltf.odin`) multiplies `COLOR_0.rgb` directly into material base color — **never pack `along` (`0..1`) into `COLOR_0.r`** (it turns tree roots/bases black). Pack **`RGB` = subtle structural AO/tint (~0.70–1.0)** and **`A` = `along` (`0..255` from roots/base to farthest tips)** to drive fire fronts, autumn/winter transitions, and growth.
   - **Blender 5.3 glTF export:** set `obj.data.color_attributes.active_color` and export with `export_vertex_color="ACTIVE"` (the default `"MATERIAL"` drops or shifts `COLOR_0` to `COLOR_1` on shared materials whose node tree doesn't read Vertex Color).
   - **Colliders & sockets:** emit structural collision primitives (trunk spine capsules `>= 0.02 m` thick, wall/floor boxes) and named attachment sockets (bird perches, hanging fruit, lantern hooks, smoke vents) directly from the generator's internal skeleton.
   - **LODs (when generator-owned):** emit LOD0/LOD1/LOD2 by stepping down ring sides, small twigs, and bevels cleanly (or verify Keel's `meshoptimizer` cook LODs preserve silhouettes).
   Verify every required attribute (`COLOR_0`), cut ring, collider, and socket is present in the exported GLB header.

4. **Gate with deterministic invariants BEFORE visual review.**
   Visual renders hide floating parts, bad topology, and broken colliders. Run a scripted `assert` / check sweep across **at least 6 seeds plus min/max parameter extremes**:
   - Assert repeat-run hash matches identically for the same seed.
   - Assert closed/watertight solid parts, zero degenerate (zero-area) triangles, and zero detached/floating pieces on solid kinds (`loose_parts` fails on `props`/`items`/`buildings`, and warns on `nature` so airy foliage cards don't have to be jammed into solid balls).
   - Keep buried internal overlap low (Art Studio's `hidden_inside` warns above `2%` surface area).
   - Assert zero triangles straddling any cut/stump ring plane.
   - Check real-world dimensions, triangle counts, UV bounds/texel density, and material slot count against any explicit budgets.
   - Check every exported collider aligns inside its solid part and meets `>= 0.02 m` minimum thickness.
   Verify 100% of tested seeds pass every invariant check green.

5. **Export 3D variations, render a contact sheet, and curate.**
   - Export all curated seeds (default 6, e.g. `seed_1.glb` … `seed_6.glb`) as `options` on `model` in Art Studio (each with `meta.note` and per-seed `meta.record` for colliders/sockets/canopy/sway) so the owner can orbit every variation in 3D and pick directly in the UI.
   - Render a multi-seed contact sheet (`sheet.png`: 3/4 + silhouette views, close-up, plus metadata/growth views) using game lighting / Keel preview when available.
   - Submit the 3D `model` options, `source.blend`, `recipe.py`/`recipe.json`, and `sheet.png`. In Art Studio, end your turn right after `submit` — Studio runs checks and messages you automatically (do not run `studio wait` or sleep).
   Verify the owner receives the 3D seed options, contact sheet, recipe, and passing invariant report.

## Shipping rule
- **Default: cook at build time** (recipe + seed as source → cooked `.mesh` files; ~60–140 KB compressed each, gaining offline sky AO, vertex-cache sorting, GI surfels, compressed impostors, and cross-platform determinism).
- **Runtime generation only** for infinite or player-built geometry (terrain, grass, live building, endless dungeons), using generator LODs, structural colliders, and analytical AO.

## Error Recovery
- **Blender API / socket error:** query `inspect(action="docs", ...)` or `gn_builder.py -- --describe <NodeType>` and patch the failing node/call rather than rewriting the whole script from scratch.
- **Lost or shifted `COLOR_0` after glTF export:** ensure `obj.data.color_attributes.active_color` is set and pass `export_vertex_color="ACTIVE"` to `bpy.ops.export_scene.gltf`.
- **Invariant failure on an edge seed:** log the exact seed and failing metric (e.g. floating solid piece, triangle crossing stump plane, invalid collider), fix the rule in the generator, and re-run the full seed sweep.
- **Non-deterministic output across runs:** audit random streams for unordered dict/set iteration or unseeded `random` calls; switch to explicit named streams and integer/IEEE-754 exact ops (`+ - * / sqrt`).
- **Heavy mesh or high alpha overdraw:** remove redundant loops that don't affect the silhouette, trim square foliage cards to 6-sided hexes, or move micro-detail to LOD0 only — never crush the silhouette just to hit an arbitrary low triangle count.
