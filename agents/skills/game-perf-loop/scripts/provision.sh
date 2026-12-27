#!/usr/bin/env bash
# Provision isolated engine/game checkouts and pin gate.sha256 for a game-perf-loop session.
#
#   provision.sh <target.json>
#
# Guarantees neither the user's live Keel checkout nor live game checkout is ever built into
# or mutated during benchmarking or visual captures:
# - When mode == "engine": {worktree} is isolated Keel; companion game is cloned to a pinned
#   detached worktree under <session_dir>/isolated/game with initialized submodules and
#   independent CoW copies of ignored assets/ and cooked/.
# - When mode == "game": {worktree} is isolated game (provisioned with submodules + assets/ +
#   cooked/ from {repo}); companion Keel is cloned to a pinned detached worktree under
#   <session_dir>/isolated/keel so builds never touch the user's shared Keel host.
# Stamps isolated_keel and isolated_game into target.json, and writes <session_dir>/gate.sha256.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
target=${1:?usage: provision.sh <target.json>}
[ -f "$target" ] || { echo "provision: missing $target" >&2; exit 2; }

mode=$(jq -r '.mode // "game"' "$target")
session_dir=$(jq -r .session_dir "$target")
repo=$(jq -r .repo "$target")
wt=$(jq -r .worktree "$target")
companion=$(jq -r '.companion // empty' "$target")

mkdir -p "$session_dir/isolated"

copy_missing_cow() {
	local src=$1 dst=$2
	[ -d "$src" ] || return 0
	python3 - "$src" "$dst" <<'PY'
import os, shutil, subprocess, sys
src_root, dst_root = sys.argv[1], sys.argv[2]
for dirpath, _, filenames in os.walk(src_root):
    rel = os.path.relpath(dirpath, src_root)
    out_dir = dst_root if rel == "." else os.path.join(dst_root, rel)
    for fn in filenames:
        dst = os.path.join(out_dir, fn)
        if os.path.exists(dst):
            continue
        os.makedirs(out_dir, exist_ok=True)
        src = os.path.join(dirpath, fn)
        if subprocess.run(["cp", "-c", src, dst], stderr=subprocess.DEVNULL).returncode != 0:
            shutil.copy2(src, dst)
PY
}

init_submodules() {
	local src_repo=$1 dst_wt=$2 sub_path
	[ -f "$dst_wt/.gitmodules" ] || return 0
	while IFS= read -r sub_path; do
		[ -n "$sub_path" ] || continue
		if [ -d "$dst_wt/$sub_path" ] && [ -n "$(ls -A "$dst_wt/$sub_path" 2>/dev/null)" ]; then
			continue
		fi
		if [ -d "$src_repo/$sub_path/.git" ] || [ -f "$src_repo/$sub_path/.git" ]; then
			git -C "$dst_wt" submodule update --init --reference "$src_repo/$sub_path" -- "$sub_path" >/dev/null
		else
			git -C "$dst_wt" submodule update --init --recursive -- "$sub_path" >/dev/null
		fi
	done < <(git -C "$dst_wt" config --file .gitmodules --get-regexp '^submodule\..*\.path$' | awk '{print $2}')
}

make_detached_wt() {
	local src_repo=$1 dst_wt=$2
	local sha
	sha=$(git -C "$src_repo" rev-parse HEAD)
	if [ ! -d "$dst_wt/.git" ] && [ ! -f "$dst_wt/.git" ]; then
		git -C "$src_repo" worktree add --detach "$dst_wt" "$sha" >/dev/null
	else
		git -C "$dst_wt" checkout --detach --force "$sha" >/dev/null 2>&1 || true
	fi
}

isolated_keel=""
isolated_game=""

if [ "$mode" = "engine" ]; then
	isolated_keel=$wt
	init_submodules "$repo" "$isolated_keel"
	if [ -n "$companion" ]; then
		isolated_game="$session_dir/isolated/game"
		make_detached_wt "$companion" "$isolated_game"
		init_submodules "$companion" "$isolated_game"
		copy_missing_cow "$companion/assets" "$isolated_game/assets"
		copy_missing_cow "$companion/cooked" "$isolated_game/cooked"
	fi
else
	isolated_game=$wt
	init_submodules "$repo" "$isolated_game"
	copy_missing_cow "$repo/assets" "$isolated_game/assets"
	copy_missing_cow "$repo/cooked" "$isolated_game/cooked"
	if [ -n "$companion" ]; then
		isolated_keel="$session_dir/isolated/keel"
		make_detached_wt "$companion" "$isolated_keel"
		init_submodules "$companion" "$isolated_keel"
	fi
fi

tmp="${target}.tmp"
jq --arg ik "$isolated_keel" --arg ig "$isolated_game" \
	'.isolated_keel = (if $ik == "" then null else $ik end) | .isolated_game = (if $ig == "" then null else $ig end)' \
	"$target" >"$tmp" && mv "$tmp" "$target"

# Pin gate.sha256 for anti-cheat integrity verification.
sums="$session_dir/gate.sha256"
python3 - "$session_dir" "$target" "$here" "$sums" <<'PY'
import hashlib, os, sys
sess, target_path, scripts_dir, out_path = sys.argv[1:5]
files = [target_path] + [
    os.path.join(scripts_dir, name)
    for name in ("anticheat.py", "bench.sh", "score.py", "judge.sh", "visual.sh", "imgdiff.py", "verdict.sh", "lock_exec.py")
]
with open(out_path, "w") as out:
    for p in files:
        if os.path.exists(p):
            h = hashlib.sha256(open(p, "rb").read()).hexdigest()
            rel = os.path.relpath(os.path.abspath(p), os.path.abspath(sess))
            out.write(f"{h}  {rel}\n")
PY

echo "provision: ok (mode=$mode, isolated_keel=${isolated_keel:-none}, isolated_game=${isolated_game:-none}, gate.sha256 pinned)"
