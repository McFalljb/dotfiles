---
name: art-studio
description: "Make, change, optimize, review and publish game assets, procedural recipes and Master Materials/Instances through Art Studio (http://127.0.0.1:8780): find or create an asset, co-edit live on /lab and /materials via stage_* tools, audit game budgets via budget_report, start runs, wait without polling, and pass on the owner's decisions. Use for any asset, model, material, procedural look or publishing work for a game on Keel."
version: 14
created_by: agent
status: active
locked: false
pinned: false
usage_count: 1
last_used_ts: 1796837926
evidence: "art-pipeline main 9ee8812: added /materials, shared /lab/session SSE, WebGPU stage, stage_schema/stage_state/stage_edit(patch)/stage_capture/stage_publish, and budget_report."
scope_projects: {{HOME}}/workspace/gamedev/art-pipeline
---

# Art Studio

Make, change, optimize, review and publish game assets through Art Studio (http://127.0.0.1:8780). It keeps every try, stops for the owner, and only an approved publish writes into a game's `assets/`.

```sh
S=~/workspace/gamedev/art-pipeline/bin/studio
$S                    # the commands
$S actions            # every action, with a line about each
$S <action> help      # what one action takes
```

The same actions are tools on Studio's MCP server (`$S mcp` for stdio including `stage_*` and `budget_report`, or `POST http://127.0.0.1:8780/mcp` for core server actions).

## Core Asset & Pipeline Workflow

1. **Check that it runs.** `$S health` answers with `runner_seen` and `unavailable`, which says what this computer is missing. If nothing answers, see Error Recovery.
2. **Audit budgets before optimizing.** `$S budget_report game=<id>` returns over-limit assets sorted by worst ratio, heaviest assets by disk size / triangles / texture resolution, and `changed_outside` drift in one call.
3. **Find the asset, or make it.** `$S asset_find find=bucket game=<id>`. Something new: `$S asset_create help`, then create it with its kind, group, name and a description that says what it is, how big, and what it's made of. Verify you have its `as_…` id.
4. **Start a run.** `$S run_start 'assets=["as_…"]' pipeline=<id>`:
   - `from_a_picture`: something new. Picture, model, Finish, Save in art/, Publish.
   - `procedural_asset`: procedural mesh recipe in Blender + Finish + Save in art/ + Publish.
   - `make_material`: new PBR material + Finish + Save in art/ + Publish.
   - `change_one`: change or optimize a model in the game. `change_material`: the same for a material.
   - `$S pipeline_list` shows all pipelines (including `publish_recipe` and `publish_layers` for live Build/Materials publishes). `changes` swaps, drops or adds modules, or sets settings, for this run only (`$S run_start help`).
   Verify the answer lists the run's steps.
5. **Wait, never poll.** `$S wait <run or step id>` returns when something happens.
6. **Look at what was made.** `$S view <step>` gives the files, pictures and checks, and the id that a decision names. Verify whether any check says `warn` (over the game's limit) or `fail` (a real fault).
7. **Let the owner decide.** Point them to http://127.0.0.1:8780/work/<step>. Only when they tell you to, pass it on with their own words: `$S approve <step> attempt=at_… result=su_… words="…"`, or `$S send_back <step> …` with their note. Never approve your own work, and never decide for them.
8. **Publish the same way.** Read the plan first (`$S view <step>`): it lists every file it writes or replaces. Then `$S publish <step> attempt=at_… plan=ar_… words="…"`. Verify the step is `done`.

## Live Co-Editing on Build (`/lab`) & Materials (`/materials`)

Build (`http://127.0.0.1:8780/lab?game=<id>`) and Materials (`http://127.0.0.1:8780/materials?game=<id>`) share one live WebGPU Keel workspace per game over SSE. Agents and humans edit together in real time without touching `assets/`:

- `$S stage_schema game=<id>` — lists every procedural generator (`kinds`), field ranges/defaults/choices, `surface_layers` fields, base materials, and existing game recipes/looks.
- `$S stage_state game=<id>` — reads what the owner currently sees (shape, recipe, Material Instances, selected slot, seeds, weather, camera, `rev`).
- `$S stage_edit game=<id> patch=true ...` — live-edits recipe fields, Material Instances/parents/overrides (`instances`), `active_look`, `vignette`, `seed`, `weather`, or `camera`. Always prefer `patch=true` (and `recipe_for=<generator>` when editing recipe fields) so you merge only the fields you send without clobbering concurrent human edits.
- `$S stage_capture game=<id> [view=...] [to=/tmp/out.png]` — renders a full-quality native Metal PNG of the live workspace without moving the owner's camera (MCP returns the image directly; refuses paths inside a game folder).
- `$S stage_publish game=<id> what=recipe|look [name=...] [group=...]` — validates against Keel's schema and starts a stop-for-approval publish run (`publish_recipe` or `publish_layers`), returning `{ asset, run, step, url }`. Hand the owner the `/work/<step>` link to review and approve.

## Doing the modelling yourself

Studio starts an agent for agent steps through Deckhand. To take one yourself: `work_next` with `state` `ready` and `runs_on` `agent`, then `work_claim`. It answers with the task and a `claim`, which `task`, `progress`, `submit` and `ask` need. The task holds the goal, limits, files, comments, how it is checked and where to save; it is your only source for sizes and materials. How to work and what the scene has to look like: `studio/prompts/blender-artist.md`, `studio/prompts/material-artist.md`, and `studio/prompts/procedural-artist.md` in the repo.

## Which tool or module to use

| Asset | Path / Module |
|---|---|
| Keel procedural recipes (buildings, trees, fences, rocks) & Master Materials / Instances (`surface_layers`) | Live co-edit via `stage_schema` / `stage_state` / `stage_edit` / `stage_capture` → `stage_publish` |
| Props, custom pieces, anything with crisp shapes or the game's shared materials | `model.agent_blender` (or `procedural_asset` for Blender procedural scripts) |
| PBR tiling textures / base materials | `make_material` (`material.agent_blender` / `material.from_picture`) |
| Organic or painterly shapes, quick drafts, four-legged animals | `model.espalier` (graphics card), with `rig.four_legs` after Finish for a skeleton |
| The owner models it by hand | `model.you_blender` |

## Error Recovery

- **Nothing answers on 8780:** start it from the main checkout with your harness's background tool: `$S up`. It needs the settings in the repo's `README.md` (Blender, Keel, the GPU computer).
- **"Deckhand refused the control token", or agent steps stay ready:** Deckhand restarted. Ask the owner to choose **Copy a control token** in its gear menu and run `pbpaste > ~/.local/share/studio/deckhand.token`. Never print that file.
- **A step failed:** its reason says what to do next. Fix that, then `$S retry <step>`. If the reason is a missing tool or computer, tell the owner.
- **`409 stale_result`:** somebody decided or a newer try arrived. `view` again and look at the new one.
- **`403 not_allowed`:** only the owner can say that. Ask them; don't look for a way round it.
- **"Drawn in Keel: not measured":** the game isn't built for Studio's Keel. The check names the build command.
