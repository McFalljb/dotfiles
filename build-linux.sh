#!/usr/bin/env bash
# Linux build/switch wrapper: applies Home Manager, stows dotfiles, and syncs agent config.
# After the first install, make Nix zsh your login shell if desired:
#   grep -qxF "$HOME/.nix-profile/bin/zsh" /etc/shells || echo "$HOME/.nix-profile/bin/zsh" | sudo tee -a /etc/shells
#   chsh -s "$HOME/.nix-profile/bin/zsh"
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
exec "$ROOT/install.sh" --with-nix "$@"
