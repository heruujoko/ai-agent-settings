---
name: harness-setup
description: Use when installing or reconciling this repository's AI-agent configuration with existing Claude, Codex, Pi, DSH, or universal harness instructions.
---

# Harness setup

Reconcile policy before linking configuration. User-owned master instructions are input, never replacement targets.

## Procedure

1. Locate each installed harness master file:
   - Claude: `~/.claude/CLAUDE.md`
   - Codex: `~/.codex/AGENTS.md`
   - Universal: `~/.agents/AGENTS.md`
   - DSH: `~/.dsh/AGENTS.md`
   - Pi: `~/.pi/agent/AGENTS.md`
2. Resolve symlinks. A link into this repository is managed; a real file or external link is user scope.
3. For each user-scope file, compare its operational policy with repository `AGENTS.md`: delegation, execution tiers, checkout isolation, worktrees, review ownership, and sync ownership. Ignore unrelated prose.
4. Classify each difference:
   - **Additive** — a user requirement absent from repository policy. Update this repository's `AGENTS.md` narrowly, then report it.
   - **Compatible** — no repository change.
   - **Contradictory** — show both excerpts, affected harnesses, consequence, and a concrete resolution. Stop before editing policy or syncing.
   - **Capability claim** — verify through the host CLI or adapter. Do not claim a prompt/config can change an unavailable tool capability.
5. Run `./sync --status`, then `./sync` only when no contradiction remains. It must preserve real harness master files while linking missing or already managed resources.
6. Verify with `./sync --status`; confirm user master files remain non-symlink files or external links with unchanged content.

## Rules

- Never replace, move, back up, or write user-owned `CLAUDE.md` or `AGENTS.md` files.
- Never use a worktree unless the user explicitly requested one; a session may use at most one authorized worktree.
- If a harness cannot consume repository policy without replacing its master file, report that integration as unavailable. Do not fake an include mechanism.
- Shared checkout is a host capability. If the Agent adapter cannot provide it, report the exact blocker; neither this skill nor `CLAUDE.md` can alter the adapter schema.
- `AGENTS.md` is the cross-harness repository policy. Harness-specific files may describe host mechanics but must not contradict it.
