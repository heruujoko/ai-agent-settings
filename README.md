# AI Agent Settings

Single source of truth for AI agent configurations across **Claude**, **Pi**, and **Codex CLI**.

## What's here

| Path | Purpose |
|------|---------|
| `AGENTS.md` | Orchestrator delegation model + LLM wiki (Karpathy pattern) — used by Pi |
| `CLAUDE.md` | Symlink to `AGENTS.md` — used by Claude |
| `COMBINED_USER_SCOPE.md` | Unified scope merging worktree/RTK + delegation/wiki — used by Codex |
| `agents/` | Agent definitions (shared by all tools) |
| `skills/` | Skill definitions (shared by all tools) |
| `commands/` | Command definitions (shared by all tools) |
| `sync` | Symlink management script |

## Setup

Run the sync script to create/update all symlinks:

```bash
./sync          # Create/update symlinks (backs up existing files)
./sync --status # Check current state
./sync --unlink # Remove symlinks, restore latest backups
```

This ensures all three tools read from this repo as the single source of truth:

| Repo source | Target | Tool |
|---|---|---|
| `./CLAUDE.md` | `~/.claude/CLAUDE.md` | Claude |
| `./agents/` | `~/.claude/agents` | Claude |
| `./skills/` | `~/.claude/skills` | Claude |
| `./commands/` | `~/.claude/commands` | Claude |
| `./AGENTS.md` | `~/.pi/agent/AGENTS.md` | Pi (omp) |
| `./agents/` | `~/.pi/agent/agents` | Pi (omp) |
| `./skills/` | `~/.pi/agent/skills` | Pi (omp) |
| `./commands/` | `~/.pi/agent/commands` | Pi (omp) |
| `./COMBINED_USER_SCOPE.md` | `~/.codex/AGENTS.md` | Codex |
| `./agents/` | `~/.codex/agents` | Codex |
| `./skills/` | `~/.codex/skills` | Codex |
| `./commands/` | `~/.codex/commands` | Codex |
