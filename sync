#!/usr/bin/env bash
# sync-symlinks.sh — Manage AI agent config symlinks
#
# Usage:
#   ./sync-symlinks.sh          # Create/update all symlinks (backs up existing files)
#   ./sync-symlinks.sh --unlink # Remove symlinks, restore backups if they exist
#   ./sync-symlinks.sh --status # Show current symlink state
#
# Mapping: repo-relative-file → home-directory-target
# The repo is the source of truth; home dir files become symlinks pointing back.

set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
BACKUP_SUFFIX=".bak.$(date +%Y%m%d%H%M%S)"

# ── Mapping: (repo-relative source, home-dir target) ──────────────────────
# Each pair: source_file target_path
LINKS=(
  "CLAUDE.md"              "$HOME/.claude/CLAUDE.md"
  "AGENTS.md"              "$HOME/.pi/agent/AGENTS.md"
  "COMBINED_USER_SCOPE.md" "$HOME/.codex/AGENTS.md"
)

# ── Colors ────────────────────────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# ── Helpers ────────────────────────────────────────────────────────────────
info()  { echo -e "${CYAN}ℹ${NC}  $*"; }
ok()    { echo -e "${GREEN}✓${NC}  $*"; }
warn()  { echo -e "${YELLOW}⚠${NC}  $*"; }
err()   { echo -e "${RED}✗${NC}  $*"; }

# Iterate over LINKS pairs: for each pair, run $1(src_rel, target)
foreach_link() {
  local fn="$1"
  local i=0
  while [ $i -lt "${#LINKS[@]}" ]; do
    local src_rel="${LINKS[$i]}"
    local target="${LINKS[$((i+1))]}"
    i=$((i+2))
    "$fn" "$src_rel" "$target"
  done
}

# ── Status ────────────────────────────────────────────────────────────────
status_one() {
  local src_rel="$1" target="$2"
  local src_abs="$REPO_DIR/$src_rel"

  printf "  %-30s → %s\n" "$src_rel" "$target"

  if [ ! -f "$src_abs" ]; then
    warn "  Source missing: $src_abs"
    return
  fi

  if [ -L "$target" ]; then
    local current
    current="$(readlink "$target")"
    if [ "$current" = "$src_abs" ]; then
      ok "  Symlink correct"
    else
      warn "  Symlink points elsewhere: $current"
    fi
  elif [ -f "$target" ]; then
    warn "  Real file (not a symlink)"
  elif [ ! -e "$target" ]; then
    info "  Does not exist"
  fi
  echo
}

status() {
  echo -e "${CYAN}═══ Symlink Status ═══${NC}"
  foreach_link status_one
}

# ── Sync (create/update symlinks) ──────────────────────────────────────────
sync_one() {
  local src_rel="$1" target="$2"
  local src_abs="$REPO_DIR/$src_rel"
  local target_dir
  target_dir="$(dirname "$target")"

  # Check source exists
  if [ ! -f "$src_abs" ]; then
    err "Source not found: $src_abs — skipping"
    return
  fi

  # Create target directory if needed
  mkdir -p "$target_dir"

  # If target is a real file (not a symlink), back it up
  if [ -f "$target" ] && [ ! -L "$target" ]; then
    local backup="${target}${BACKUP_SUFFIX}"
    mv "$target" "$backup"
    warn "Backed up: $target → $backup"
  fi

  # Create/update symlink
  ln -sf "$src_abs" "$target"
  ok "$target → $src_abs"
}

sync() {
  echo -e "${CYAN}═══ Syncing Symlinks ═══${NC}"
  foreach_link sync_one
}

# ── Unlink (remove symlinks, restore backups) ─────────────────────────────
unlink_one() {
  local src_rel="$1" target="$2"

  if [ ! -L "$target" ]; then
    if [ -f "$target" ]; then
      info "Not a symlink, skipping: $target"
    else
      info "Does not exist, skipping: $target"
    fi
    return
  fi

  # Remove symlink
  rm "$target"
  ok "Removed symlink: $target"

  # Look for most recent backup
  local backup_dir
  backup_dir="$(dirname "$target")"
  local backup_base
  backup_base="$(basename "$target")"
  local latest_backup
  latest_backup="$(ls -t "${backup_dir}/${backup_base}.bak."* 2>/dev/null | head -1 || true)"

  if [ -n "$latest_backup" ] && [ -f "$latest_backup" ]; then
    mv "$latest_backup" "$target"
    ok "Restored backup: $latest_backup → $target"
  else
    info "No backup found for $target"
  fi
}

unlink() {
  echo -e "${CYAN}═══ Unlinking Symlinks ═══${NC}"
  foreach_link unlink_one
}

# ── Main ──────────────────────────────────────────────────────────────────
case "${1:-}" in
  --status|-s)
    status
    ;;
  --unlink|-u)
    unlink
    ;;
  --help|-h)
    echo "Usage: $(basename "$0") [--status|--unlink|--help]"
    echo
    echo "  (no flag)   Create/update all symlinks (backs up existing files)"
    echo "  --status    Show current symlink state"
    echo "  --unlink    Remove symlinks, restore latest backups"
    echo "  --help      Show this help"
    ;;
  "")
    sync
    ;;
  *)
    err "Unknown option: $1"
    echo "Usage: $(basename "$0") [--status|--unlink|--help]"
    exit 1
    ;;
esac
