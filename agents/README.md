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
| `agents/AGENTS.md` | `~/.pi/agent/AGENTS.md`, `~/.claude/CLAUDE.md`, `~/.gemini/AGENTS.md` | Symlink (backs up non-symlink files) |
| `agents/pi/packages.json` | `~/.pi/agent/settings.json` (`packages`) | `pi install` + prompt-filter sync |
| `agents/pi/settings.overlay.json` | `~/.pi/agent/settings.json` | Deep JSON merge (preserves `deviceId`, local packages, etc.) |
| `agents/pi/subagent.json` | `~/.pi/agent/extensions/subagent/config.json` | Deep JSON merge (`toolActivation: "eager"`, compact widgets) |
| `agents/pi/rpiv-todo.json` | `~/.config/rpiv-todo/config.json` | Seed if absent (`--update` refreshes) |
| `agents/pi/prompts/*.md` | `~/.pi/agent/prompts/` | Symlink |
| `agents/claude/settings.overlay.json` | `~/.claude/settings.json` | Deep JSON merge (preserves local hooks & machine overrides) |
| `agents/claude/skills/*` | `~/.claude/skills/` | Symlink |
| `agents/skills.json` | `~/.agents/skills/` (via `npx skills`) | Optional skill packs |

## What is NEVER stored here

- Credentials / auth (`~/.pi/agent/auth.json`, `~/.claude/.credentials.json`, API keys, tokens)
- Machine-local state (`deviceId`, session logs, `history.jsonl`, local checkout paths)
- Private notes / memory (`~/pi-desk/memory/`)

Run `./agents/check-public.sh` before committing (also enforced in GitHub Actions) to verify zero secrets, emails, `deviceId`s, or hardcoded home paths leak into this public repo.
