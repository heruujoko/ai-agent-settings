#!/usr/bin/env python3
"""Run with python3 -I test-agent-guard.py (stdlib only)."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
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

with tempfile.TemporaryDirectory(prefix="agent guard test ") as tmp:
    target = Path(tmp) / "settings.json"
    original = {"model": "local-model", "env": {"KEEP": "unchanged"}, "hooks": {
        "SessionStart": [{"hooks": [{"type": "command", "command": "keep-session"}]}],
        "PreToolUse": [{"matcher": "Agent", "hooks": [{"type": "command", "command": "keep-agent"}]}],
    }}
    target.write_text(json.dumps(original))
    target.chmod(0o600)
    assert run("--install", str(target)).returncode == 0
    installed = json.loads(target.read_text())
    assert installed["model"] == original["model"] and installed["env"] == original["env"]
    assert installed["hooks"]["SessionStart"] == original["hooks"]["SessionStart"]
    assert installed["hooks"]["PreToolUse"][0] == original["hooks"]["PreToolUse"][0]
    owned = installed["hooks"]["PreToolUse"][1]
    assert owned["matcher"] == "^(Agent|Task)$"
    assert owned["hooks"][0]["onFailure"] == "block"
    assert "$HOME" in owned["hooks"][0]["command"] and str(ROOT) not in owned["hooks"][0]["command"]
    before = target.read_bytes()
    assert run("--install", str(target)).returncode == 0
    assert target.read_bytes() == before, "Install is not idempotent"
    assert target.stat().st_mode & 0o777 == 0o600
    assert run("--status", str(target)).returncode == 0
    assert run("--uninstall", str(target)).returncode == 0
    assert json.loads(target.read_text()) == original
    for invalid in ("{broken", "[]", '{"hooks":[]}', '{"hooks":{"PreToolUse":{}}}'):
        target.write_text(invalid)
        assert run("--install", str(target)).returncode != 0
        assert target.read_text() == invalid, "Malformed settings were overwritten"
    target.unlink()
    assert run("--install", str(target)).returncode == 0
    assert target.stat().st_mode & 0o777 == 0o600
    real = Path(tmp) / "real.json"
    target.rename(real)
    target.symlink_to(real)
    assert run("--install", str(target)).returncode == 0
    assert target.is_symlink(), "Settings symlink was replaced"
print("Agent guard checks passed")
