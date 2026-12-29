# Personal Agent Setup

Portable personal configuration for **pi**, **Claude Code**, and **Gemini / Antigravity** alongside [Deckhand](https://github.com/McFalljb/deckhand).

Deckhand bundles and auto-updates its own core extensions (`bridge`, `desk`, `browser`, `memory`, `guardrails`, `shell`, `notes`, `agents`, `antigravity`), subagent definitions (`deckhand.worker`, `deckhand.reviewer`, `deckhand.researcher`, `deckhand.simplifier`), and `ATLAS.md` / `chats/AGENTS.md` starters. Everything here is strictly the **personal layer outside Deckhand** so every machine stays identical.

## Bootstrap a new machine

```bash
git clone https://github.com/McFalljb/dotfiles ~/dotfiles
~/dotfiles/setup-agents.sh            # idempotent; backs up existing files before changing them
```

Useful flags:
- `--dry-run` — preview all links, merges, and installs without modifying anything.
- `--update` — upgrade configured pi packages to the pins in `pi/packages.json` and update seeded configs.
- `--skip-skills` — skip external `npx skills add` packs (for offline/fast runs).
- `--optional @injaneity/pi-computer-use` — also install optional pi packages.

## What is synced

| Source | Target | Method |
|---|---|---|
| `agents/AGENTS.md` | `~/Deckhand/instructions/AGENTS.md`, `~/.pi/agent/AGENTS.md`, `~/.claude/CLAUDE.md`, `~/.gemini/AGENTS.md` | Rendered regular file for Deckhand (`O_NOFOLLOW`-safe); symlinks for standalone harnesses |
| `agents/profiles/*.md` | `~/Deckhand/instructions/agents/` (and `~/.agents/` for specialist artist profiles) | Rendered regular files (`{{HOME}}` expanded to this machine's `$HOME`) |
| `agents/skills/*` | `~/Deckhand/skills/` (`find-docs` → `~/.agents/skills/find-docs`) | Rendered regular files (`{{HOME}}` expanded in `SKILL.md`, script modes preserved; includes self-contained `game-perf-loop`) |
| `agents/pi/packages.json` | `~/.pi/agent/settings.json` (`packages`) | `pi install` + prompt-filter sync |
| `agents/pi/settings.overlay.json` | `~/.pi/agent/settings.json` | Deep JSON merge (preserves `deviceId`, local packages, etc.) |
| `agents/pi/subagent.json` | `~/.pi/agent/extensions/subagent/config.json` | Deep JSON merge (`toolActivation: "eager"`, compact widgets) |
| `agents/pi/rpiv-todo.json` | `~/.config/rpiv-todo/config.json` | Seed if absent (`--update` refreshes) |
| `agents/pi/prompts/*.md` | `~/.pi/agent/prompts/` | Symlink |
| `agents/claude/settings.overlay.json` | `~/.claude/settings.json` | Deep JSON merge (preserves local hooks & machine overrides) |
| `agents/claude/skills/*` | `~/.claude/skills/` | Symlink |
| `agents/skills.json` | `~/.agents/skills/` (via `npx skills`) | External skill packs (`mattpocock/skills`, `vercel-labs/skills`) |

For test design or suite pruning, start with [verification-audit](skills/verification-audit/SKILL.md) or read the [verification handbook](skills/verification-audit/handbook.md). Setup installs both under `${DECKHAND_HOME:-$HOME/Deckhand}/skills/verification-audit/`, even with `--skip-skills`.

## What is NEVER stored here

- Credentials / auth (`~/.pi/agent/auth.json`, `~/.claude/.credentials.json`, API keys, tokens)
- Machine-local state (`deviceId`, session logs, `history.jsonl`, local checkout paths, `__pycache__`)
- Private notes, memory, jobs, plans, or scratch (`~/Deckhand/memory/`, `~/Deckhand/jobs/`, `~/Deckhand/plans/`, `~/Deckhand/scratch/`)
- Deckhand built-in roles (`worker`, `reviewer`, `researcher`, `simplifier`) and built-in skills (`delegate`, `adversarial-review`, `research`, `simplify`, `worktree-discipline`, `peer`, `deckhand-desk`)

Run `./agents/check-public.sh` before committing (also enforced in GitHub Actions) to verify zero secrets, emails, `deviceId`s, or hardcoded home paths leak into this public repo.
