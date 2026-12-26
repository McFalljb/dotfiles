#!/usr/bin/env bash
# Verifies that public dotfiles scripts & agent setup files contain zero secrets,
# credentials, personal emails, device IDs, or hardcoded home directory paths.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

TARGETS=(install.sh build-mac.sh build-linux.sh setup-agents.sh .zshrc .bashrc agents)
FAIL=0

check_pattern() {
	local label="$1" pattern="$2" allow="${3:-}"
	local hits
	hits="$(grep -rnE --exclude="check-public.sh" --exclude-dir=".git" "$pattern" "${TARGETS[@]}" || true)"
	if [ -n "$allow" ] && [ -n "$hits" ]; then
		hits="$(printf '%s\n' "$hits" | grep -vE "$allow" || true)"
	fi
	if [ -n "$hits" ]; then
		echo "FAIL [$label]:" >&2
		echo "$hits" >&2
		FAIL=1
	fi
}

# Forbidden filenames under agents/
BAD_FILES="$(find agents -maxdepth 6 \( -name "auth.json" -o -name ".credentials.json" -o -name "*.env" -o -name ".env*" -o -name "*.pem" -o -name "*.key" -o -name "*token*" -o -name "*.pyc" -o -name "__pycache__" -o -name "*.bak-*" -o -name ".DS_Store" \) 2>/dev/null || true)"
if [ -n "$BAD_FILES" ]; then
	echo "FAIL [forbidden credential or cache filename]:" >&2
	echo "$BAD_FILES" >&2
	FAIL=1
fi

check_pattern "API key / token" '(sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}|AKIA[0-9A-Z]{16}|xox[baprs]-[0-9A-Za-z-]{10,}|BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY)'
check_pattern "hardcoded home path" '(/Users/[A-Za-z0-9._-]+|/home/[A-Za-z0-9._-]+)' '(/home/linuxbrew/|C:/Users/\.\.\.)'
check_pattern "machine deviceId" '"deviceId"[[:space:]]*:'
check_pattern "email address" '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}' '(test@example\.com|Hero@Run\.fbx)'
check_pattern "private vault folders" '(Library/Health-and-Life|Library/Fiction|Daily-Quick-Notes|/Workouts/)'

if [ "$FAIL" -ne 0 ]; then
	exit 1
fi
echo "check-public: ok (no secrets, credentials, emails, deviceIds, or hardcoded home paths)"
