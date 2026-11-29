#!/usr/bin/env bash
# macOS build/switch wrapper: applies nix-darwin, stows dotfiles, and syncs agent config.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
exec "$ROOT/install.sh" --with-nix "$@"
