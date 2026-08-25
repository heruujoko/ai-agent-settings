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

# Confirm a new target preserves and later restores pre-existing content.
mkdir -p "$TEST_HOME/.dsh"
printf 'existing dsh instructions\n' > "$TEST_HOME/.dsh/AGENTS.md"

HOME="$TEST_HOME" "$REPO_DIR/sync"
HOME="$TEST_HOME" "$REPO_DIR/sync" # idempotency
HOME="$TEST_HOME" "$REPO_DIR/sync" --status >/dev/null

# Additive universal and DSH mappings.
assert_link "$TEST_HOME/.agents/AGENTS.md" "$REPO_DIR/AGENTS.md"
assert_link "$TEST_HOME/.agents/agents" "$REPO_DIR/agents"
assert_link "$TEST_HOME/.agents/skills" "$REPO_DIR/skills"
assert_link "$TEST_HOME/.dsh/AGENTS.md" "$REPO_DIR/AGENTS.md"

# Existing mappings remain direct links to their original repository sources.
assert_link "$TEST_HOME/.claude/CLAUDE.md" "$REPO_DIR/CLAUDE.md"
assert_link "$TEST_HOME/.claude/agents" "$REPO_DIR/agents"
assert_link "$TEST_HOME/.claude/skills" "$REPO_DIR/skills"
assert_link "$TEST_HOME/.claude/commands" "$REPO_DIR/commands"
assert_link "$TEST_HOME/.pi/agent/AGENTS.md" "$REPO_DIR/AGENTS.md"
assert_link "$TEST_HOME/.pi/agent/agents" "$REPO_DIR/agents"
assert_link "$TEST_HOME/.pi/agent/skills" "$REPO_DIR/skills"
assert_link "$TEST_HOME/.pi/agent/commands" "$REPO_DIR/commands"
assert_link "$TEST_HOME/.codex/AGENTS.md" "$REPO_DIR/COMBINED_USER_SCOPE.md"
assert_link "$TEST_HOME/.codex/agents" "$REPO_DIR/agents"
assert_link "$TEST_HOME/.codex/skills" "$REPO_DIR/skills"
assert_link "$TEST_HOME/.codex/commands" "$REPO_DIR/commands"

backup_count="$(find "$TEST_HOME/.dsh" -maxdepth 1 -name 'AGENTS.md.bak.*' | wc -l | tr -d ' ')"
if [ "$backup_count" != "1" ]; then
  echo "Expected exactly one DSH backup, found $backup_count" >&2
  exit 1
fi

HOME="$TEST_HOME" "$REPO_DIR/sync" --unlink >/dev/null

if [ -L "$TEST_HOME/.dsh/AGENTS.md" ] || [ "$(cat "$TEST_HOME/.dsh/AGENTS.md")" != "existing dsh instructions" ]; then
  echo "DSH instructions backup was not restored" >&2
  exit 1
fi

for target in \
  "$TEST_HOME/.agents/AGENTS.md" \
  "$TEST_HOME/.agents/agents" \
  "$TEST_HOME/.agents/skills" \
  "$TEST_HOME/.claude/CLAUDE.md" \
  "$TEST_HOME/.pi/agent/AGENTS.md" \
  "$TEST_HOME/.codex/AGENTS.md"
do
  if [ -e "$target" ] || [ -L "$target" ]; then
    echo "Managed target remains after unlink: $target" >&2
    exit 1
  fi
done

echo "sync integration test passed"
