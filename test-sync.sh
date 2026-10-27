#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
TEST_HOME="$(mktemp -d)"
trap 'rm -rf "$TEST_HOME"' EXIT

assert_link() {
  local target="$1" expected="$2"
  if [ ! -L "$target" ]; then
    echo "Expected symlink: $target" >&2
    exit 1
  fi
  if [ "$(readlink "$target")" != "$expected" ]; then
    echo "Unexpected target for $target: $(readlink "$target")" >&2
    echo "Expected: $expected" >&2
    exit 1
  fi
}

assert_file() {
  local target="$1" expected="$2"
  if [ -L "$target" ] || [ ! -f "$target" ] || [ "$(cat "$target")" != "$expected" ]; then
    echo "User master file was changed: $target" >&2
    exit 1
  fi
}

# User-owned harness masters are never replaced by sync.
declare -a MASTER_FILES=(
  ".agents/AGENTS.md"
  ".dsh/AGENTS.md"
  ".claude/CLAUDE.md"
  ".pi/agent/AGENTS.md"
  ".codex/AGENTS.md"
)

for target in "${MASTER_FILES[@]}"; do
  mkdir -p "$(dirname "$TEST_HOME/$target")"
  printf 'user scope: %s\n' "$target" > "$TEST_HOME/$target"
done

HOME="$TEST_HOME" "$REPO_DIR/sync"
HOME="$TEST_HOME" "$REPO_DIR/sync" # idempotency
HOME="$TEST_HOME" "$REPO_DIR/sync" --status >/dev/null

for target in "${MASTER_FILES[@]}"; do
  assert_file "$TEST_HOME/$target" "user scope: $target"
done

# Non-master configuration remains managed by repository links.
assert_link "$TEST_HOME/.agents/agents" "$REPO_DIR/agents"
assert_link "$TEST_HOME/.agents/skills" "$REPO_DIR/skills"
assert_link "$TEST_HOME/.claude/agents" "$REPO_DIR/agents"
assert_link "$TEST_HOME/.claude/skills" "$REPO_DIR/skills"
assert_link "$TEST_HOME/.claude/commands" "$REPO_DIR/commands"
assert_link "$TEST_HOME/.pi/agent/agents" "$REPO_DIR/agents"
assert_link "$TEST_HOME/.pi/agent/skills" "$REPO_DIR/skills"
assert_link "$TEST_HOME/.pi/agent/commands" "$REPO_DIR/commands"
assert_link "$TEST_HOME/.omp/agent/agents" "$REPO_DIR/agents"
assert_link "$TEST_HOME/.codex/agents" "$REPO_DIR/agents"
assert_link "$TEST_HOME/.codex/skills" "$REPO_DIR/skills"
assert_link "$TEST_HOME/.codex/commands" "$REPO_DIR/commands"

for target in .agents/skills .claude/skills .pi/agent/skills .codex/skills; do
  for skill in l3 crew; do
    if [ ! -f "$TEST_HOME/$target/$skill/SKILL.md" ]; then
      echo "$skill skill not available through $target" >&2
      exit 1
    fi
  done
done

if [ "$(find "$TEST_HOME" -name '*.bak.*' | wc -l | tr -d ' ')" != "0" ]; then
  echo "sync created an unexpected backup" >&2
  exit 1
fi

HOME="$TEST_HOME" "$REPO_DIR/sync" --unlink >/dev/null

for target in "${MASTER_FILES[@]}"; do
  assert_file "$TEST_HOME/$target" "user scope: $target"
done

for target in \
  "$TEST_HOME/.agents/agents" \
  "$TEST_HOME/.agents/skills" \
  "$TEST_HOME/.claude/agents" \
  "$TEST_HOME/.pi/agent/agents" \
  "$TEST_HOME/.omp/agent/agents" \
  "$TEST_HOME/.codex/agents"
do
  if [ -e "$target" ] || [ -L "$target" ]; then
    echo "Managed target remains after unlink: $target" >&2
    exit 1
  fi
done

echo "sync integration test passed"
