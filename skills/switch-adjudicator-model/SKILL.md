---
name: switch-adjudicator-model
description: Switch the permission hook or adjudicator model to clef, use jev again, toggle jev and clef, or check which model the hook is using.
---

# Switch the adjudicator model

Use this skill when asked to switch the permission hook between jev and clef.
Run `python3 <skill-directory>/switch_model.py --status`, then run
`python3 <skill-directory>/switch_model.py <alias>` with one of `jev`, `clef`,
`clef-2`, `clef-flash`, or `clef-omni`. Run `--status` again to confirm.

The script updates installed Claude, OMP, and Gemini harness configuration.
Clef requires the Cloudflare provider. `AGENT_STACK_MODEL`, when set, overrides
the saved choice; the script warns about that override without displaying it.

For clef, each harness must already have `"provider": "cloudflare"` saved in
its own `config.json` (for example `~/.claude/agent-stack/config.json`); if it
is missing, the script refuses to write that harness and exits 1. Add the line
`"provider": "cloudflare"` (see the setup skill or `./tools/stack install`)
and run the switch again. Switching back to `jev` never needs a provider.
