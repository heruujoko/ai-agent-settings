---
name: toggle-jev
description: Turn the jev permission hook on or off, or check its status for Claude, Antigravity, and OMP.
disable-model-invocation: true
---

# Toggle the jev permission hook

Run `python3 <skill-directory>/toggle.py on|off|status` with optional
`--harness claude|agy|omp|all` (default `all`). An off setting persists until turned
on. When off, the harness's native permission system decides tool permissions.
Turning the hook on or off requires human permission while the hook is on.

This changes only the Claude, Antigravity, and OMP jev permission hooks. Other guards,
including the agent launch and PR thread guards, are unaffected. Delegation
model selection is also unaffected.
