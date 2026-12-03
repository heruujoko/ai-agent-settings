---
name: delegate
description: Route and execute cross-harness delegation across agy, claude, omp, and codex using the compiled agent-stack-delegate binary, per-orchestrator delegation.json config, circuit breaker, and jev target selection.
---

# Cross-Harness Delegation (`agent-stack-delegate`)

Use this skill whenever an orchestrator harness (`agy`, `claude`, `omp`, or `codex`) delegates a role (`implementer`, `reviewer`, `researcher`, etc.) across harnesses or models—for example, `agy` (Neon) delegating code review to `agy` (Carbon) or implementation to `codex` (Terra) or `omp` (`glm53-flash`), or `codex` orchestrating and delegating to `agy`, `claude`, or `omp`.

## Compiled Binary Path (Zero Runtime Toolchain Dependency)

Always invoke the compiled binary installed for the **current orchestrator harness** (never `go run`):

| Orchestrator (`--orchestrator`) | Binary Path | Isolated Config & Circuit-Breaker Dir |
|---|---|---|
| `agy` | `~/.gemini/agent-stack/bin/agent-stack-delegate` | `~/.gemini/agent-stack/` |
| `claude` | `~/.claude/agent-stack/bin/agent-stack-delegate` | `~/.claude/agent-stack/` |
| `codex` | `~/.codex/agent-stack/bin/agent-stack-delegate` | `~/.codex/agent-stack/` |
| `omp` | `~/.omp/agent-stack/bin/agent-stack-delegate` | `~/.omp/agent-stack/` |

Strict per-orchestrator isolation applies: each orchestrator reads **only** its own `~/.<harness-dir>/agent-stack/{delegation.json,circuit-breaker.json}` and never obeys another harness's config even if present on disk.

## Step 1: Check Routing (`route`)

Before dispatching, query the router for the desired role:

```bash
~/.gemini/agent-stack/bin/agent-stack-delegate route \
  --orchestrator agy \
  --role implementer \
  --task "Implement feature X with unit tests" \
  --cwd "$(pwd)"
```

Interpret the JSON response and exit code:

| Exit code | `status` | Meaning & Next Action |
|---|---|---|
| `0` | `"ok"` | Selected `{harness, model}` via `jev` (when ≥2 healthy candidates), `single` (fast path), or `fallback` (first healthy candidate when `jev` is unavailable). Proceed to Step 2. |
| `0` | `"unconfigured"` | No `delegation.json` or no candidates configured for `--role`. Fall back cleanly to native intra-harness subagents (or main-thread review). |
| `2` | `"unavailable"` | Role IS configured, but all candidates are unavailable (missing CLI binary or open circuit breaker). **Stop and alert the user** with the `excluded` reasons—do not silently bypass a configured route during an outage. |

## Step 2: Prepare Portable Handoff & Run (`run`)

Write a portable handoff file outside the repository (`${TMPDIR:-/tmp}/delegate-handoff-<topic>-<timestamp>.md`) containing:
- Goal and observable acceptance criteria.
- Workspace path, exact `git branch --show-current`, and `git rev-parse HEAD` (with mandatory `BLOCKED` mismatch stop).
- Constraints, file paths/line ranges, and required verification commands.
- Redact all secrets, tokens, cookies, and PII.

Then execute via `agent-stack-delegate run`:

```bash
~/.gemini/agent-stack/bin/agent-stack-delegate run \
  --orchestrator agy \
  --role implementer \
  --handoff /tmp/delegate-handoff-example.md \
  --task "Implement feature X with unit tests" \
  --cwd "$(pwd)" \
  --timeout 300
```

What `run` handles automatically:
- Writes and atomically updates `<handoff>.status.json` across attempts (`running` → `success` | `blocked` | `failed`).
- Captures stdout/stderr to `<handoff>.<harness>-<model>.out`.
- Updates `~/.<orchestrator>/agent-stack/circuit-breaker.json` on every attempt (trips to `open` after `failure_threshold` consecutive availability/transient failures; cools down to `half_open` after `cooldown_seconds`).
- **Failover safety:** On availability/transient failure (rate limit, timeout, crash) with an **unchanged** workspace, automatically fails over to the next healthy candidate. If a write-enabled attempt fails *after* modifying files or moving `HEAD`, `run` refuses automatic failover (`"dirty_workspace": true`) so partial edits are never compounded.
- **`BLOCKED` safety:** If the delegate reports a checkout/branch `BLOCKED` mismatch (exit code `3`), `run` does **not** trip the circuit breaker and does **not** fail over—stop and report to the user.

## Step 3: Verify in Orchestrator

Never trust a delegate's summary blindly:
1. Inspect `git status` and `git diff` in the workspace.
2. Run the relevant tests/linters yourself in the orchestrator.
3. For `reviewer` runs, evaluate the returned findings in the orchestrator—the orchestrator owns the final review decision, commits, and PR actions.

## Managing Circuit Breaker State

```bash
# Inspect configured roles, CLI availability, and circuit states
~/.gemini/agent-stack/bin/agent-stack-delegate status --orchestrator agy

# Reset a single target or all targets after fixing an outage
~/.gemini/agent-stack/bin/agent-stack-delegate reset --orchestrator agy --target codex:terra
~/.gemini/agent-stack/bin/agent-stack-delegate reset --orchestrator agy
```

See `tools/delegate/delegation.example.json` for a complete `delegation.json` template.
