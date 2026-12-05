---
name: delegate
description: Route and execute cross-harness delegation across agy, claude, omp, and codex using the compiled agent-stack-delegate binary, per-orchestrator delegation.json config, circuit breaker, and jev target selection.
---

# Cross-Harness Delegation (`agent-stack-delegate`)

Use this skill whenever an orchestrator harness (`agy`, `claude`, `omp`, or `codex`) delegates a role (`planner`, `implementer`, `reviewer`, `ops`, or `researcher`) across harnesses or models—for example, `agy` (Neon) delegating implementation to `agy:gemini-4-hydrogen-high` or `omp:commandcode/z-ai/glm-5.3-flash`, code review to `agy:gemini-pro-orchestrator-argon` / `agy:gemini-4-carbon-high`, or lightweight ops to `codex:gpt-6-luna`.

## Compiled Binary Path (Zero Runtime Toolchain Dependency)

Always invoke the compiled binary installed for the **current orchestrator harness** (never `go run`):

| Orchestrator (`--orchestrator`) | Binary Path | Isolated Config & Circuit-Breaker Dir |
|---|---|---|
| `agy` | `~/.gemini/agent-stack/bin/agent-stack-delegate` | `~/.gemini/agent-stack/` |
| `claude` | `~/.claude/agent-stack/bin/agent-stack-delegate` | `~/.claude/agent-stack/` |
| `codex` | `~/.codex/agent-stack/bin/agent-stack-delegate` | `~/.codex/agent-stack/` |
| `omp` | `~/.omp/agent-stack/bin/agent-stack-delegate` | `~/.omp/agent-stack/` |

Strict per-orchestrator isolation applies: each orchestrator reads **only** its own `~/.<harness-dir>/agent-stack/{delegation.json,circuit-breaker.json}` and never obeys another harness's config even if present on disk.

## Standard Role Conventions

| Role | Default Access | Typical Use |
|---|---|---|
| `planner` | Read-only (`plan` / `read-only`) | Architecture, design, and step-by-step planning |
| `implementer` | Workspace write (`accept-edits` / `workspace-write`) | Feature implementation, bug fixes, tests, review fixes |
| `reviewer` | Read-only (`plan` / `read-only`) | Diff review against scope, conventions, and security |
| `ops` | Workspace write (`accept-edits` / `workspace-write`) | Lightweight tasks: curl, data fetch, git queries/housekeeping |
| `researcher` | Read-only (`plan` / `read-only`) | Codebase exploration and context gathering |

## Step 1: Check Routing (`route`)

Before dispatching, query the router for the desired role. Give `--task` a sharp complexity/scope hint (e.g., `"multi-file Go refactor with unit tests"` vs `"single-file boilerplate edit"`) so `jev` can match it against candidate descriptions with high confidence:

```bash
~/.gemini/agent-stack/bin/agent-stack-delegate route \
  --orchestrator agy \
  --role implementer \
  --task "Multi-file Go implementation with unit tests: add feature X" \
  --cwd "$(pwd)"
```

Interpret the JSON response and exit code:

| Exit code | `status` | Meaning & Next Action |
|---|---|---|
| `0` | `"ok"` | Selected `{harness, model}` via `jev` (when ≥2 healthy candidates), `single` (fast path), or `fallback` (first healthy candidate when `jev` is unavailable or low-confidence). Proceed to Step 2. |
| `0` | `"unconfigured"` | No `delegation.json` or no candidates configured for `--role`. Fall back cleanly to the current harness's native subagent (`invoke_subagent` in `agy`, `Agent` in `claude`) or main-thread execution. |
| `2` | `"unavailable"` | Role IS configured, but all candidates are unavailable (missing CLI binary or open circuit breaker). Report the `excluded` reasons; fall back to the current harness's native subagent if the workspace is clean, or alert the user if a specific external target was required. |

## Step 2: Prepare Lean Portable Handoff & Run (`run`)

Write a lean portable handoff file outside the repository (`${TMPDIR:-/tmp}/delegate-handoff-<role>-<topic>-<timestamp>.md`) containing:
- Goal and observable acceptance criteria.
- Workspace path, exact `git branch --show-current`, and `git rev-parse HEAD` (with mandatory `BLOCKED` mismatch stop).
- Reference to `docs/plans/<plan>.md` by path (do not duplicate large plans into the handoff).
- Constraints, target file paths, and required verification commands.
- Redact all secrets, tokens, cookies, and PII.

Then execute via `agent-stack-delegate run`:

```bash
~/.gemini/agent-stack/bin/agent-stack-delegate run \
  --orchestrator agy \
  --role implementer \
  --handoff /tmp/delegate-handoff-implementer-example.md \
  --task "Multi-file Go implementation with unit tests: add feature X" \
  --cwd "$(pwd)" \
  --timeout 300
```

### Pinning a Specific Target (`--target`)
To stay sticky on the same implementer during a review-fix loop (or test a specific configured candidate), pass `--target <harness:model>`:

```bash
~/.gemini/agent-stack/bin/agent-stack-delegate run \
  --orchestrator agy \
  --role implementer \
  --target omp:commandcode/z-ai/glm-5.3-flash \
  --handoff /tmp/delegate-handoff-fix.md \
  --cwd "$(pwd)" \
  --timeout 180
```
`--target` bypasses `jev`, runs only that configured candidate (`source: "pinned"`), and disables failover to other candidates. If the target is unavailable or its circuit is open, `run` exits `2` (`unavailable`) without executing anything.

## Failure Check, Loop Guard & Mistake-Proof Circuit Breaker

What `run` handles automatically:
- Writes and atomically updates `<handoff>.status.json` across attempts (`running` → `success` | `blocked` | `failed`).
- Captures stdout/stderr to `<handoff>.<harness>-<model>.out`.
- **Loop guard:** Tracks tried `target_id`s per run so the failover loop never executes the same target twice.
- **Headless denial detection:** Detects `agy -p` exit-0 false successes where `"response":""` and `"denied_actions"` is non-empty, converting them into deterministic failures so failover works cleanly.
- **Failure classification (`error_kind` + `error_signature`):**
  - `deterministic` mistakes (model not found/unsupported, headless `denied_actions` permission error, CLI flag error, auth/401/403) trip the target's circuit to `open` **immediately on the first failure** so the same mistake is never retried.
  - Repeated identical `error_signature` across runs also trips the circuit **immediately**.
  - `transient` failures (timeout, rate limit, crash) follow `failure_threshold` before tripping and cool down to `half_open` after `cooldown_seconds`.
- **Failover & fallback safety:**
  - On failure with an **unchanged** workspace (`dirty_workspace: false`), `run` automatically fails over to the next distinct healthy candidate.
  - If all configured targets fail with `dirty_workspace: false` (and not `BLOCKED`), the orchestrator may fall back to its **native harness subagent** (`invoke_subagent` in `agy`, `Agent` in `claude`) and report the fallback + failure reasons.
  - If a write-enabled attempt fails *after* modifying files or moving `HEAD`, `run` refuses automatic failover (`dirty_workspace: true`). Inspect `git diff` in main before retrying or rolling back.
  - **`BLOCKED` safety (exit code `3`):** Checkout/branch mismatch does **not** trip the circuit breaker, does **not** fail over, and must **not** fall back to a native subagent—stop and escalate to the user.

## Step 3: Verify in Orchestrator

Never trust a delegate's summary or exit code blindly:
1. Inspect `git status`, `git diff`, and `<handoff>.status.json` (`attempts`, `error_kind`, `dirty_workspace`).
2. Run the relevant tests/linters yourself in the orchestrator.
3. For `reviewer` runs, evaluate the returned findings in the orchestrator—the orchestrator owns the final review decision, commits, and PR actions.

## Managing Circuit Breaker State

```bash
# Inspect configured roles, CLI availability, and circuit states
~/.gemini/agent-stack/bin/agent-stack-delegate status --orchestrator agy

# Reset a single target or all targets after fixing an outage or config mistake
~/.gemini/agent-stack/bin/agent-stack-delegate reset --orchestrator agy --target agy:gemini-4-hydrogen-high
~/.gemini/agent-stack/bin/agent-stack-delegate reset --orchestrator agy
```

See `tools/delegate/delegation.example.json` for a complete 4-role `delegation.json` template.
