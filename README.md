# Dotfiles

Portable macOS (`nix-darwin`) and Linux (`home-manager`) system configuration, shell/editor dotfiles (GNU Stow), and personal agent setup (`pi`, Claude Code, Gemini/Antigravity).

## Quick Start (New Machine)

```bash
git clone https://github.com/McFalljb/dotfiles ~/dotfiles
cd ~/dotfiles
./install.sh --dry-run   # preview what will be linked/merged
./install.sh             # stow shell/editor dotfiles + sync personal agent setup
```

To also apply the Nix system / Home Manager flake in the same pass:

```bash
./install.sh --with-nix  # macOS (nix-darwin) or Linux (home-manager)
# or equivalently: ./build-mac.sh / ./build-linux.sh
```

Useful flags on `./install.sh`:
- `--only stow|agents|nix` — run just one stage.
- `--dry-run` — preview Stow, Nix, and agent changes without modifying anything.
- `--update` — update pinned pi packages and seeded panel configs.
- `--skip-skills` — skip external `npx skills add` packs.
- `--optional <pkg>` — include optional pi packages from `agents/pi/packages.json`.

Machine-specific or work-specific shell exports/aliases belong in `~/.zshrc.local` (sourced automatically by `.zshrc`, never committed).

## Agent Setup (pi, Claude Code, Gemini / Antigravity)

Deckhand bundles and updates its own core extensions, subagent roles (`deckhand.*`), and `ATLAS.md`/`chats/AGENTS.md` starters. Everything under `agents/` is the **personal layer outside Deckhand** so every machine stays identical without storing secrets or credentials.

```bash
~/dotfiles/setup-agents.sh            # idempotent sync (backs up existing files first)
~/dotfiles/agents/check-public.sh     # verify zero secrets, PII, or hardcoded home paths
```

See [agents/README.md](agents/README.md) for the full table of synced files and what stays local.

## Adopt the testing standard in another repository

[testing.md](testing.md) is the complete, standalone standard. The [verification handbook](agents/skills/verification-audit/handbook.md) is a worked companion, not a prerequisite. No dotfiles setup is needed. Open the target repository and give your agent this prompt:

```text
Adopt https://raw.githubusercontent.com/McFalljb/dotfiles/main/testing.md
as this repository's testing standard. Follow its adoption steps, preserve
stronger local rules, and report what you verified and what remains untested.
```

## Nix Operations

### macOS (`nix-darwin`)
```bash
# Initial setup
sudo nix run nix-darwin -- switch --flake ~/dotfiles/nix-darwin

# Regular rebuild
sudo darwin-rebuild switch --flake ~/dotfiles/nix-darwin

# Update flake inputs / dry-run build / rollback
nix flake update --flake ~/dotfiles/nix-darwin
darwin-rebuild build --flake ~/dotfiles/nix-darwin
sudo darwin-rebuild rollback
```

### Linux (`home-manager`)
```bash
home-manager switch --flake ~/dotfiles/nix-linux
```

### Maintenance
```bash
nix-env --list-generations --profile /nix/var/nix/profiles/system
sudo nix-collect-garbage -d
brew list && brew outdated
```
