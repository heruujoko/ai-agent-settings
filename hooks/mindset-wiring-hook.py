#!/usr/bin/env python3
"""Remind Skill-tool callers of mindset skills; manage only this hook in user settings.

Two jobs:
1. When the Skill tool invokes codework, brainstorming, or an executor-relevant
   skill, add a non-blocking reminder naming the mindset skills for that phase
   (exit 0 with stderr text -> advisory, does not block the call).
2. When a mindset skill is invoked but is not installed on the skills path,
   point the caller at the mindset set so it can offer installation (advisory).
"""
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

COMMAND = 'python3 -I "$HOME/.claude/hooks/mindset-wiring-hook.py"'
ENTRY = {
    "matcher": "^Skill$",
    "hooks": [{"type": "command", "command": COMMAND, "timeout": 5}],
}

# mindset skill -> skills directory that must contain it
MINDSET_SKILLS = (
    "mindset-atomic-change",
    "mindset-build-the-lever",
    "mindset-delegates",
    "mindset-educate-me",
    "mindset-feature-maze",
    "mindset-observability-by-design",
)

# triggering skill -> phase reminder text (mindset skills to apply)
PHASE_REMINDERS = {
    "codework": (
        "codework mindset wiring: brainstorming/planning phase -> apply "
        "mindset-educate-me, mindset-feature-maze, mindset-observability-by-design; "
        "execute phase -> pass mindset-atomic-change and mindset-observability-by-design "
        "to the code-executor prompt; review phase -> apply mindset-feature-maze and "
        "mindset-observability-by-design lenses; commit phase -> apply mindset-atomic-change."
    ),
    "brainstorming": (
        "brainstorming mindset wiring: apply mindset-educate-me (hypothesis before "
        "approach), mindset-feature-maze (fit with the larger system), and "
        "mindset-observability-by-design (how will this look when it fails?) while "
        "exploring intent and shaping the design."
    ),
    "tdd": (
        "tdd mindset wiring: keep changes small and reviewable (mindset-atomic-change); "
        "a test that catches a flaky failure belongs in the suite (mindset-build-the-lever)."
    ),
    "systematic-debugging": (
        "debugging mindset wiring: form the hypothesis from first-hand evidence before "
        "committing to a fix (mindset-educate-me); when the fix recurs, build the lever "
        "(mindset-build-the-lever)."
    ),
}


def reminder(skill_name):
    skill_dir = Path(
        os.environ.get("CLAUDE_SKILLS_DIR", Path.home() / ".claude" / "skills")
    )
    installed = (skill_dir / skill_name / "SKILL.md").is_file()

    text = None
    if skill_name in PHASE_REMINDERS:
        text = PHASE_REMINDERS[skill_name]
        missing = [s for s in MINDSET_SKILLS if not (skill_dir / s / "SKILL.md").is_file()]
        if missing:
            text += (
                " NOTE: mindset skills not installed: " + ", ".join(missing) +
                ". Ask the user whether to install the mindset set (see the "
                "mindset-* skills in ai-agent-settings/skills/) before continuing."
            )
    elif skill_name in MINDSET_SKILLS and not installed:
        text = (
            skill_name + " is a mindset skill but is not installed at " +
            str(skill_dir / skill_name) + ". Ask the user whether to install the "
            "mindset set (ai-agent-settings/skills/mindset-*) before proceeding "
            "without it."
        )
    return text


def hook():
    payload = json.load(sys.stdin)
    if not isinstance(payload, dict) or payload.get("tool_name") != "Skill":
        return 0
    inputs = payload.get("tool_input")
    if not isinstance(inputs, dict):
        return 0
    name = inputs.get("skill")
    if not isinstance(name, str) or not name:
        return 0
    # Plugin namespaced skills (plugin:skill) never match the mindset set.
    name = name.split(":")[-1]
    text = reminder(name)
    if text:
        print(text, file=sys.stderr)
    return 0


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
    # Exact equality identifies our owned entry; unrelated Skill hooks stay untouched.
    present = ENTRY in entries
    if action == "--status":
        enabled = present and not settings.get("disableAllHooks", False)
        print("Mindset wiring hook: " + ("installed" if enabled else "missing or disabled"))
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
    fd, temporary = tempfile.mkstemp(prefix=".mindset-hook-settings-", dir=path.parent)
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


if __name__ == "__main__":
    try:
        if len(sys.argv) == 1:
            code = hook()
        elif len(sys.argv) == 3 and sys.argv[1] in ("--install", "--uninstall", "--status"):
            code = manage(sys.argv[1], sys.argv[2])
        else:
            raise ValueError("Usage: mindset-wiring-hook.py [--install|--uninstall|--status SETTINGS]")
    except (ValueError, OSError, json.JSONDecodeError) as error:
        print(f"Mindset wiring hook error: {error}", file=sys.stderr)
        code = 0  # advisory hook: never block on its own failure
    sys.exit(code)
