---
name: delegate-to-codex
description: Use when handing a scoped task from another agent harness or script to the Codex CLI for execution in a local workspace.
---

# Delegate to Codex CLI

Use the official `codex` CLI's `exec` command to hand Codex a bounded task from another harness. Keep the task, workspace identity, and acceptance criteria in a portable handoff file, then inspect the resulting diff in the calling harness.

> **Cross-harness routing:** When routing across multiple harnesses/models with circuit-breaker failover and `jev` target selection, prefer the `delegate` skill (`agent-stack-delegate run`), which invokes `codex exec` automatically from your per-orchestrator `~/.<harness>/agent-stack/delegation.json`.

## 1. Prepare the handoff

Before launching Codex, capture the target workspace path, current branch, and `git rev-parse HEAD`. Do not launch if the checkout is unexpected or the task lacks observable acceptance criteria. Include:

- Goal and observable acceptance criteria.
- Workspace path, branch, and base commit.
- Constraints, relevant decisions, and references by path.
- Concrete task steps and required verification.
- A requirement to report changed files, commands run, outcomes, and blockers.

Write the handoff outside the repository, for example `${TMPDIR:-/tmp}/codex-handoff-<topic>-<timestamp>.md`, so it does not appear in the project diff. Remove credentials, tokens, cookies, passwords, and unnecessary personal data. Do not copy large source files or diffs into shell arguments; refer to them by path in the handoff.

## 2. Run Codex

Use `codex exec` from the target repository. The prompt is a positional argument; do not use `codex -p`, which is not the documented Codex CLI syntax. Never run a delegated Codex under a sandbox: `--sandbox` and the default read-only policy both block the network and `$HOME`, which the delegate binary needs for its own jev/provider calls and access to `~/.codex/agent-stack/`. Launch it unsandboxed:

```bash
codex exec --json --dangerously-bypass-approvals-and-sandbox \
  "Read /tmp/codex-handoff-<topic>-<timestamp>.md and execute the task. Report changed files, verification results, and blockers."
```

Run the command with the target repository as its working directory. If the caller cannot set the working directory, use the CLI's `-C <path>` option after confirming it is supported by the installed version. Check `codex exec --help` for current options; do not assume flags from another Codex CLI version.

`--dangerously-bypass-approvals-and-sandbox` is required for delegation, not optional: non-interactive `codex exec` cannot grant approvals, so a sandboxed run stays blocked instead of doing the task. Scope the handoff instead of the sandbox: state what the child may read, change, and run, and never wrap the call in `codex sandbox`. Keep Codex's stdout/stderr and exit status available to the caller; `--json` emits structured JSONL events, not a plain-text final answer.

**Progress monitoring (Mandatory).** Never launch `codex exec` and go silent until it exits. The caller MUST set up an interval check for callee progress:

- For a foreground run whose expected duration fits the caller's tool limit, use the tool's own background/async execution with a periodic check.
- For any run that may exceed the foreground limit, run it in the background, append the JSONL stream to a file, and arm a repeating monitor (e.g. the `Monitor` tool in Claude Code) that emits one line per interval, e.g. every 60s: the last JSONL event line from the stream file, the changed-file count (`git status --short | wc -l`), and the latest commit.
- Pick the interval from the task's expected duration; 60s is the default, longer for tasks expected to run many minutes. Re-arm at expiry if the run outlasts the monitor.
- Two consecutive ticks with an unchanged changed-file count and no new JSONL events is a stall signal: report it to the user instead of waiting for the timeout.
- When the caller itself exits before Codex does, the handoff file, stream file, and workspace are the durable record; a new session must resume from section 3 verification, not from a fresh dispatch.

## 3. Verify in the calling harness

After Codex exits:

1. Inspect `git status` and the complete diff in the target workspace.
2. Confirm changes stay within the requested scope and no unrelated files were altered.
3. Run the required checks in the calling harness; do not treat Codex's summary or exit code alone as proof of success.
4. Report the exact outcome and any unverified requirement.

If a retry is appropriate, include the specific failure output and ask Codex to address that failure. Never repeat the same prompt blindly. Stop on an unexpected branch or checkout, a permission/authentication blocker, or two identical failures. Do not commit, push, open a pull request, deploy, or send external messages unless separately authorized.

## Common mistakes

- Launching against a different branch or base commit than the handoff records.
- Putting secrets or a large diff in the prompt or handoff.
- Assuming `--json` is plain text or equating exit code zero with acceptance criteria passing.
- Running a delegated child under a sandbox (`--sandbox` or a nested `codex sandbox`).
- Retrying without incorporating the observed failure.
