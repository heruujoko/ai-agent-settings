---
name: delegate-to-omp
description: Use when delegating a scoped task from another agent harness or script to the Oh My Pi (omp) CLI in headless mode.
---

# Delegate to Oh My Pi (`omp`)

Use the official `omp` CLI in headless print mode (`omp -p`) to hand a bounded task to OMP with a specific model (for example, `glm53-flash`, `opus`, or `openai/gpt-5.2`).

> **Tip:** When routing across multiple harnesses/models with circuit-breaker failover and `jev` selection, prefer the `delegate` skill (`agent-stack-delegate run`), which invokes `omp` automatically using your per-orchestrator `~/.<harness>/agent-stack/delegation.json`.

## 1. Prepare the Handoff

Capture the target workspace path, `git branch --show-current`, and `git rev-parse HEAD`. Write a portable handoff file outside the repository (`${TMPDIR:-/tmp}/omp-handoff-<topic>-<timestamp>.md`) containing:
- Goal and observable acceptance criteria.
- Workspace path, branch, and base commit (with mandatory `BLOCKED` check on mismatch).
- Constraints, references by file path, and required verification commands.
- Strip all secrets, tokens, cookies, and PII.

## 2. Run `omp -p`

Invoke `omp` non-interactively with `--model`, `--mode=json`, `--cwd`, and `--no-session`:

```bash
omp -p \
  --model=glm53-flash \
  --mode=json \
  --cwd="$(pwd)" \
  --no-session \
  "Read /tmp/omp-handoff-<topic>-<timestamp>.md and execute the task. Summarize files changed, verification results, and any blockers."
```

Useful flags (`omp --help`):
- `-p, --print`: Non-interactive single-prompt execution.
- `--model=<value>`: Model selector (fuzzy or `provider/model`).
- `--mode=json`: Machine-parseable JSON output.
- `--cwd=<dir>`: Target repository directory.
- `--no-session`: Ephemeral run without polluting saved session history.

For long runs, redirect output to a file and monitor progress periodically (`git status --short | wc -l` and output file growth).

## 3. Verify in the Calling Harness

1. Inspect `git status` and the complete `git diff` in the target workspace.
2. Re-run tests and checks in the calling harness; do not trust the delegate's summary alone.
3. Stop immediately on checkout `BLOCKED`, auth/quota errors, or two identical failures. Do not push, open PRs, or merge unless separately authorized.
