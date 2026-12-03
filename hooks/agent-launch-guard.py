#!/usr/bin/env python3
"""Block Agent/Task launch overrides (isolation, effort) via PreToolUse hook."""
import json
import sys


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
        if len(sys.argv) != 1:
            raise ValueError("Usage: agent-launch-guard.py")
        code = guard()
    except (ValueError, OSError) as error:
        print(f"Agent launch guard error: {error}", file=sys.stderr)
        code = 2
    sys.exit(code)
