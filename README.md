# agent-stack

Unified plugin stack of shared **skills**, **hooks**, **agent roles**, and **tooling** packaged cleanly for **Antigravity (`agy`)**, **Claude Code (`claude`)**, and **Codex CLI (`codex`)**.

## Repository layout

```text
.
├── skills/                   # Shared skills packaged into every harness
├── hooks/                    # Shared hook engines
│   ├── adjudicator/          # SLM decision engine & profile store (--claude | --agy | --codex)
│   ├── agent-launch-guard.py # PreToolUse guard blocking isolation/effort overrides
│   └── agent-stack-wiring-hook.py # Harness-agnostic phase reminders
├── agents/                   # Shared subagent role definitions
├── harnesses/                # Harness-specific manifests, adapters, and packaging metadata
│   ├── agy/                  # plugin.json + hooks.json
│   ├── claude/               # .claude-plugin/ + hooks/{hooks.json,register.ts}
│   └── codex/                # manifest.json
├── tools/
│   ├── stack                 # Zero-symlink build/install/status/uninstall CLI
│   └── tests/                # Unified test suite (stack, guard, wiring hook, adjudicator)
├── AGENTS.md                 # Shared orchestrator delegation policy & LLM wiki schema
└── README.md
```

## Packaging & installation (zero symlinks)

All skills and hooks are built into self-contained plugin bundles under `dist/{agy,claude,codex}/` and installed without symlinks:

```bash
./tools/stack build                         # Build dist/{agy,claude,codex}
./tools/stack install                       # Build + install all harnesses
./tools/stack install --harness agy         # Install a single harness (agy | claude | codex)
./tools/stack status                        # Check install status
./tools/stack uninstall                     # Remove managed agent-stack artifacts
```

### Per-harness install targets

| Harness | Plugin / Skills | Agents | Master instructions (preserved if existing) |
|---|---|---|---|
| **Antigravity (`agy`)** | `~/.gemini/config/plugins/agent-stack/` | `~/.gemini/config/agents/` | `~/.gemini/GEMINI.md` |
| **Claude Code (`claude`)** | Registered via `claude plugin` from `dist/claude/` | `~/.claude/agents/` | `~/.claude/CLAUDE.md` |
| **Codex CLI (`codex`)** | Copied per-skill into `~/.codex/skills/` (preserves `.system/`) | `~/.codex/agents/` | `~/.codex/AGENTS.md` |

Existing user-owned `GEMINI.md`, `CLAUDE.md`, and `AGENTS.md` files are never overwritten.

## Strict per-harness config isolation

When the adjudicator hook runs, it reads configuration and evaluation profiles **only** from the invoking harness's own directory and never falls back to another harness's config even if present on disk:

| Harness | Mode flag | Config & profile directory |
|---|---|---|
| Claude Code | `--claude` | `~/.claude/agent-stack/{config.json,profiles.json}` |
| Antigravity | `--agy` | `~/.gemini/agent-stack/{config.json,profiles.json}` |
| Codex CLI | `--codex` | `~/.codex/agent-stack/{config.json,profiles.json}` |

### Environment variables

All adjudicator environment variables use the `AGENT_STACK_*` prefix:

- `AGENT_STACK_PROVIDER` (`hosted` | `cloudflare`)
- `AGENT_STACK_CONFIG` (explicit config file override for the current invocation)
- `AGENT_STACK_ENDPOINT` / `AGENT_STACK_API_URL` / `AGENT_STACK_JEV_URL`
- `AGENT_STACK_API_KEY`
- `AGENT_STACK_MODEL`, `AGENT_STACK_TIMEOUT`, `AGENT_STACK_MIN_CONFIDENCE`
- `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` (when `AGENT_STACK_PROVIDER=cloudflare`)

## Verification

```bash
./tools/stack build
agy plugin validate dist/agy
claude plugin validate dist/claude
python3 -m unittest discover -s tools/tests -p 'test_*.py' -v
python3 -I tools/tests/test_agent_guard.py
```
