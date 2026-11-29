#!/usr/bin/env bash
# Unified, idempotent dotfiles bootstrap for macOS and Linux.
#
# By default, links shell/editor dotfiles with GNU Stow and syncs personal
# agent configuration (pi, Claude Code, Gemini/Antigravity) via setup-agents.sh.
# Pass --with-nix (or --only nix) to also run nix-darwin / home-manager.
#
# Usage:
#   ./install.sh [--dry-run] [--with-nix] [--only stow|agents|nix]
#                [--update] [--skip-skills] [--optional name,name]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
OS="$(uname -s)"

DRY=0
WITH_NIX=0
ONLY=""
AGENT_ARGS=()

while [ $# -gt 0 ]; do
	case "$1" in
		--dry-run) DRY=1; AGENT_ARGS+=("--dry-run"); shift ;;
		--with-nix) WITH_NIX=1; shift ;;
		--only) ONLY="${2:?--only requires stow|agents|nix}"; shift 2 ;;
		--update) AGENT_ARGS+=("--update"); shift ;;
		--skip-skills) AGENT_ARGS+=("--skip-skills"); shift ;;
		--optional) AGENT_ARGS+=("--optional" "${2:?--optional requires a value}"); shift 2 ;;
		-h|--help)
			sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
			exit 0 ;;
		*) echo "unknown argument: $1" >&2; exit 2 ;;
	esac
done

case "$ONLY" in
	""|stow|agents|nix) ;;
	*) echo "unknown --only target: $ONLY (expected stow, agents, or nix)" >&2; exit 2 ;;
esac

run() {
	if [ "$DRY" = 1 ]; then
		printf 'would run:'
		printf ' %q' "$@"
		printf '\n'
	else
		"$@"
	fi
}

do_nix() {
	case "$OS" in
		Darwin)
			if command -v darwin-rebuild >/dev/null; then
				run sudo darwin-rebuild switch --flake "$ROOT/nix-darwin"
			elif command -v nix >/dev/null; then
				run sudo nix run nix-darwin -- switch --flake "$ROOT/nix-darwin"
			else
				echo "nix not found on PATH; install Nix first (https://nixos.org/download)" >&2
				exit 1
			fi
			;;
		Linux)
			if command -v home-manager >/dev/null; then
				run home-manager switch --flake "$ROOT/nix-linux"
			elif command -v nix >/dev/null; then
				run nix run home-manager -- switch --flake "$ROOT/nix-linux"
			else
				echo "nix not found on PATH; install Nix first (https://nixos.org/download)" >&2
				exit 1
			fi
			;;
		*)
			echo "unsupported OS for --with-nix: $OS" >&2
			exit 1
			;;
	esac
}

do_stow() {
	if ! command -v stow >/dev/null; then
		echo "stow not found on PATH; install GNU Stow (or run with --with-nix first)" >&2
		exit 1
	fi
	if [ "$DRY" = 1 ]; then
		stow --no --verbose --restow --dir="$ROOT" --target="$HOME" .
	else
		# Keep ~/.config a real directory so Stow links ~/.config/nvim and ~/.config/tmux
		# instead of tree-folding all of ~/.config into the dotfiles git repo.
		mkdir -p "$HOME/.config"
		stow --restow --dir="$ROOT" --target="$HOME" .
		echo "stowed: $ROOT -> $HOME"
	fi
}

do_agents() {
	if [ "${#AGENT_ARGS[@]}" -gt 0 ]; then
		"$ROOT/setup-agents.sh" "${AGENT_ARGS[@]}"
	else
		"$ROOT/setup-agents.sh"
	fi
}

if [ -n "$ONLY" ]; then
	case "$ONLY" in
		nix) do_nix ;;
		stow) do_stow ;;
		agents) do_agents ;;
	esac
	exit 0
fi

if [ "$WITH_NIX" = 1 ]; then
	do_nix
fi
do_stow
do_agents
