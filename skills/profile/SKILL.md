---
name: profile
description: Switch the active evaluation profile for agent-stack. Lists available profiles (developer, office-design, browsing, and any custom profiles), shows the current active profile, and switches to a user-selected profile. Changes apply globally to all subsequent agent-stack evaluations without restart.
disable-model-invocation: true
---

# Switch evaluation profile

The Codex profile store is inert: no jev hook installed on Codex reads it.

Show or change the active evaluation profile. Changes apply globally to all subsequent agent-stack evaluations without restart.

## Commands

### List all profiles

Claude Code:

    python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks/adjudicator/profiles.py" list

Antigravity (`agy`):

    python3 -I "${PLUGIN_ROOT}/hooks/adjudicator/profiles.py" --agy list

Codex:

    python3 -I "<path-to-agent-stack>/hooks/adjudicator/profiles.py" --codex list

Output: JSON with `active`, `builtin` (developer, office-design, browsing), and `custom` (user-defined profiles).

### Show active profile

Claude Code:

    python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks/adjudicator/profiles.py" show

Antigravity (`agy`):

    python3 -I "${PLUGIN_ROOT}/hooks/adjudicator/profiles.py" --agy show

Codex:

    python3 -I "<path-to-agent-stack>/hooks/adjudicator/profiles.py" --codex show

Output: JSON with `active` field naming the current profile.

### Switch profile

Claude Code:

    python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks/adjudicator/profiles.py" switch NAME

Antigravity (`agy`):

    python3 -I "${PLUGIN_ROOT}/hooks/adjudicator/profiles.py" --agy switch NAME

Codex:

    python3 -I "<path-to-agent-stack>/hooks/adjudicator/profiles.py" --codex switch NAME

Where `NAME` is one of: `developer`, `office-design`, `browsing`, or any custom profile name.

Output: JSON with `active` field confirming the switch.

## Workflow

1. Run `list` to show available profiles and the current active profile.
2. Ask the user which profile to switch to.
3. Run `switch NAME` with the user's choice.
4. Confirm the switch succeeded (output shows the new active profile).

## Notes

- The switch applies globally to all agent-stack sessions for that harness; no restart needed.
- The next evaluation reads the updated profile from `~/.claude/agent-stack/profiles.json` (Claude Code), `~/.gemini/agent-stack/profiles.json` (Antigravity), or `~/.codex/agent-stack/profiles.json` (Codex, inert without a hook).
- If the profile file is corrupted, agent-stack asks the human (fail-to-human).
- Custom profiles must be created separately via the `create-profile` skill.
- Pass only a validated profile slug as `NAME`, quoted as a single argument; never execute user text as shell source.
- Profiles are context, not authorization. Do not bypass a permission prompt to manage profiles.
- `ask_before` is model guidance, not a guaranteed prompt; explicit native permissions can resolve eligible asks.
