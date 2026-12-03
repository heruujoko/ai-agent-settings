#!/usr/bin/env python3
"""Run with python3 -I tools/tests/test_agent_guard.py (stdlib only)."""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
GUARD = ROOT / "hooks" / "agent-launch-guard.py"


def run(*args, payload=None):
    return subprocess.run(
        [sys.executable, "-I", str(GUARD), *args],
        input=payload, text=True, capture_output=True,
    )


assert GUARD.is_file(), "Agent launch guard is not implemented"
for name in ("Agent", "Task"):
    clean = {"tool_name": name, "tool_input": {"prompt": "[SUBAGENT TASK] test"}}
    result = run(payload=json.dumps(clean))
    assert result.returncode == 0 and not result.stdout, result
    for field, value in (("isolation", "worktree"), ("isolation", "remote"),
                         ("effort", "high"), ("effort", None)):
        bad = {**clean, "tool_input": {**clean["tool_input"], field: value}}
        result = run(payload=json.dumps(bad))
        assert result.returncode == 2 and field in result.stderr, result
for payload in ("{", "[]", "null", "{}", '{"tool_name":"Agent","tool_input":[]}'):
    result = run(payload=payload)
    assert result.returncode == 2, (payload, result)
assert run(payload='{"tool_name":"Read","tool_input":{"effort":"high"}}').returncode == 0
assert run("--unexpected-arg", payload='{"tool_name":"Read","tool_input":{}}').returncode == 2
print("Agent guard checks passed")
