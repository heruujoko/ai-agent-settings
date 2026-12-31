# agent-stack

Unified plugin stack of shared **skills**, **hooks**, **agent roles**, **cross-harness delegation routing**, and **tooling** packaged cleanly for **Antigravity (`agy`)**, **Claude Code (`claude`)**, **Codex CLI (`codex`)**, and **Oh My Pi (`omp`)**.

## Quick Start (One-Line Installer)

```bash
# Interactive installer (auto-detects installed harnesses, guides setup)
curl -fsSL https://raw.githubusercontent.com/heruujoko/ai-agent-settings/main/install.sh | bash

# Non-interactive examples
curl -fsSL https://raw.githubusercontent.com/heruujoko/ai-agent-settings/main/install.sh | bash -s -- --harness omp --yes --with-config
curl -fsSL https://raw.githubusercontent.com/heruujoko/ai-agent-settings/main/install.sh | bash -s -- --harness agy,codex --yes
```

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
| **Codex CLI (`codex`)** | Registered as `agent-stack@agent-stack-local` via `codex plugin` | `~/.codex/agents/` | `~/.codex/agent-stack/bin/agent-stack-delegate` | `~/.codex/AGENTS.md` |
| **Oh My Pi (`omp`)** | Copied per-skill into `~/.omp/agent/skills/` | `~/.omp/agent/agents/` | `~/.omp/agent-stack/bin/agent-stack-delegate` | `~/.omp/agent/AGENTS.md` |

Existing user-owned `GEMINI.md`, `CLAUDE.md`, and `AGENTS.md` files are never overwritten.

Codex installation requires a `codex` CLI with `plugin marketplace` support. Start a new
Codex session after installation and use `/skills` to find the plugin's skills. The local
marketplace lives under `~/.codex/agent-stack/marketplace`. On migration, legacy managed
skills identical to the new bundle are removed; changed or unrecognized copies are preserved
and may appear alongside plugin skills. Review those copies before removing them. Agent
definitions and the delegate binary remain separately managed; plugin registration alone
does not install them. `--skip-plugin-cli` retains the legacy direct-skill installation.

## Prerequisites

- **Python 3** (for `./tools/stack` and shared hooks)
- **Go 1.23+** (only needed at build time by `./tools/stack build` to compile `agent-stack-delegate`; runtime never invokes `go`)
- **Target harness CLIs on `PATH`** for the harnesses you install/delegate to (`agy`, `claude`, `codex`, `omp`)

## Migrating from legacy `./sync` or standalone `tribunal`

`./tools/stack install` uses **zero symlinks** and warns (without deleting) if it detects legacy artifacts. Before your first install on a machine that previously ran `./sync` or `claude-tribunal`:

1. Remove old standalone `tribunal` plugins so hooks don't double-fire:
   ```bash
   rm -rf ~/.gemini/config/plugins/tribunal
   claude plugin uninstall tribunal@claude-tribunal  # if previously installed
   ```
2. Remove legacy repo symlinks (for example, if `~/.codex/skills`, `~/.claude/skills`, or `~/.gemini/skills` are symlinks pointing to this repo):
   ```bash
   # Check which paths are symlinks first
   ls -la ~/.codex ~/.claude ~/.gemini ~/.omp/agent
   ```
3. Remove old `agent-launch-guard.py` / `mindset-wiring-hook.py` entries from `~/.claude/settings.json` if you previously installed them via `./sync` (both hooks now ship inside the Claude `agent-stack` plugin).

## Per-harness installation & setup

### Antigravity (`agy`)

```bash
./tools/stack install --harness agy
```

- Installs the plugin bundle to `~/.gemini/config/plugins/agent-stack/`, roles to `~/.gemini/config/agents/`, and the compiled binary to `~/.gemini/agent-stack/bin/agent-stack-delegate`.
- Copies `AGENTS.md` to `~/.gemini/GEMINI.md` only if missing.
- Optional routing & adjudicator config (isolated to `~/.gemini/agent-stack/`):
  ```bash
  mkdir -p ~/.gemini/agent-stack
  cp tools/delegate/delegation.example.json ~/.gemini/agent-stack/delegation.json
  cp hooks/adjudicator/config.example.json ~/.gemini/agent-stack/config.json
  ```
- Verify:
  ```bash
  ./tools/stack status --harness agy
  agy plugin validate dist/agy
  ~/.gemini/agent-stack/bin/agent-stack-delegate status --orchestrator agy
  ```

### Claude Code (`claude`)

```bash
./tools/stack install --harness claude
```

- Builds `dist/claude/` and registers the `agent-stack` plugin via `claude plugin marketplace add` + `claude plugin install agent-stack@agent-stack`.
- Installs roles to `~/.claude/agents/` and the compiled binary to `~/.claude/agent-stack/bin/agent-stack-delegate`.
- Copies `AGENTS.md` to `~/.claude/CLAUDE.md` only if missing.
- Optional routing & adjudicator config (isolated to `~/.claude/agent-stack/`):
  ```bash
  mkdir -p ~/.claude/agent-stack
  cp tools/delegate/delegation.example.json ~/.claude/agent-stack/delegation.json
  cp hooks/adjudicator/config.example.json ~/.claude/agent-stack/config.json
  ```
- Verify:
  ```bash
  ./tools/stack status --harness claude
  claude plugin validate dist/claude
  ~/.claude/agent-stack/bin/agent-stack-delegate status --orchestrator claude
  ```

### Codex CLI (`codex`)

```bash
./tools/stack install --harness codex
```

- Copies each skill into `~/.codex/skills/<name>/` (preserving `~/.codex/skills/.system/`), roles to `~/.codex/agents/`, and the compiled binary to `~/.codex/agent-stack/bin/agent-stack-delegate`.
- Copies `AGENTS.md` to `~/.codex/AGENTS.md` only if missing.
- Codex installs no jev hooks: its hook interface cannot surface human approval,
  so a blocked ask would dead-end. Install removes previously registered
  agent-stack hooks from `~/.codex/hooks.json` and reports any remaining inline
  hooks in `~/.codex/config.toml` with instructions to remove them using `/hooks`.
- When `~/.codex/config.toml` exists, detecting inline hooks requires Python
  3.11 or newer, or the `tomli` package on older Python versions.
- Optional routing & adjudicator config (isolated to `~/.codex/agent-stack/`):
  ```bash
  mkdir -p ~/.codex/agent-stack
  cp tools/delegate/delegation.example.json ~/.codex/agent-stack/delegation.json
  cp hooks/adjudicator/config.example.json ~/.codex/agent-stack/config.json
  ```
- Verify:
  ```bash
  ./tools/stack status --harness codex
  ~/.codex/agent-stack/bin/agent-stack-delegate status --orchestrator codex
  ```

### Oh My Pi (`omp`)

```bash
./tools/stack install --harness omp
```

- Copies each skill into `~/.omp/agent/skills/<name>/`, roles to `~/.omp/agent/agents/`, and the compiled binary to `~/.omp/agent-stack/bin/agent-stack-delegate`.
- Copies `AGENTS.md` to `~/.omp/agent/AGENTS.md` only if missing.
- Optional routing & adjudicator config (isolated to `~/.omp/agent-stack/`):
  ```bash
  mkdir -p ~/.omp/agent-stack
  cp tools/delegate/delegation.example.json ~/.omp/agent-stack/delegation.json
  cp hooks/adjudicator/config.example.json ~/.omp/agent-stack/config.json
  ```
- Verify:
  ```bash
  ./tools/stack status --harness omp
  ~/.omp/agent-stack/bin/agent-stack-delegate status --orchestrator omp
  ```

## Strict per-harness config isolation

Both the adjudicator hook and `agent-stack-delegate` read configuration and state **only** from the invoking harness's own directory and never fall back to another harness's config even if present on disk:

| Harness | Adjudicator flag | Isolated directory (`config.json`, `profiles.json`, `delegation.json`, `circuit-breaker.json`) |
|---|---|---|
| Claude Code | `--claude` | `~/.claude/agent-stack/` |
| Antigravity | `--agy` | `~/.gemini/agent-stack/` |
| Codex CLI | `--codex` | `~/.codex/agent-stack/` |
| Oh My Pi | `--omp` | `~/.omp/agent-stack/` |

The developer profile treats scoped local agent delegation, the agent's own temporary files, local emulator work, and dedicated staging or test fixtures as routine, subject to the security rules. Production systems or data, real user data, credential exposure, and destructive effects still require asking or rejection.

On Claude Code, typing `/l3` adds `--autonomous` to `--claude` for that session: additional recoverable local work prompts less, while critical actions still go to you. `/l3 off`, `/clear`, or ending the session restores normal profile checks. Other harnesses and separate delegate processes do not inherit autonomous mode.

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

Cloudflare adjudicator requests go through the default AI Gateway and may be logged there, including commands and tool input. When a Clef request receives HTTP 429, the hook tries `typesafe/jev` through the same Cloudflare account and gateway. A local per-harness cooldown skips Clef temporarily; an expired cooldown permits one recovery probe. If the fallback fails or its verdict is unusable, normal manual approval applies. Two sequential requests can approach or exceed an outer hook deadline; the configured request timeout is unchanged.

Use `./tools/stack doctor` to verify the provider contract and harness setup.

## Verification

```bash
(cd tools/delegate && go test -v ./... && go vet ./...)
./tools/stack build
agy plugin validate dist/agy
python3 -m unittest discover -s tools/tests -p 'test_*.py' -v
./tools/stack doctor
python3 -I tools/tests/test_agent_guard.py
```
