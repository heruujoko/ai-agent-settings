# PR Maintainer Design

**Goal:** Define a portable agent command that can maintain a GitHub pull request using local `gh`, process review feedback, delegate one sub-agent per feedback item when supported, require per-item plan approval before edits, and stop for user verification before any push.

## Scope

The command lives in `commands/pr-maintainer.md` and is written as agent instructions rather than a product-specific script. It must be understandable by Codex, Claude Code, Cursor-style agents, and similar coding assistants that can inspect a repo, run shell commands, and optionally spawn sub-agents.

## Core Workflow

1. Ask the user for the PR URL.
2. Check that `gh` is installed and authenticated.
3. If `gh` is unavailable, stop and guide the user through installation and `gh auth login`.
4. Fetch PR metadata, review comments, and unresolved feedback using local `gh`.
5. Normalize each review thread into one feedback item.
6. Spawn one sub-agent per feedback item when the environment supports it.
7. For valid feedback that requires code changes, the worker returns a fix plan first and waits for user approval before any edits.
8. After approval, make the change locally, verify it, and prepare a local commit.
9. For invalid feedback, draft a concise reply explaining why no change is needed.
10. Stop before `git push` and ask the user to review manually.
11. After user approval and push, post replies and resolve threads.
12. Report whether the PR is clean and ready to merge.

## Portability Rules

- Do not depend on Codex-only APIs or tools in the command text.
- Use generic wording such as "sub-agent", "parallel agent", or "delegate worker" rather than platform-specific instructions.
- Prefer a reusable local worker agent in `./agents` when one is available.
- Require a sequential fallback when sub-agents are unavailable.
- Keep `gh` as the source of truth for PR interaction.

## Safety Rules

- Never push without explicit user confirmation.
- Never implement a `valid-change` feedback item before the user approves that item's plan.
- Never resolve a thread before the corresponding fix or reply has been posted.
- Surface conflicting or ambiguous feedback as blockers.
- Keep the user informed about remaining unresolved threads and merge readiness.
