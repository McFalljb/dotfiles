#!/usr/bin/env bash
# Append one entry to a session's ATTENTION.md (contract: ../PERF_PRINCIPLES.md, Unattended).
#   attention.sh <session dir> <kind> <title> [detail line ...]
# kind: blocker | choice | instrument | visual | vendor | cache | platform | gate | budget
# An entry with the same kind and title is written once.
set -euo pipefail
dir=${1:?usage: attention.sh <session dir> <kind> <title> [detail ...]}; kind=${2:?kind}; title=${3:?title}; shift 3
file=$dir/ATTENTION.md
[ -f "$file" ] || printf '# ATTENTION: what the unattended run left for you\n\nNewest last. Each entry: what happened, the choice made, the evidence, what it needs from you.\n' >"$file"
head="## [OPEN] $kind: $title"
grep -qxF "$head" "$file" && exit 0
{
	printf '\n%s\n' "$head"
	printf -- '- when: %s\n' "$(date -u +%Y-%m-%dT%H:%MZ)"
	for line in "$@"; do printf -- '- %s\n' "$line"; done
} >>"$file"
