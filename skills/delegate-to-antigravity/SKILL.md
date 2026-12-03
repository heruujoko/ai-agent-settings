---
name: delegate-to-antigravity
description: Use when delegating a task or handing off context from another agent harness to Antigravity (agy) via the CLI safely under Antigravity ToS.
---

# Delegate to Antigravity (`agy`)

Safely delegate a task from another agent harness (Claude Code, Codex, OMP, or scripts) to the official Antigravity CLI (`agy`) using a portable handoff file and headless print mode (`agy -p`).

> **Cross-harness routing:** When routing across multiple harnesses/models with circuit-breaker failover and `jev` target selection, prefer the `delegate` skill (`agent-stack-delegate run`), which invokes `agy -p` automatically from your per-orchestrator `~/.<harness>/agent-stack/delegation.json`.

## ToS Compliance Rules (Mandatory)

Under Section 6 of the Google Antigravity Additional Terms of Service:

- **Allowed:**
  - Running the **unmodified** `agy` CLI in headless mode (`agy -p`) as a subagent or tool from another harness.
  - Integrating via `agy acp` (Agent Client Protocol) or supported extension mechanisms (MCP, skills, rules, hooks, plugins).
- **Strictly Prohibited (Never Do):**
  - Extracting OAuth tokens, cookies, or session credentials from `agy` to call endpoints directly outside the official runtime.
  - Modifying or wrapping `agy` as a raw LLM inference proxy for an external agent's own loop. (If an external agent needs raw Gemini API calls, use a Gemini API key via Google AI Studio, Vertex AI, or Gemini Enterprise.)
  - Sharing or pooling individual subscription entitlements across multiple users.

## Step 1: Write a Portable Handoff File & Status Tracker

Do not stuff large context or diffs into shell arguments. Write both files to `$TMPDIR` (fallback `/tmp`), outside the workspace so `git status` stays clean:

- Handoff file: `"${TMPDIR:-/tmp}/agy-handoff-<topic>-<YYYYMMDD-HHMMSS>.md"`
- Status file: `"${TMPDIR:-/tmp}/agy-handoff-<topic>-<YYYYMMDD-HHMMSS>.status.json"`

### Handoff File Contents

- **Goal & Acceptance Criteria:** Observable definition of done.
- **Workspace Context:** Repo path, current branch, and `HEAD` commit (`git rev-parse HEAD`).
- **Constraints & Decisions:** Relevant rules, patterns, or boundaries.
- **References:** File paths, line ranges, specs, and URLs (reference by path, do not duplicate contents).
- **Task / Next Steps:** Clear instructions for `agy`.
- **Redaction:** Strip all API keys, tokens, passwords, cookies, and PII before writing.

### Initial Status File (`pending` → `running`)

Create the sibling `.status.json` before launching `agy`:

```json
{
  "id": "agy-handoff-<topic>-<YYYYMMDD-HHMMSS>",
  "handoff_file": "/tmp/agy-handoff-<topic>-<YYYYMMDD-HHMMSS>.md",
  "workspace": "/path/to/repo",
  "branch": "feat/example",
  "base_head": "<git rev-parse HEAD>",
  "status": "pending",
  "attempt": 0,
  "max_attempts": 3,
  "conversation_id": null,
  "exit_code": null,
  "reason": null,
  "updated_at": "2026-12-03T00:00:00Z"
}
```

Valid `status` values: `pending`, `running`, `success`, `retry`, `failed`.

## Step 2: Invoke `agy -p`

Update `.status.json` to `"status": "running"`, increment `attempt`, and update `updated_at`.

`agy` uses `-p` / `--print` / `--prompt` for non-interactive headless execution (note: `agy` has **no `-m` flag**).

Run from the target workspace directory:

```bash
agy -p "Read <handoff-path> and execute the task. Summarize files changed, verification results, and any blockers." \
  --mode accept-edits \
  --output-format text \
  --print-timeout 300s
```

Use `--output-format json` when you want machine-parseable output (and record `conversation_id` in `.status.json` if returned, so retries can resume the session).

### Progress monitoring (Mandatory)

Never launch `agy` and go silent until it exits. The caller MUST set up an interval check for callee progress before or immediately after launch:

- For a foreground run whose time bound fits the caller's tool limit, use the tool's own background/async execution with a periodic check.
- For any run that may exceed the foreground limit (first cold builds, large tasks, `--print-timeout 0s`), run it in the background, redirect output to a file, and arm a repeating monitor (e.g. the `Monitor` tool in Claude Code) that emits one line per interval, e.g. every 60s:
  - finished: the exit line from the output file, changed-file count (`git status --short | wc -l`), and latest commit (`git log -1 --format='%h %s'`);
  - still running: changed-file count and latest commit.
- Pick the interval from the task's expected duration; 60s is the default, longer for tasks expected to run many minutes. Re-arm at expiry if the run outlasts the monitor.
- Two consecutive ticks with an unchanged changed-file count is a stall signal: report it to the user instead of waiting for the timeout.
- When the caller itself exits before `agy` does, the handoff file, `.status.json`, and output file are the durable record; the `.status.json` still says `running` and a new session must resume from Step 3 verification, not from a fresh dispatch.

### Useful Flags (`agy --help`)

| Flag | Purpose |
|---|---|
| `-p`, `--print`, `--prompt` | Run a single prompt non-interactively and print the response |
| `--mode <mode>` | `plan` (read-only analysis), `accept-edits`, or `auto` |
| `--output-format <fmt>` | `text` (default), `json`, or `stream-json` (machine-parseable) |
| `--print-timeout <dur>` | Bound execution time (e.g., `300s`; `0s` waits until completion) |
| `--sandbox` | Run with terminal sandbox restrictions enabled |
| `--add-dir <path>` | Grant access to additional directories (repeatable) |
| `--model <name>` | Override model for this session |
| `--effort <level>` | `low\|medium\|high\|xhigh\|max` |
| `--disable-slash-commands` | Disable slash/skill expansion in print mode |
| `-r`, `--resume <id>` | Follow up on an existing `agy` conversation ID |

## Step 3: Verify & Update Status (`success` | `retry` | `failed`)

1. Check `git status` and `git diff` in the workspace — never trust a subagent summary blindly.
2. Run the relevant tests/linters yourself in the calling harness.
3. Update `.status.json` (`exit_code`, `reason`, `updated_at`, and `status`) using the table below:

| Condition | New `status` | Action |
|---|---|---|
| Exit `0` **and** calling-harness verification passes | `success` | Done; proceed with integration/commit |
| Transient error, timeout, or verification fails, and `attempt < max_attempts` | `retry` | Record exact failure in `reason`; retry with `-r <conversation_id> -p "<specific failure to fix>"` or an updated handoff file |
| Hard blocker (auth/ToS error, wrong branch/checkout, `BLOCKED`), 2 identical failures, or `attempt >= max_attempts` | `failed` | Stop retrying; report `reason` and `.status.json` path to the user |

4. **Never retry blindly** with the exact same prompt — always include the observed failure/verification output or stop if two attempts fail the same way.
5. Both the handoff file and `.status.json` live in `$TMPDIR`, so they will not pollute the repository.
