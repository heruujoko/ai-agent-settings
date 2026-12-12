---
name: delegate
description: Route and execute cross-harness delegation across agy, claude, omp, and codex using the compiled agent-stack-delegate binary, per-orchestrator delegation.json config, circuit breaker, and jev target selection.
---

# Cross-Harness Delegation (`agent-stack-delegate`)

Use this skill whenever an orchestrator harness (`agy`, `claude`, `omp`, or `codex`) delegates a role (`planner`, `implementer`, `reviewer`, `ops`, or `researcher`) across any installed harnesses or models—each orchestrator only depends on its own binary/config and whatever targets the user configured in `delegation.json` (never assuming `agy`, `claude`, `codex`, or `omp` is installed unless configured).

## Compiled Binary Path (Zero Runtime Toolchain Dependency)

Always invoke the compiled binary installed for the **current orchestrator harness** (never `go run`):

| Orchestrator (`--orchestrator`) | Binary Path | Isolated Config & Circuit-Breaker Dir |
|---|---|---|
| `agy` | `~/.gemini/agent-stack/bin/agent-stack-delegate` | `~/.gemini/agent-stack/` |
| `claude` | `~/.claude/agent-stack/bin/agent-stack-delegate` | `~/.claude/agent-stack/` |
| `codex` | `~/.codex/agent-stack/bin/agent-stack-delegate` | `~/.codex/agent-stack/` |
| `omp` | `~/.omp/agent-stack/bin/agent-stack-delegate` | `~/.omp/agent-stack/` |

Strict per-orchestrator isolation applies: each orchestrator reads **only** its own `~/.<harness-dir>/agent-stack/{delegation.json,circuit-breaker.json}` and never obeys another harness's config even if present on disk.

Codex candidates may set `"reasoning_effort": "medium"` (or `low`, `high`,
`xhigh`, `max`, `ultra`); the runner forwards it as `model_reasoning_effort`.
Choose an effort supported by the actual model. Other harnesses reject this field;
for AGY, use the provider's supported model identifier, such as its medium/high variant.

## Standard Role Conventions

| Role | Default Access | Typical Use |
|---|---|---|
| `planner` | Read-only intent (`plan` for `agy`/`claude`) | Architecture, design, and step-by-step planning |
| `implementer` | Write intent (`accept-edits` for `agy`, `acceptEdits` for `claude`) | Feature implementation, bug fixes, tests, review fixes |
| `reviewer` | Read-only intent (`plan` for `agy`/`claude`) | Diff review against scope, conventions, and security |
| `ops` | Write intent (`accept-edits` for `agy`, `acceptEdits` for `claude`) | Lightweight tasks: curl, data fetch, git queries/housekeeping |
| `researcher` | Read-only intent (`plan` for `agy`/`claude`) | Codebase exploration and context gathering |

**Never sandbox a delegated child.** Codex candidates are always spawned with
`--dangerously-bypass-approvals-and-sandbox`; never pass `--sandbox`, and never add a `sandbox`
field to a candidate (it is not part of the schema). Read-only roles are enforced by the
handoff instructions, not by a sandbox.

## Step 1: Check Routing (`route`)

**Single-harness machine fast-path:** If only the current orchestrator harness is installed on the machine (no other harness CLIs in `PATH` and no explicit multi-model `delegation.json` configured), skip cross-harness delegation and always fall back directly to the current harness's native subagent. Re-check `status` / `route` once the user installs or informs you of another harness.

Before dispatching, query the router for the desired role. Give `--task` a sharp complexity/scope hint (e.g., `"multi-file Go refactor with unit tests"` vs `"single-file boilerplate edit"`) so `jev` can match it against candidate descriptions with high confidence:

For bounded, repeatable operations or verification skills with explicit steps and expected
results, prefer a capable lightweight target configured and available for the role (for
example Luna or Hydrogen, when actually configured and supported). Describe the task as
scripted instruction-following in the routing hint. Selection is advisory: configured
candidates and router decisions determine the result; do not claim a particular model was
selected without checking the route/run output. Pin only a configured target when appropriate;
`--target` bypasses routing and disables failover. Use a stronger target or main-thread
judgment when the work requires interpreting ambiguous evidence, diagnosis, planning, or
adapting the procedure.

Complexity and operational risk are separate: a simple procedure can touch privileged
credentials or shared staging data. Before dispatch, specify the authorized environment,
exact allowed actions, fixture ownership, cleanup and evidence expected; never target
production unless explicitly authorized. Do not expand permissions to make a cheaper target
work or expose secrets in prompts, output, or logs. Stop the bounded procedure on unexpected
results, perform any explicitly authorized safe cleanup, and return evidence to main for
assessment and a safe next step. Main assesses the
evidence against acceptance criteria; avoid repeating state-changing verification merely
to confirm the delegate's summary.

```bash
~/.<harness-dir>/agent-stack/bin/agent-stack-delegate route \
  --orchestrator <agy|claude|codex|omp> \
  --role implementer \
  --task "Multi-file Go implementation with unit tests: add feature X" \
  --cwd "$(pwd)"
```

Interpret the JSON response and exit code:

| Exit code | `status` | Meaning & Next Action |
|---|---|---|
| `0` | `"ok"` | Selected `{harness, model}` via `jev` (when ≥2 healthy candidates), `single` (fast path), or `fallback` (first healthy candidate when `jev` is unavailable or low-confidence). Proceed to Step 2. |
| `0` | `"unconfigured"` | No `delegation.json` or no candidates configured for `--role`. Fall back cleanly to the **current harness's** native subagent mechanism (`invoke_subagent` in `agy`, `Agent` in `claude`, native subagent in `codex`/`omp`, or main-thread execution when no native subagent exists). |
| `2` | `"unavailable"` | Role IS configured, but all candidates are unavailable (missing CLI binary or open circuit breaker). Report the `excluded` reasons; fall back to the **current harness's** native subagent if the workspace is clean, or alert the user if a specific external target was required. |

## Step 2: Prepare Lean Portable Handoff & Run (`run`)

Save the complete successful `route` JSON to a local selection file. `delegation.json`
and that selection remain authoritative; do not choose a new model or reroute silently.
If the chosen harness equals the orchestrator, prefer the host's native subagent only if
the **active tool schema and host policy** demonstrably support the exact selected model and
configured `reasoning_effort` (when set),
shared checkout, permissions and required role. Inherited model is sufficient only when
it is known to equal the selection. Never claim model equivalence from a prompt. If any
capability is unknown or unavailable, run the selection through the binary instead.

In Codex, check the session's direct tools for `spawn_agent` or the native
subagent equivalent. The shell and connector tool inventory alone cannot establish
whether native dispatch is available. Check the dispatch arguments and inherited
settings against the selected candidate, including its reasoning effort and
permissions. Follow the repository's launch rules and omit forbidden arguments.

For an eligible native call, prepare the same checkout-verified handoff, then invoke
`native-begin --orchestrator <harness> --role <role> --handoff <path> --selection
<route-json> --cwd <checkout>` before dispatch. Only dispatch after it succeeds. Pass
the exact model through the actual host tool schema, preserve its permissions and shared
checkout, and follow the native pre-dispatch gate in `codework`. After the host returns,
invoke `native-finish --handoff <path> --outcome <success|failed|blocked>` and inspect
`<handoff>.native.json`. For a failed attempt, invoke `run --resume-native --handoff
<path> --orchestrator <harness> --role <role> --cwd <checkout>` to continue once with
an untried healthy configured candidate. The runner verifies a full checkout-content and
index digest both at finish and before continuation; changed or unreadable state refuses
continuation. `BLOCKED`, interrupted and unfinished attempts never fail over. A durable
reservation prevents replay; investigate interrupted or ineligible attempts yourself.
For a failure, pass `--diagnostic` only when the host's actual result establishes one of
`timeout`, `rate_limit`, `auth`, `permission_denied`, `model_not_found`,
`model_not_supported`, or `cli_flag`. The category updates the circuit without recording
raw output or secrets. An unknown failure records an unsigned failure and cannot continue.

For cross-harness or ineligible native calls, pass `--selection <route-json>` to `run`.
It validates the candidate against current configuration and uses it for the first attempt;
its existing bounded failover remains available after a clean failure. A changed or
unavailable selection stops instead of silently choosing a different first candidate.
Report the selected target, whether dispatch was native or used the runner, and
the specific reason for using the runner (for example, the native tool cannot
honor the selected effort). A successful route alone establishes selection.
See the [Codex native smoke test](references/codex-native-smoke-test.md) for a live check.

Write a lean portable handoff file outside the repository (`${TMPDIR:-/tmp}/delegate-handoff-<role>-<topic>-<timestamp>.md`) containing:
- Goal and observable acceptance criteria.
- Workspace path, exact `git branch --show-current`, and `git rev-parse HEAD` (with mandatory `BLOCKED` mismatch stop).
- Reference to `docs/plans/<plan>.md` by path (do not duplicate large plans into the handoff).
- Constraints, target file paths, and required verification commands.
- Redact all secrets, tokens, cookies, and PII.

Then execute via `agent-stack-delegate run`:

```bash
~/.<harness-dir>/agent-stack/bin/agent-stack-delegate run \
  --orchestrator <agy|claude|codex|omp> \
  --role implementer \
  --handoff /tmp/delegate-handoff-implementer-example.md \
  --selection /tmp/delegate-selection-example.json \
  --task "Multi-file Go implementation with unit tests: add feature X" \
  --cwd "$(pwd)" \
  --timeout 300
```

### Pinning a Specific Target (`--target`)
To stay sticky on the same implementer during a review-fix loop (or test a specific configured candidate), pass `--target <harness>:<model>`:

```bash
~/.<harness-dir>/agent-stack/bin/agent-stack-delegate run \
  --orchestrator <agy|claude|codex|omp> \
  --role implementer \
  --target <harness>:<model> \
  --handoff /tmp/delegate-handoff-fix.md \
  --cwd "$(pwd)" \
  --timeout 180
```
`--target` bypasses `jev`, runs only that configured candidate (`source: "pinned"`), and disables failover to other candidates. If the target is unavailable or its circuit is open, `run` exits `2` (`unavailable`) without executing anything.
`--target` and `--selection` are mutually exclusive; omit `--selection` for a sticky pinned run.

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
  - If all configured targets fail with `dirty_workspace: false` (and not `BLOCKED`), the orchestrator adapts to its current environment and falls back to **its own harness's native subagent** (`invoke_subagent` in `agy`, `Agent` in `claude`, native subagent in `codex`/`omp`), reporting the fallback + failure reasons. Never assume another harness (such as `agy`) is installed.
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
~/.<harness-dir>/agent-stack/bin/agent-stack-delegate status --orchestrator <agy|claude|codex|omp>

# Reset a single target or all targets after fixing an outage or config mistake
~/.<harness-dir>/agent-stack/bin/agent-stack-delegate reset --orchestrator <agy|claude|codex|omp> --target <harness>:<model>
~/.<harness-dir>/agent-stack/bin/agent-stack-delegate reset --orchestrator <agy|claude|codex|omp>
```

See `tools/delegate/delegation.example.json` for a complete 4-role `delegation.json` template.
