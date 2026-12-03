# agent-stack

Unified plugin stack of shared **skills**, **hooks**, **agent roles**, **cross-harness delegation routing**, and **tooling** packaged cleanly for **Antigravity (`agy`)**, **Claude Code (`claude`)**, **Codex CLI (`codex`)**, and **Oh My Pi (`omp`)**.

## Repository layout

```text
.
├── skills/                        # Shared skills packaged into every harness (incl. delegate, delegate-to-*)
├── hooks/                         # Shared hook engines
│   ├── adjudicator/               # SLM decision engine & profile store (--claude | --agy | --codex | --omp)
│   ├── agent-launch-guard.py      # PreToolUse guard blocking isolation/effort overrides
│   └── agent-stack-wiring-hook.py # Harness-agnostic phase reminders
├── agents/                        # Shared subagent role definitions
├── harnesses/                     # Harness-specific manifests, adapters, and packaging metadata
│   ├── agy/                       # plugin.json + hooks.json
│   ├── claude/                    # .claude-plugin/ + hooks/{hooks.json,register.ts}
│   ├── codex/                     # manifest.json
│   └── omp/                       # manifest.json
├── tools/
│   ├── stack                      # Zero-symlink build/install/status/uninstall CLI
│   ├── delegate/                  # Zero-dependency Go CLI source (compiled to agent-stack-delegate)
│   └── tests/                     # Unified Python test suite (stack, guard, wiring hook, adjudicator)
├── AGENTS.md                      # Shared orchestrator delegation policy & LLM wiki schema
└── README.md
```

## Packaging & installation (zero symlinks)

All skills, hooks, and the compiled `agent-stack-delegate` Go binary are built into self-contained plugin bundles under `dist/{agy,claude,codex,omp}/` and installed without symlinks:

```bash
./tools/stack build                         # Build dist/{agy,claude,codex,omp} + compile agent-stack-delegate
./tools/stack install                       # Build + install all harnesses
./tools/stack install --harness agy         # Install a single harness (agy | claude | codex | omp)
./tools/stack status                        # Check install status & binary presence
./tools/stack uninstall                     # Remove managed agent-stack artifacts (preserves user config/masters)
```

### Per-harness install targets

| Harness | Plugin / Skills | Agents | Delegate Binary | Master instructions (preserved if existing) |
|---|---|---|---|---|
| **Antigravity (`agy`)** | `~/.gemini/config/plugins/agent-stack/` | `~/.gemini/config/agents/` | `~/.gemini/agent-stack/bin/agent-stack-delegate` | `~/.gemini/GEMINI.md` |
| **Claude Code (`claude`)** | Registered via `claude plugin` from `dist/claude/` | `~/.claude/agents/` | `~/.claude/agent-stack/bin/agent-stack-delegate` | `~/.claude/CLAUDE.md` |
| **Codex CLI (`codex`)** | Copied per-skill into `~/.codex/skills/` (preserves `.system/`) | `~/.codex/agents/` | `~/.codex/agent-stack/bin/agent-stack-delegate` | `~/.codex/AGENTS.md` |
| **Oh My Pi (`omp`)** | Copied per-skill into `~/.omp/agent/skills/` | `~/.omp/agent/agents/` | `~/.omp/agent-stack/bin/agent-stack-delegate` | `~/.omp/agent/AGENTS.md` |

Existing user-owned `GEMINI.md`, `CLAUDE.md`, and `AGENTS.md` files are never overwritten.

## Strict per-harness config isolation

Both the adjudicator hook and `agent-stack-delegate` read configuration and state **only** from the invoking harness's own directory and never fall back to another harness's config even if present on disk:

| Harness | Adjudicator flag | Isolated directory (`config.json`, `profiles.json`, `delegation.json`, `circuit-breaker.json`) |
|---|---|---|
| Claude Code | `--claude` | `~/.claude/agent-stack/` |
| Antigravity | `--agy` | `~/.gemini/agent-stack/` |
| Codex CLI | `--codex` | `~/.codex/agent-stack/` |
| Oh My Pi | `--omp` | `~/.omp/agent-stack/` |

## Cross-harness delegation routing (`agent-stack-delegate`)

Each orchestrator harness configures its own role→target routing in `~/.<harness-dir>/agent-stack/delegation.json` (see `tools/delegate/delegation.example.json`):

```bash
# Route a role (circuit breaker filters healthy targets -> jev picks best fit -> deterministic fallback)
~/.gemini/agent-stack/bin/agent-stack-delegate route --orchestrator agy --role implementer --task "Add X"

# Execute a handoff with automatic circuit-breaker tracking and failover on clean-workspace errors
~/.gemini/agent-stack/bin/agent-stack-delegate run --orchestrator agy --role reviewer --handoff /tmp/handoff.md

# Inspect or reset circuit-breaker state
~/.gemini/agent-stack/bin/agent-stack-delegate status --orchestrator agy
~/.gemini/agent-stack/bin/agent-stack-delegate reset --orchestrator agy
```

### Environment variables

All environment variables use the `AGENT_STACK_*` prefix:

- `AGENT_STACK_PROVIDER` (`hosted` | `cloudflare`)
- `AGENT_STACK_CONFIG` (explicit adjudicator config file override)
- `AGENT_STACK_DELEGATION_CONFIG` (explicit delegation config file override)
- `AGENT_STACK_ENDPOINT` / `AGENT_STACK_API_URL` / `AGENT_STACK_JEV_URL`
- `AGENT_STACK_API_KEY`
- `AGENT_STACK_MODEL`, `AGENT_STACK_TIMEOUT`, `AGENT_STACK_MIN_CONFIDENCE`
- `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` (when `AGENT_STACK_PROVIDER=cloudflare`)

## Verification

```bash
(cd tools/delegate && go test -v ./... && go vet ./...)
./tools/stack build
agy plugin validate dist/agy
python3 -m unittest discover -s tools/tests -p 'test_*.py' -v
python3 -I tools/tests/test_agent_guard.py
```
