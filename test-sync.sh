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
  ".gemini/GEMINI.md"
)

for target in "${MASTER_FILES[@]}"; do
  mkdir -p "$(dirname "$TEST_HOME/$target")"
  printf 'user scope: %s\n' "$target" > "$TEST_HOME/$target"
done

printf '%s\n' '{"model":"keep-model","hooks":{"SessionStart":[{"hooks":[{"type":"command","command":"keep-hook"}]}]}}' > "$TEST_HOME/.claude/settings.json"
HOME="$TEST_HOME" "$REPO_DIR/sync"
HOME="$TEST_HOME" "$REPO_DIR/sync" # idempotency
python3 -I - "$TEST_HOME/.claude/settings.json" <<'PY'
import json, sys
with open(sys.argv[1]) as source:
    settings = json.load(source)
assert settings['model'] == 'keep-model'
assert settings['hooks']['SessionStart'][0]['hooks'][0]['command'] == 'keep-hook'
entries = settings['hooks']['PreToolUse']
assert len(entries) == 1 and entries[0]['matcher'] == '^(Agent|Task)$'
assert entries[0]['hooks'][0]['onFailure'] == 'block'
PY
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
assert_link "$TEST_HOME/.claude/hooks/agent-launch-guard.py" "$REPO_DIR/hooks/agent-launch-guard.py"
printf '%s\n' '{"tool_name":"Agent","tool_input":{"prompt":"probe"}}' | HOME="$TEST_HOME" sh -c 'python3 -I "$HOME/.claude/hooks/agent-launch-guard.py"'
if printf '%s\n' '{"tool_name":"Agent","tool_input":{"isolation":"worktree"}}' | HOME="$TEST_HOME" sh -c 'python3 -I "$HOME/.claude/hooks/agent-launch-guard.py"'; then
  printf 'Installed guard allowed isolation\n' >&2
  exit 1
fi
assert_link "$TEST_HOME/.pi/agent/agents" "$REPO_DIR/agents"
assert_link "$TEST_HOME/.pi/agent/skills" "$REPO_DIR/skills"
assert_link "$TEST_HOME/.pi/agent/commands" "$REPO_DIR/commands"
assert_link "$TEST_HOME/.omp/agent/agents" "$REPO_DIR/agents"
assert_link "$TEST_HOME/.codex/agents" "$REPO_DIR/agents"
assert_link "$TEST_HOME/.codex/skills" "$REPO_DIR/skills"
assert_link "$TEST_HOME/.codex/commands" "$REPO_DIR/commands"
assert_link "$TEST_HOME/.gemini/skills" "$REPO_DIR/skills"
assert_link "$TEST_HOME/.gemini/config/agents" "$REPO_DIR/agents"
assert_link "$TEST_HOME/.gemini/config/skills" "$REPO_DIR/skills"
assert_link "$TEST_HOME/.gemini/antigravity/global_workflows" "$REPO_DIR/commands"

if [ "$(find "$TEST_HOME" -name '*.bak.*' | wc -l | tr -d ' ')" != "0" ]; then
  echo "sync created an unexpected backup" >&2
  exit 1
fi

HOME="$TEST_HOME" "$REPO_DIR/sync" --unlink >/dev/null
python3 -I - "$TEST_HOME/.claude/settings.json" <<'PY'
import json, sys
with open(sys.argv[1]) as source:
    settings = json.load(source)
assert settings == {'model': 'keep-model', 'hooks': {'SessionStart': [{'hooks': [{'type': 'command', 'command': 'keep-hook'}]}]}}
PY

for target in "${MASTER_FILES[@]}"; do
  assert_file "$TEST_HOME/$target" "user scope: $target"
done

for target in \
  "$TEST_HOME/.agents/agents" \
  "$TEST_HOME/.agents/skills" \
  "$TEST_HOME/.claude/agents" \
  "$TEST_HOME/.claude/hooks/agent-launch-guard.py" \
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
