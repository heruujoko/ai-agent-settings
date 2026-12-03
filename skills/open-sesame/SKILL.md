---
name: open-sesame
description: "Use when setting up or auditing the builder, planner, and butler agent trio on a machine, when user-level agents are missing or duplicated, or before choosing new agent names."
---

# Open Sesame

Ensure this machine has the three roles you always work with — checked from
agent files, never from names alone.

## The trio

- **Builder** — writes code, runs tests and verifications. Medium tier.
- **Planner** — debugging, plan/doc sketching, thought exchange. Top tier.
- **Butler** — repeatable jobs, command runs, search, routine writing. Low tier.

Tiers and model names rot as providers evolve. Match tier from the file body's
described difficulty and responsibility, never from model aliases such as
`9router/*` and never from tool lists. When the body's tier evidence is
unclear, ask the user which models they deem high, medium, and low before
deciding a match or a gap.

## Check, then stop

1. Inventory user-level agents only: the portable `~/.agents/agents/*.md`
   first, then harness-specific overrides (`~/.claude/agents`,
   `~/.omp/agent/agents`, `~/.codex/agents`). Project-level agents are out of
   scope.
2. Read each file's frontmatter **and** body. Match roles by evidence in the
   prose — described responsibilities, difficulty, and granted authority — not
   by filename, model alias, or tool list. A listed tool never proves a
   capability; the body's described work does.
3. For each trio role, record the best existing match, its source file, and why
   it fits. A Marvel/DC name or any other label covering the role counts.
4. Parity: when an existing agent covers a role with equivalent capability —
   including write access where the role requires acting, not just reading —
   prefer it as ours. A read-only agent does not cover a role that needs writes.
   When body evidence cannot settle a tier, ask the user which models are
   high, medium, and low before ruling a match or a gap.
   Propose creating only the genuinely missing role, with exact target path,
   frontmatter, and rationale. Suggested naming reference: **Forge** / **Stark**
   (builder, Marvel inventor), **Reed Richards** / **Professor X** (planner,
   Marvel scholar), **Alfred** / **Jarvis** (butler reference) — confirm or
   rename.

## Consent gate

Show the role table (role → existing match → gap) before touching anything.
Creation requires explicit user confirmation per file. No symlinks, no writes,
no replacements until confirmed — for missing roles and parity mismatches
alike.
