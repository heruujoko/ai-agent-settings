#!/usr/bin/env python3
"""Remind Skill-tool callers of agent-stack engineering lenses per workflow phase.

Harness-agnostic advisory hook:
- CLI: `--skill <name>` for direct invocation.
- Claude PreToolUse payload: `{"tool_name": "Skill", "tool_input": {"skill": "..."}}`.
- Antigravity (agy) payload: `{"toolCall": {"name": "...", "args": {"skill": "..."}}}`
  (or `args.name` when `toolCall.name` is a Skill tool).
- Strips plugin namespace prefixes (e.g. `agent-stack:codework` -> `codework`).
- Emits advisory reminder on stderr and always exits 0 (never blocks).
"""
import json
import sys

# triggering skill -> phase reminder text
PHASE_REMINDERS = {
    "codework": (
        "agent-stack codework wiring: brainstorming/planning phase -> apply "
        "educate-me, feature-maze, observability-by-design; "
        "execute phase -> pass atomic-change and observability-by-design "
        "to the code-executor prompt; review phase -> apply feature-maze and "
        "observability-by-design lenses; commit phase -> apply atomic-change."
    ),
    "brainstorming": (
        "agent-stack brainstorming wiring: apply educate-me (hypothesis before "
        "approach), feature-maze (fit with the larger system), and "
        "observability-by-design (how will this look when it fails?) while "
        "exploring intent and shaping the design."
    ),
    "tdd": (
        "agent-stack tdd wiring: keep changes small and reviewable (atomic-change); "
        "a test that catches a flaky failure belongs in the suite (build-the-lever)."
    ),
    "systematic-debugging": (
        "agent-stack debugging wiring: form the hypothesis from first-hand evidence before "
        "committing to a fix (educate-me); when the fix recurs, build the lever "
        "(build-the-lever)."
    ),
}


def extract_skill_name(payload):
    """Extract a skill name from a Claude or Antigravity (agy) hook payload."""
    if not isinstance(payload, dict):
        return None
    # Antigravity (agy) payload
    tool_call = payload.get("toolCall")
    if isinstance(tool_call, dict):
        args = tool_call.get("args")
        if isinstance(args, dict):
            skill = args.get("skill")
            if isinstance(skill, str) and skill.strip():
                return skill.strip()
            tc_name = tool_call.get("name")
            if isinstance(tc_name, str) and tc_name.lower() == "skill":
                name = args.get("name")
                if isinstance(name, str) and name.strip():
                    return name.strip()
        return None
    # Claude PreToolUse payload
    if payload.get("tool_name") == "Skill":
        inputs = payload.get("tool_input")
        if isinstance(inputs, dict):
            skill = inputs.get("skill")
            if isinstance(skill, str) and skill.strip():
                return skill.strip()
    return None


def reminder(skill_name):
    if not isinstance(skill_name, str) or not skill_name:
        return None
    normalized = skill_name.split(":")[-1].strip()
    return PHASE_REMINDERS.get(normalized)


def main(argv=None, stdin=None):
    argv = sys.argv[1:] if argv is None else argv
    stdin = sys.stdin if stdin is None else stdin
    try:
        if len(argv) == 2 and argv[0] == "--skill":
            name = argv[1]
        elif len(argv) == 0:
            payload = json.load(stdin)
            name = extract_skill_name(payload)
        else:
            return 0
        text = reminder(name)
        if text:
            print(text, file=sys.stderr)
    except (ValueError, OSError, json.JSONDecodeError):
        pass  # advisory hook: never block on malformed input or its own failure
    return 0


if __name__ == "__main__":
    sys.exit(main())
