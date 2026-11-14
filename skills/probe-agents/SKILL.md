---
name: probe-agents
description: Use when the agent harness or checkout behavior is unknown, before costly delegation in an unfamiliar environment, or after a subagent checkout mismatch, invisible edits, or failed integration.
---

# Probe Agents

Discover a usable delegation path with one disposable write, not a real implementation.
Main runs the probe, verifies the result independently, and owns the decision to proceed.
A tool accepting a launch does not prove shared-checkout access.

## Boundaries

- Follow the current dispatch policy. Inspect the live Agent schema and actual arguments;
  never infer that isolation is required from a past launch. Omit `isolation` and `effort` —
  a global `PreToolUse` guard (`hooks/agent-launch-guard.py`) strictly denies either key, so a
  launch carrying them is blocked before the agent starts. If shared-checkout launch is
  unavailable, stop and ask—do not create a worktree.
- After a wrong-checkout stop, this skill does not override the no-redispatch rule. Obtain
  explicit permission for a diagnostic attempt; the user's request to run this probe after
  that failure authorizes one bounded diagnostic, not implementation or repeated retries.
- No commits, pushes, cherry-picks, branch switches, merges, or permission workarounds.
  Do not test by writing real project code. Do not discard existing edits or artifacts.

## One-Probe Protocol

1. **Capture main's identity immediately before dispatch.** Record physical working
   directory, Git top-level, current branch, exact HEAD, and working-tree status. If HEAD
   is detached or Git is absent, report it and agree on the intended target before writing.
   Note relevant live schema fields and the agent type/model being tested.
2. **Launch one minimal agent.** Use `[SUBAGENT TASK]`, the exact checkout identity, and
   the scoped instructions below. Follow local model routing; do not inherit an expensive
   main model accidentally. No nested delegation or orchestration skills. Keep output short.
   While the probe runs, main makes no commits, merges, or branch switches on the shared
   checkout — moving HEAD under a running agent produces a stale-identity BLOCKED that says
   nothing about the harness (observed 2026-11-10). If that happens, it is a corrected
   re-dispatch with the stable SHA, not a new probe result.
3. **Agent verifies before writing.** Print physical working directory, Git top-level,
   branch, and HEAD. Any mismatch => `BLOCKED`, no file changes. On a match, create a new
   unique file with `mktemp` in the agreed repository root (`.agent-probe.XXXXXXXX`). Write
   only a main-provided nonsecret nonce. Return the absolute path, nonce, and identity;
   leave the file for main. Never overwrite a supplied filename or print environment
   variables, credentials, transcripts, or unrelated file contents.
4. **Wait for completion; do not poll or duplicate work.** Main then checks the returned
   path is a newly created regular, non-symlink file within the agreed root, reads it, and
   verifies the exact nonce. Recheck main's identity and status. Confirm the agent's write
   is visible in the intended checkout; matching HEAD alone is insufficient.
5. **Clean up only the inspected probe file.** Remove that exact disposable path, not a
   glob or directory. Confirm no other project files changed. If visibility fails, do not
   chase the agent into another branch or merge its work; report the mismatch and stop.
6. **Record the result.** For this session: `VERIFIED` or `BLOCKED`, checkout/branch/HEAD,
   tool arguments used, agent type/model, visibility evidence, cleanup status, and known
   limits. Use only the verified launch method for subsequent tasks. Re-probe after a
   checkout, harness, agent configuration change, or integration failure. Never repeat
   an identical failed call; another attempt requires a changed cause and authorization.

## Reuse and Persistence

Default to a session-local note. If asked to remember, first check for an existing memory
and update it rather than duplicating it. Save a minimal, nonsecret recipe and its scope,
not transient probe paths, transcripts, or a universal claim about all harnesses. A remembered
recipe is a hint: validate the current schema and checkout before using it in a new session.
If persistent memory is unavailable, report that rather than inventing storage.

## Acceptance Checks

- Shared checkout: main can read the agent-created nonce and clean up only that file.
- Same HEAD, different branch/root: agent stops without writing; no integration attempt.
- Optional isolation field: omitted, not enabled "just to be safe".
- Invisible file or failed merge: no real-task retry; report evidence and ask.
- Previously saved success: changed harness invalidates it; probe again before real work.

This diagnoses delegation mechanics, not implementation correctness or test reliability.
