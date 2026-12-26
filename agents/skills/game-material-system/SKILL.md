---
name: game-material-system
description: "Author performant, low-storage game materials and look shaders: Tier A seamless Blender shader graphs with two-level ShaderAgent iteration (parameter sweep then structural rewrite), Tier B Keel mesh_look layered shaders (shared base tiles, tiny wear masks, surface_ramp, vertex/world weathering), trim sheets, and KTX2 packing budgets. Use for shared material libraries, trim sheets, or game look shaders."
version: 1
created_by: agent
status: active
locked: false
pinned: false
usage_count: 0
last_used_ts: 0
evidence: "Grounded in Keel ADR 0085, Keel docs/systems/rendering.md, ShaderAgent (SIGGRAPH Asia 2026), BlenderArena (2026), and ~/workspace/Notes/Agents/Inbox/2026-12-23-game-asset-baseline.md."
---

# Game Material System

Build small, cohesive, fast-rendering material systems by combining **procedural authoring**, **shared neutral base libraries**, and **runtime layered shaders** (`mesh_look`).

Read `blender-pbr-materials` or `blender-stylized-npr` for Blender shader node mechanics, and `blender-texture-baking` when baking maps.

## Architecture: Three Tiers

| Tier | What ships | Target cost | Use for |
|---|---|---|---|
| **Tier A — Procedural graph, baked KTX2 (default)** | 10–25 shared neutral base surfaces + 2–4 trim sheets per game | ~0.35 ms/frame; ~0.9–1.1 MB packed (or ~2.1 MB with height) | Brick, plaster, wood, bark, rock, cloth, metal, terrain layers, modular trim kits |
| **Tier B — Master layered surface shader (`mesh_look`)** | 4–6 tiny grayscale 256–512 px masks (~20–50 KB each: grunge, grain, brushstrokes, edge chips, moss noise) + 1D color ramps (`surface_ramp`) + vertex colors / world-space rules | ~0.5–0.7 ms/frame; ~0 KB per new asset | Painting 80–90% of a 3D world with variations, tints, moss/snow, dampness, wear, fire/seasons |
| **Tier C — Load-time GPU bake (opt-in)** | Procedural compute/render shader run once on startup | Higher VRAM & ~2× draw bandwidth unless block-compressed | Only for hard size caps (e.g. 20 MB web boot) when Tier A+B still exceed budget |

Skip per-frame full procedural noise shaders (measured ~3.9 ms/frame at 1440p for one brick wall vs. Keel's 4.2 ms total 240 FPS budget).

## Steps (Tier A: Shared Procedural Material or Trim Sheet)

1. **Classify and check the existing library first.**
   - Inspect `<materials.folder>` in the game: if a Tier B tint, ramp, or moss/wear mask on an existing neutral surface achieves the look, reuse it instead of adding a near-duplicate material.
   - Repeating substance or modular trim sheet → procedural Blender shader graph (continue below).
   - Bespoke figurative art (faces, eyes, emblems, painted signs) → image-assisted / hand-painted path.
   Verify the material is distinct in the game's capped palette and matches its tile size and style.

2. **Build a seamless, parameterized graph (`M_<name>`) + auto-repair.**
   - Name one material `M_<name>` on `[0, 1]` UV tile, seamless across all four edges (feed 4D noise from `(cos 2πu, sin 2πu, cos 2πv, sin 2πv)` instead of raw 2D UVs).
   - Wire Principled BSDF: pure albedo (no baked lighting/shadows), Roughness, Metallic, Normal (via Bump driven by the exact same `Height` node), named `Height` (`0..1`, `0.5` neutral), and optional `AO`.
   - Expose 4–8 top-level control values (scale, warmth, wear, mortar/grain depth, roughness range) so tuning never rewires the graph.
   - Validate execution in Blender; fix broken node/socket links directly from tracebacks rather than discarding the graph.
   Verify the graph executes with zero invalid sockets and seamless borders across all four edges.

3. **Level 1 iteration — fast parameter sweep (try first).**
   - Render a **2×2 tiled flat view + shaded sphere** (plus Keel `mesh_look` preview when available).
   - Check for visible tiling grids (one bright/dark outlier creates a grid) and compare brightness/saturation against adjacent game materials.
   - Tune only the exposed numeric controls first to dial in scale, roughness breakup, and palette harmony.
   Verify whether parameter tuning matches the target or hits a clear structural ceiling.

4. **Level 2 iteration — structural rewrite (only if Level 1 plateaus).**
   - Restructure node topology only when a specific structural trait is missing (staggered courses, wood knots, bevelled trim strips, multi-scale cracks), then return to Level 1 tuning.
   Verify `2x2` tiled flat, sphere, and game-distance renders pass visual tiling and silhouette checks.

5. **Pack, compress, and check budgets.**
   - Cap resolution by screen coverage: 256–512 px masks/small props, 1024 px shared tiling (2048 px only for Ultra/hero or dense trim sheets).
   - Keel KTX2 packing: ETC1S for sRGB color (~130 KB at 1024 px); pack `Normal.xy + Roughness + AO` into one UASTC map where height/metal are unused (~0.9–1.1 MB total), keeping a separate height/metal map only for parallax, wet cracks, decal crack-blending, or real metallic surfaces.
   - Set data images to `Non-Color` and pack images (`bpy.ops.file.pack_all()`).
   Verify exported maps pass seamless, color-space, and storage/VRAM budget checks.

## Tier B Workflow (`mesh_look` Layered Surface Shader)
When authoring or tuning a game's `src/shaders/look.glsl` (`void surface(Mesh_In i, inout Surface s)` in Keel):
1. Start from neutral shared base surfaces + `scatter_tints` / per-instance tint or `surface_ramp(k, t)` palettes; verify neutral values stay balanced across tints.
2. Layer at most 1–2 tiny world-space grayscale masks via `surface_textures` (`surface0_tex..3`) for untiling and micro-grain/brushstrokes; check mip stability at distance.
3. Drive environmental painting from cheap mesh/world inputs: upward normal (`n.y`) for moss/snow/dust; low height/contact for dampness/mud; vertex color RGBA for baked/painted wear and secondary material blends; `along` (`0..255`) for fire ember fronts, charring, and seasonal transitions; verify each channel toggles cleanly.
4. Measure frame time at 1440p (`render.passes` / GPU timer) and verify full-screen surface cost stays under 0.7 ms across varied props and walls.

## Error Recovery
- **Visible tiling grid at 2×2 or game distance:** locate the brightest/darkest outlier feature, clamp contrast or lower its low-frequency amplitude, and verify 4D torus mapping covers every noise node in the graph.
- **Normal/bump mismatch or inverted relief:** confirm Bump is driven solely by the named `Height` node, data textures use `Non-Color`, and exported normal maps use OpenGL +Y orientation for Keel.
- **Over storage or VRAM budget:** drop unused height/metallic maps to single packed UASTC (`Normal.xy + Roughness + AO`), step resolution down one power of two for small props/masks, or collapse near-duplicate materials into Tier B tints.
- **ShaderAgent loop plateauing on numeric tweaks:** stop tweaking sliders after 2–3 flat rounds and perform a targeted Level 2 structural graph rewrite for the missing macro/mid pattern.
