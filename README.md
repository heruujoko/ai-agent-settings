# AI Agent Settings

Single source of truth for AI agent configurations across **Claude**, **Pi**, **Oh My Pi (OMP)**, **Codex CLI**, **DeepSeek Harness (DSH)**, and **Antigravity (`agy`)**.

## What's here

| Path | Purpose |
|------|---------|
| `AGENTS.md` | Orchestrator delegation model + LLM wiki (Karpathy pattern) — shared policy for Universal, DSH, Pi, and Codex |
| `CLAUDE.md` | Symlink to `AGENTS.md` — used by Claude |
| `agents/` | Portable agent role definitions shared by supported tools |
| `skills/` | Skill definitions shared by supported tools and natively discovered by DSH — includes the vendored Cloudflare `security-audit` skill (MIT, commit `c1c8a8c`), triggered by the `code-reviewer` skill's security pass |
| `commands/` | Command definitions shared by Claude, Pi, and Codex |
| `hooks/` | Global `PreToolUse` Agent launch guard (strict-deny `isolation`/`effort`) |
| `sync` | Symlink management script — also installs the guard into `~/.claude/settings.json` |

## Universal layout

The sync script additively installs this harness-neutral layout:

```text
~/.agents/
├── AGENTS.md -> <repo>/AGENTS.md
├── agents -> <repo>/agents
└── skills -> <repo>/skills
```

DSH natively discovers skills under `~/.agents/skills`. Its global instruction loader expects `~/.dsh/AGENTS.md`, so the script also links that path directly to this repository's `AGENTS.md`.

`~/.agents/agents` is the portable home for role definitions. Claude and other compatible harnesses can discover those definitions through their existing links. DSH does not currently discover these Markdown files as named subagent types; DSH orchestration skills must explicitly read a role and include it in a `subagent` or `subagent_fork` prompt.

## Setup

Run the sync script to create or update all symlinks:

```bash
./sync          # Create/update symlinks (backs up existing files)
./sync --status # Check current state
./sync --unlink # Remove symlinks, restore latest backups
```

The universal and DSH mappings are additive. Existing Claude, Pi, and Codex mappings remain unchanged and continue pointing directly to this repository.

`./sync` also installs the global **Agent launch guard** (`hooks/agent-launch-guard.py`) into `~/.claude/settings.json` — a `PreToolUse` hook that strictly denies `Agent`/`Task` calls carrying `isolation` or `effort`. It merges non-destructively (preserves existing settings, is idempotent, and refuses to clobber malformed JSON) and is removed by `./sync --unlink`. Run `./sync --status` to confirm it is installed. This is what keeps subagents on the shared checkout across every machine that installs this repo.

| Repo source | Target | Consumer |
|---|---|---|
| `./AGENTS.md` | `~/.agents/AGENTS.md` | Universal |
| `./agents/` | `~/.agents/agents` | Universal agent roles |
| `./skills/` | `~/.agents/skills` | Universal skills / DSH native discovery |
| `./AGENTS.md` | `~/.dsh/AGENTS.md` | DSH global instructions |
| `./CLAUDE.md` | `~/.claude/CLAUDE.md` | Claude |
| `./agents/` | `~/.claude/agents` | Claude |
| `./skills/` | `~/.claude/skills` | Claude |
| `./commands/` | `~/.claude/commands` | Claude |
| `./hooks/agent-launch-guard.py` | `~/.claude/hooks/agent-launch-guard.py` | Claude Agent launch guard (hook registered in `~/.claude/settings.json`) |
| `./AGENTS.md` | `~/.pi/agent/AGENTS.md` | Legacy Pi |
| `./agents/` | `~/.pi/agent/agents` | Legacy Pi |
| `./skills/` | `~/.pi/agent/skills` | Legacy Pi |
| `./commands/` | `~/.pi/agent/commands` | Legacy Pi |
| `./agents/` | `~/.omp/agent/agents` | OMP native agent discovery |
| `./AGENTS.md` | `~/.codex/AGENTS.md` | Codex |
| `./agents/` | `~/.codex/agents` | Codex |
| `./skills/` | `~/.codex/skills` | Codex |
| `./commands/` | `~/.codex/commands` | Codex |
| `./AGENTS.md` | `~/.gemini/GEMINI.md` | Antigravity |
| `./skills/` | `~/.gemini/skills` | Antigravity |
| `./agents/` | `~/.gemini/config/agents` | Antigravity |
| `./skills/` | `~/.gemini/config/skills` | Antigravity |
| `./commands/` | `~/.gemini/antigravity/global_workflows` | Antigravity |

OMP agent definitions require `name` and `description` frontmatter plus a prompt body; syncing does not repair invalid definitions. After syncing, start a fresh OMP session and check `/agents` for the discovered roster.
