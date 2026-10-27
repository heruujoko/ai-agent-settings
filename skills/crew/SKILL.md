---
name: crew
description: Use when the user invokes crew or requests a session-wide preference for subagent delegation.
---

# Crew

For the rest of this session, proactively consider subagents for suitable work, including research and non-coding tasks. Delegate when independent work, broad investigation, or focused execution benefits from it; do not spawn for simple lookups or duplicate delegated work. Prefer fewer, well-scoped dispatches over agent count. The preference lasts until the user changes it; it cannot guarantee persistence through context loss.

## Boundaries

- Follow higher-priority instructions and the active workflow. **codework** keeps its DIRECT lane in main and its main-thread review; **l3** keeps its decision, approval and PR boundaries. Crew does not itself authorize commits, pushes, worktrees, external actions, or a workflow tool.
- Main owns user decisions, integration, code review and verification. Never delegate repository code review. Verify important claims and tests yourself before reporting them.
- Check the active agent tool's schema and project policy. Use shared checkout when supported; do not create a worktree or use remote isolation without explicit authorization. If required isolation prevents an allowed dispatch, work in main and explain briefly.

## Dispatch

1. Define each agent's goal, scope, relevant context, constraints, and expected output. Prefix delegated prompts with `[SUBAGENT TASK]` to prevent nested orchestration.
2. For repository dispatches, record the current branch and HEAD and include both in the prompt. Require the agent to verify both before reading broadly or changing anything and stop on mismatch.
3. Run independent read-only investigations concurrently when appropriate. Run editing agents sequentially in the shared checkout; never have concurrent writers. Do not delegate a task already in progress elsewhere.
4. Wait for each result, reconcile it against the task, inspect changes in main and run relevant checks yourself. If the agent is blocked or unavailable, resolve the blocker or continue directly without inventing results.

**Example:** For a multi-area feature, delegate independent read-only research while main clarifies requirements; then send one executor the approved implementation scope. Main reviews the integrated diff and reruns tests.
