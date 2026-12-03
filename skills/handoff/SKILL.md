---
name: handoff
description: Use when compacting the current conversation into a portable handoff document for another agent, harness, or session to pick up.
argument-hint: "What will the next session be used for?"
disable-model-invocation: true
origin: "github.com/mattpocock/skills (MIT)"
---

# Handoff

Write a concise, portable handoff document summarizing the current conversation so a fresh agent or another harness can continue the work seamlessly.

## When to Use

- **Use `/handoff` when:**
  - Switching AI harnesses (e.g., Claude Code ↔ Codex ↔ Antigravity `agy` ↔ DSH).
  - Moving context into a different directory, branch, or worktree.
  - Handing work off to a colleague or spinning up a parallel follow-up session.
- **Do NOT use `/handoff` when:**
  - Staying in the same session and directory (use `/compact` or `/clear` instead).

## Output Location

Save to the OS temporary directory — **never** inside the active repository/workspace:
- macOS / Linux: `"${TMPDIR:-/tmp}/handoff-<topic>-<YYYYMMDD-HHMMSS>.md"`
- Windows: `%TEMP%\handoff-<topic>-<YYYYMMDD-HHMMSS>.md`

## Required Contents

1. **Goal & Next-Session Focus** — What we are trying to achieve, tailored to the user's argument if provided.
2. **Current State** — Repo path, current `git branch`, `git rev-parse HEAD`, what is already done, what is in progress, and any failing/passing checks.
3. **Key Decisions & Constraints** — Architectural choices, scope boundaries, and gotchas discovered so far.
4. **Suggested Skills** — Specific skills the incoming agent should invoke (e.g., `systematic-debugging`, `verification-before-completion`).
5. **References (Paths & URLs Only)** — Point to specs, plans, ADRs, issues, commits, diffs, and source files by path/line or URL. **Do not duplicate file contents.**
6. **Next Steps** — Concrete, ordered actions and observable acceptance criteria for the incoming agent.

## Security & Redaction (Mandatory)

Before writing the file, redact any sensitive data:
- API keys, OAuth tokens, session cookies, bearer tokens
- Passwords, private keys, `.env` secrets
- Personally identifiable information (PII)

## After Writing

Reply to the user with:
1. The exact handoff file path.
2. A brief summary of what was captured.
3. Ready-to-run continuation commands, e.g.:
   - Antigravity CLI: `agy -p "Read <handoff-path> and continue."`
   - Interactive harness: `Read <handoff-path> and continue.`

If the handoff will be executed by an automated caller (e.g., `delegate-to-antigravity`), pair it with a sibling `<handoff-path>.status.json` tracking `status` (`pending` | `running` | `success` | `retry` | `failed`), `attempt`, `max_attempts`, `exit_code`, and `reason`.
