#!/usr/bin/env bash
# Append one structured entry to <session_dir>/ATTENTION.md.
# Usage: attention.sh <session_dir> <kind> <heading> [detail lines...]
set -euo pipefail

session=${1:?usage: attention.sh <session_dir> <kind> <heading> [lines...]}
kind=${2:?kind}
heading=${3:?heading}
shift 3
mkdir -p "$session"
f=$session/ATTENTION.md
[ -f "$f" ] || printf '# Attention — %s\n\nItems for user review before merging to main.\n' "$(basename "$session")" >"$f"
{
	printf '\n## [%s] %s (%s)\n' "$kind" "$heading" "$(date -u +%Y-%m-%dT%H:%MZ)"
	for line in "$@"; do
		printf -- '- %s\n' "$line"
	done
} >>"$f"
