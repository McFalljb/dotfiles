#!/usr/bin/env bash
# Idempotent bootstrap for personal pi, Claude Code, and Gemini/Antigravity config.
# Everything Deckhand owns (bridge, desk, browser, memory, guardrails, shell, agents,
# ATLAS.md/chats starters) stays inside Deckhand; this script syncs only portable
# personal rules, settings overlays, packages, prompts, and skills.
#
# Never reads or writes credential files (auth.json, .credentials.json, etc.).
#
# Usage:
#   ./setup-agents.sh [--dry-run] [--update] [--skip-skills] [--optional name,name]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
AGENTS="$ROOT/agents"
AGENT_DIR="${PI_CODING_AGENT_DIR:-$HOME/.pi/agent}"
CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
GEMINI_DIR="$HOME/.gemini"
DECKHAND_DIR="${DECKHAND_HOME:-$HOME/Deckhand}"
SHARED_AGENTS_DIR="$HOME/.agents"
XDG_CFG="${XDG_CONFIG_HOME:-$HOME/.config}"
case "$XDG_CFG" in /*) ;; *) XDG_CFG="$HOME/.config" ;; esac

DRY=0
UPDATE=0
SKIP_SKILLS=0
OPTIONAL=""

while [ $# -gt 0 ]; do
	case "$1" in
		--dry-run) DRY=1; shift ;;
		--update) UPDATE=1; shift ;;
		--skip-skills) SKIP_SKILLS=1; shift ;;
		--optional) OPTIONAL="${2:?--optional requires a value}"; shift 2 ;;
		-h|--help)
			sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
			exit 0 ;;
		*) echo "unknown argument: $1" >&2; exit 2 ;;
	esac
done

TS="$(date +%Y%m%d-%H%M%S)"

run() {
	if [ "$DRY" = 1 ]; then
		printf 'would run:'
		printf ' %q' "$@"
		printf '\n'
	else
		"$@"
	fi
}

link_file() {
	local src="$1" dst="$2"
	local cur=""
	if [ -L "$dst" ]; then
		cur="$(readlink "$dst")"
		if [ "$cur" = "$src" ]; then
			echo "ok: $dst -> $src"
			return 0
		fi
		if [ "$DRY" = 1 ]; then
			echo "would relink: $dst -> $src (was $cur)"
			return 0
		fi
		rm "$dst"
	elif [ -e "$dst" ]; then
		if [ "$DRY" = 1 ]; then
			echo "would back up $dst -> $dst.bak-$TS and link -> $src"
			return 0
		fi
		mv "$dst" "$dst.bak-$TS"
		echo "backed up: $dst -> $dst.bak-$TS"
	fi
	if [ "$DRY" = 1 ]; then
		echo "would link: $dst -> $src"
	else
		mkdir -p "$(dirname "$dst")"
		ln -s "$src" "$dst"
		echo "linked: $dst -> $src"
	fi
}

merge_json() {
	local overlay="$1" target="$2" label="$3"
	node - "$overlay" "$target" "$label" "$DRY" "$TS" <<'JS'
const fs = require("fs");
const path = require("path");
const [overlayPath, targetPath, label, dryFlag, ts] = process.argv.slice(2);
const dry = dryFlag === "1";
const overlay = JSON.parse(fs.readFileSync(overlayPath, "utf8"));
let existing = {};
const existed = fs.existsSync(targetPath);
if (existed) {
	try {
		existing = JSON.parse(fs.readFileSync(targetPath, "utf8"));
	} catch (e) {
		console.error(`${label}: refusing to overwrite invalid JSON at ${targetPath}: ${e.message}`);
		process.exit(1);
	}
}
const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const deepMerge = (base, patch) => {
	const out = { ...base };
	for (const [k, v] of Object.entries(patch)) {
		if (isObj(v) && isObj(out[k])) out[k] = deepMerge(out[k], v);
		else out[k] = v;
	}
	return out;
};
const merged = deepMerge(existing, overlay);
const before = existed ? JSON.stringify(existing, null, 2) + "\n" : "";
const after = JSON.stringify(merged, null, 2) + "\n";
if (before === after) {
	console.log(`ok: ${targetPath} (${label})`);
	process.exit(0);
}
if (dry) {
	console.log(`would merge ${label} into ${targetPath}`);
	process.exit(0);
}
fs.mkdirSync(path.dirname(targetPath), { recursive: true });
if (existed) {
	const bak = `${targetPath}.bak-${ts}`;
	fs.copyFileSync(targetPath, bak);
	console.log(`backed up: ${targetPath} -> ${bak}`);
}
fs.writeFileSync(targetPath, after);
console.log(`updated: ${targetPath} (${label})`);
JS
}

seed_file() {
	local src="$1" dst="$2"
	if [ -e "$dst" ]; then
		if cmp -s "$src" "$dst"; then
			echo "ok: $dst"
			return 0
		fi
		if [ "$UPDATE" = 1 ]; then
			if [ "$DRY" = 1 ]; then
				echo "would update $dst from $src"
				return 0
			fi
			cp "$dst" "$dst.bak-$TS"
			cp "$src" "$dst"
			echo "updated: $dst (backup $dst.bak-$TS)"
			return 0
		fi
		echo "kept: $dst (pass --update to overwrite with $src)"
		return 0
	fi
	if [ "$DRY" = 1 ]; then
		echo "would seed: $dst from $src"
	else
		mkdir -p "$(dirname "$dst")"
		cp "$src" "$dst"
		echo "seeded: $dst"
	fi
}

# Sync a regular file (never a symlink, so Deckhand's O_NOFOLLOW checks pass),
# expanding {{HOME}} to this machine's $HOME.
sync_deckhand_file() {
	local src="$1" dst="$2"
	local tmp
	tmp="$(mktemp)"
	node - "$src" "$HOME" "$tmp" <<'JS'
const fs = require("fs");
const [src, home, out] = process.argv.slice(2);
const txt = fs.readFileSync(src, "utf8").replaceAll("{{HOME}}", home);
fs.writeFileSync(out, txt, "utf8");
JS
	if [ -f "$dst" ] && [ ! -L "$dst" ] && cmp -s "$tmp" "$dst"; then
		rm -f "$tmp"
		echo "ok: $dst"
		return 0
	fi
	if [ "$DRY" = 1 ]; then
		rm -f "$tmp"
		echo "would sync: $dst from $src"
		return 0
	fi
	mkdir -p "$(dirname "$dst")"
	if [ -L "$dst" ]; then
		rm "$dst"
	elif [ -e "$dst" ]; then
		cp "$dst" "$dst.bak-$TS"
		echo "backed up: $dst -> $dst.bak-$TS"
	fi
	mv "$tmp" "$dst"
	chmod 0644 "$dst"
	echo "synced: $dst"
}

# Sync a skill directory into a target root as regular files (Deckhand O_NOFOLLOW safe),
# expanding {{HOME}} inside SKILL.md and preserving executable bits on scripts.
sync_dir_rendered() {
	local src="$1" dst="$2"
	node - "$src" "$dst" "$HOME" "$DRY" <<'JS'
const fs = require("fs");
const path = require("path");
const [srcRoot, dstRoot, home, dryFlag] = process.argv.slice(2);
const dry = dryFlag === "1";
let changed = 0;
let total = 0;

function walk(dir) {
	for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
		if (ent.name === "__pycache__" || ent.name === ".DS_Store" || ent.name.endsWith(".pyc")) continue;
		const sp = path.join(dir, ent.name);
		const rel = path.relative(srcRoot, sp);
		const dp = path.join(dstRoot, rel);
		if (ent.isDirectory()) {
			walk(sp);
			continue;
		}
		if (!ent.isFile()) continue;
		total++;
		const st = fs.statSync(sp);
		const isMd = ent.name.endsWith(".md");
		const desired = isMd
			? Buffer.from(fs.readFileSync(sp, "utf8").replaceAll("{{HOME}}", home), "utf8")
			: fs.readFileSync(sp);
		let same = false;
		try {
			const lst = fs.lstatSync(dp);
			if (lst.isFile() && Buffer.compare(fs.readFileSync(dp), desired) === 0) same = true;
		} catch {}
		if (same) continue;
		changed++;
		if (!dry) {
			fs.mkdirSync(path.dirname(dp), { recursive: true });
			try {
				if (fs.lstatSync(dp).isSymbolicLink()) fs.unlinkSync(dp);
			} catch {}
			fs.writeFileSync(dp, desired);
			fs.chmodSync(dp, st.mode & 0o777);
		}
	}
}
walk(srcRoot);
if (changed === 0) {
	console.log(`ok: ${dstRoot} (${total} files)`);
} else if (dry) {
	console.log(`would sync: ${dstRoot} (${changed}/${total} file(s))`);
} else {
	console.log(`synced: ${dstRoot} (${changed}/${total} file(s))`);
}
JS
}

command -v node >/dev/null || { echo "node is required" >&2; exit 1; }

# 1. Unified global AGENTS.md across Deckhand, pi, Claude Code, and Gemini/Antigravity
link_file "$AGENTS/AGENTS.md" "$AGENT_DIR/AGENTS.md"
link_file "$AGENT_DIR/AGENTS.md" "$CLAUDE_DIR/CLAUDE.md"
link_file "$AGENT_DIR/AGENTS.md" "$GEMINI_DIR/AGENTS.md"
sync_deckhand_file "$AGENTS/AGENTS.md" "$DECKHAND_DIR/instructions/AGENTS.md"

# 1b. Non-built-in custom subagent profiles, skills, and shared toolkits
for f in "$AGENTS/profiles/"*.md; do
	[ -f "$f" ] || continue
	base="$(basename "$f")"
	sync_deckhand_file "$f" "$DECKHAND_DIR/instructions/agents/$base"
	if [ "$base" != "blender-artist.md" ]; then
		sync_deckhand_file "$f" "$SHARED_AGENTS_DIR/$base"
	fi
done

for d in "$AGENTS/skills/"*; do
	[ -d "$d" ] || continue
	name="$(basename "$d")"
	if [ "$name" = "find-docs" ]; then
		sync_dir_rendered "$d" "$SHARED_AGENTS_DIR/skills/$name"
	else
		sync_dir_rendered "$d" "$DECKHAND_DIR/skills/$name"
	fi
done

if [ -d "$AGENTS/shared/perf" ]; then
	sync_dir_rendered "$AGENTS/shared/perf" "$SHARED_AGENTS_DIR/shared/perf"
fi

# 2. Pi packages, settings overlay, panel configs, and custom prompts
if command -v pi >/dev/null; then
	PLAN="$(node - "$AGENTS/pi/packages.json" "$AGENT_DIR/settings.json" "$OPTIONAL" <<'JS'
const fs = require("fs");
const [manifestPath, settingsPath, optional] = process.argv.slice(2);
const m = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
let configured = [];
try {
	configured = (JSON.parse(fs.readFileSync(settingsPath, "utf8")).packages || []).map((p) => (typeof p === "string" ? p : p.source));
} catch {}
const nameOf = (spec) => spec.replace(/^npm:/, "").replace(/^(@?[^@]+)@.*$/, "$1");
const wanted = optional.split(",").filter(Boolean);
const unknown = wanted.filter((n) => !(m.optional || []).some((p) => p.name === n));
if (unknown.length) {
	console.error(`unknown --optional package(s): ${unknown.join(", ")}`);
	process.exit(2);
}
for (const p of [...(m.recommended || []), ...(m.optional || []).filter((x) => wanted.includes(x.name))]) {
	const have = configured.find((c) => typeof c === "string" && nameOf(c) === p.name) || "-";
	console.log(`${p.spec}\t${p.name}\t${have}`);
}
JS
	)"
	while IFS=$'\t' read -r spec name have; do
		[ -n "$spec" ] || continue
		if [ "$have" = "-" ]; then
			echo "installing $spec"
			run pi install "$spec"
		elif [ "$have" = "$spec" ]; then
			echo "ok: $spec"
		elif [ "$UPDATE" = 1 ]; then
			echo "updating $have -> $spec"
			run pi install "$spec"
		else
			echo "kept: $name ($have; pass --update for $spec)"
		fi
	done <<< "$PLAN"

	# Apply any structured package entries (e.g. prompt exclusions on pi-subagents)
	node - "$AGENTS/pi/packages.json" "$AGENT_DIR/settings.json" "$DRY" "$TS" <<'JS'
const fs = require("fs");
const [manifestPath, settingsPath, dryFlag, ts] = process.argv.slice(2);
if (!fs.existsSync(settingsPath)) process.exit(0);
const m = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
const s = JSON.parse(fs.readFileSync(settingsPath, "utf8"));
if (!Array.isArray(s.packages)) process.exit(0);
const nameOf = (spec) => spec.replace(/^npm:/, "").replace(/^(@?[^@]+)@.*$/, "$1");
let changed = false;
for (const pkg of [...(m.recommended || []), ...(m.optional || [])]) {
	if (!pkg.entry) continue;
	const idx = s.packages.findIndex((p) => {
		const src = typeof p === "string" ? p : p?.source;
		return typeof src === "string" && nameOf(src) === pkg.name;
	});
	if (idx < 0) continue;
	const cur = s.packages[idx];
	const curSrc = typeof cur === "string" ? cur : cur.source;
	const desired = { ...pkg.entry, source: curSrc };
	if (JSON.stringify(cur) !== JSON.stringify(desired)) {
		s.packages[idx] = desired;
		changed = true;
	}
}
if (!changed) process.exit(0);
if (dryFlag === "1") {
	console.log(`would apply package filters in ${settingsPath}`);
	process.exit(0);
}
fs.copyFileSync(settingsPath, `${settingsPath}.bak-${ts}`);
fs.writeFileSync(settingsPath, JSON.stringify(s, null, 2) + "\n");
console.log(`updated: ${settingsPath} (package filters)`);
JS
else
	echo "note: pi not found on PATH; skipping pi package installs (still syncing config/rules)"
fi

merge_json "$AGENTS/pi/settings.overlay.json" "$AGENT_DIR/settings.json" "pi settings overlay"
merge_json "$AGENTS/pi/subagent.json" "$AGENT_DIR/extensions/subagent/config.json" "pi-subagents config"
seed_file "$AGENTS/pi/rpiv-todo.json" "$XDG_CFG/rpiv-todo/config.json"

for f in "$AGENTS/pi/prompts/"*.md; do
	[ -f "$f" ] || continue
	link_file "$f" "$AGENT_DIR/prompts/$(basename "$f")"
done

# 3. Claude Code settings overlay and personal skills
merge_json "$AGENTS/claude/settings.overlay.json" "$CLAUDE_DIR/settings.json" "Claude Code settings overlay"
for d in "$AGENTS/claude/skills/"*; do
	[ -d "$d" ] || continue
	link_file "$d" "$CLAUDE_DIR/skills/$(basename "$d")"
done

# 4. External skill packs (optional, skipped with --skip-skills)
if [ "$SKIP_SKILLS" = 0 ] && command -v npx >/dev/null; then
	node - "$AGENTS/skills.json" <<'JS' | while IFS=$'\t' read -r repo skill; do
const fs = require("fs");
const m = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
for (const p of m.packs || []) console.log(`${p.repo}\t${p.skill || ""}`);
JS
		[ -n "$repo" ] || continue
		if [ -n "$skill" ]; then
			run npx --yes skills add "$repo" --skill "$skill" -g -y
		else
			run npx --yes skills add "$repo" -g -y
		fi
	done
elif [ "$SKIP_SKILLS" = 1 ]; then
	echo "skipped: external skill packs (--skip-skills)"
fi

echo ""
echo "Done. Next (local per machine — never stored in dotfiles):"
echo "  - pi: run 'pi' and '/login' for your providers"
echo "  - Claude Code: run 'claude /login'"
echo "  - Antigravity: sign in via Deckhand Settings -> Antigravity (or '/antigravity login')"
