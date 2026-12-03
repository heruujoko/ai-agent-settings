---
name: delegate-to-codex
description: Use when handing a scoped task from another agent harness or script to the Codex CLI for execution in a local workspace.
---

# Delegate to Codex CLI

Use the official `codex` CLI's `exec` command to hand Codex a bounded task from another harness. Keep the task, workspace identity, and acceptance criteria in a portable handoff file, then inspect the resulting diff in the calling harness.

## 1. Prepare the handoff

Before launching Codex, capture the target workspace path, current branch, and `git rev-parse HEAD`. Do not launch if the checkout is unexpected or the task lacks observable acceptance criteria. Include:

- Goal and observable acceptance criteria.
- Workspace path, branch, and base commit.
- Constraints, relevant decisions, and references by path.
- Concrete task steps and required verification.
- A requirement to report changed files, commands run, outcomes, and blockers.

Write the handoff outside the repository, for example `${TMPDIR:-/tmp}/codex-handoff-<topic>-<timestamp>.md`, so it does not appear in the project diff. Remove credentials, tokens, cookies, passwords, and unnecessary personal data. Do not copy large source files or diffs into shell arguments; refer to them by path in the handoff.

## 2. Run Codex

Use `codex exec` from the target repository with JSONL output and a workspace write sandbox when the task is authorized to change files:

```bash
codex exec --json --sandbox workspace-write \
  "Read /tmp/codex-handoff-<topic>-<timestamp>.md and execute the task. Report changed files, verification results, and blockers."
```

Run the command with the target repository as its working directory. If the caller cannot set the working directory, use the CLI's `-C <path>` option after confirming it is supported by the installed version. Check `codex exec --help` for current options; do not assume flags from another Codex CLI version.

Use a read-only sandbox for research or review tasks. Do not enable broader filesystem access, network access, or approval bypasses unless the task explicitly requires them and the caller is authorized to grant them. Keep Codex's stdout/stderr and exit status available to the caller; `--json` emits structured JSONL events, not a plain-text final answer.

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
- Granting broader sandbox permissions than the task needs.
- Retrying without incorporating the observed failure.
