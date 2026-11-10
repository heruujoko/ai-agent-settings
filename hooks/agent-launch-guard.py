#!/usr/bin/env python3
"""Block Agent launch overrides; manage only this hook in user settings."""
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

COMMAND = 'python3 -I "$HOME/.claude/hooks/agent-launch-guard.py"'
ENTRY = {
    "matcher": "^(Agent|Task)$",
    "hooks": [{"type": "command", "command": COMMAND, "timeout": 5, "onFailure": "block"}],
}


def manage(action, filename):
    path = Path(filename).expanduser().resolve()
    exists = path.exists()
    settings = json.loads(path.read_text()) if exists else {}
    if not isinstance(settings, dict):
        raise ValueError("Settings must be a JSON object")
    hooks = settings.get("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("hooks must be an object")
    entries = hooks.get("PreToolUse", [])
    if not isinstance(entries, list) or any(not isinstance(e, dict) for e in entries):
        raise ValueError("PreToolUse must be a list of hook entries")
    # Exact equality identifies our owned entry; unrelated Agent hooks stay untouched.
    present = ENTRY in entries
    if action == "--status":
        enabled = present and not settings.get("disableAllHooks", False)
        print("Agent launch guard: " + ("installed" if enabled else "missing or disabled"))
        return 0 if enabled else 1
    if action == "--install" and settings.get("disableAllHooks", False):
        raise ValueError("Hooks are disabled; enable hooks explicitly before installing")
    if (action == "--install" and present) or (action == "--uninstall" and not present):
        return 0
    if action == "--install":
        settings.setdefault("hooks", {})["PreToolUse"] = entries + [ENTRY]
    else:
        hooks["PreToolUse"] = [e for e in entries if e != ENTRY]
        if not hooks["PreToolUse"]:
            del hooks["PreToolUse"]
        if not hooks:
            del settings["hooks"]
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if exists else 0o600
    fd, temporary = tempfile.mkstemp(prefix=".agent-guard-settings-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as output:
            os.fchmod(output.fileno(), mode)
            json.dump(settings, output, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return 0


def guard():
    payload = json.load(sys.stdin)
    if not isinstance(payload, dict) or not isinstance(payload.get("tool_name"), str):
        raise ValueError("Missing tool_name in hook payload")
    if payload["tool_name"] not in ("Agent", "Task"):
        return 0
    inputs = payload.get("tool_input")
    if not isinstance(inputs, dict):
        raise ValueError("Agent tool_input must be an object")
    forbidden = [key for key in ("isolation", "effort") if key in inputs]
    if forbidden:
        print(
            "Agent launch blocked: omit " + ", ".join(forbidden) +
            ". Shared checkout and default effort are required. "
            "Do not retry unchanged or disable this guard. "
            "An exception requires the user to explicitly change the guard via /hooks.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    try:
        if len(sys.argv) == 1:
            code = guard()
        elif len(sys.argv) == 3 and sys.argv[1] in ("--install", "--uninstall", "--status"):
            code = manage(sys.argv[1], sys.argv[2])
        else:
            raise ValueError("Usage: agent-launch-guard.py [--install|--uninstall|--status SETTINGS]")
    except (ValueError, OSError) as error:
        print(f"Agent launch guard error: {error}", file=sys.stderr)
        code = 2
    sys.exit(code)
