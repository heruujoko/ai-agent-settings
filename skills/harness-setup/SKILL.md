---
name: harness-setup
description: Use when installing or reconciling this repository's agent-stack configuration with existing Claude, Codex, or Antigravity harness instructions.
---

# Harness setup

Reconcile policy before installing `agent-stack`. User-owned master instructions are input, never replacement targets.

## Procedure

1. Locate each installed harness master file:
   - Claude: `~/.claude/CLAUDE.md`
   - Codex: `~/.codex/AGENTS.md`
   - Antigravity (`agy`): `~/.gemini/GEMINI.md`
2. Check whether each file exists. Existing user-owned master files are preserved untouched by `./tools/stack install`.
3. For each user-scope file, compare its operational policy with repository `AGENTS.md`: delegation, execution tiers, checkout isolation, worktrees, review ownership, and install ownership. Ignore unrelated prose.
4. Classify each difference:
   - **Additive** — a user requirement absent from repository policy. Update this repository's `AGENTS.md` narrowly, then report it.
   - **Compatible** — no repository change.
   - **Contradictory** — show both excerpts, affected harnesses, consequence, and a concrete resolution. Stop before editing policy or installing.
   - **Capability claim** — verify through the host CLI or adapter. Do not claim a prompt/config can change an unavailable tool capability.
5. Run `./tools/stack status`, then `./tools/stack install` only when no contradiction remains. It packages skills and hooks as self-contained plugins with zero symlinks and preserves existing master files.
6. Verify with `./tools/stack status`; confirm user master files remain unchanged.

## Rules

- Never replace, move, back up, or overwrite user-owned `CLAUDE.md`, `GEMINI.md`, or `AGENTS.md` files.
- Never use a worktree unless the user explicitly requested one; a session may use at most one authorized worktree.
- If a harness cannot consume repository policy without replacing its master file, report that integration as unavailable. Do not fake an include mechanism.
- Shared checkout is a host capability. If the Agent adapter cannot provide it, report the exact blocker; neither this skill nor `AGENTS.md` can alter the adapter schema.
- `AGENTS.md` is the cross-harness repository policy. Harness-specific files may describe host mechanics but must not contradict it.
