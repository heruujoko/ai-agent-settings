---
name: pr-maintainer
description: Maintain a GitHub pull request by triaging feedback, delegating review items, and guiding fixes through local commit and manual push approval
---

# PR Maintainer

Maintain an existing GitHub pull request using the local GitHub CLI. This command is written to be portable across coding agents such as Codex, Claude Code, Cursor-style agents, Antigravity, and similar tools.

## What This Command Does

1. Asks the user for the pull request URL.
2. Verifies that `gh` is installed and authenticated.
3. If `gh` is missing, stops and guides the user through installation and login.
4. Uses local `gh` to inspect the PR, review threads, comments, and unresolved feedback.
5. Splits each feedback thread into a separate work item.
6. Uses one sub-agent per feedback item when the environment supports delegated agents.
7. Requires each valid-change sub-agent to investigate and present a fix plan before making any edits.
8. Applies approved feedback locally, verifies the change, and prepares a local commit.
9. Replies to invalid feedback with a clear technical explanation and closes the thread.
10. Stops before push and asks the user to verify changes manually.
11. After the user approves and pushes, posts replies and resolves review threads.
12. Reports whether the PR is clean and ready to merge.

## Portability Rules

- Prefer local shell commands and `gh` over platform-specific integrations.
- Use generic terms like "sub-agent", "worker", or "delegated agent".
- If a reusable PR feedback agent exists in `./agents`, prefer it for per-thread investigation.
- If the environment does not support sub-agents, process each feedback item sequentially and clearly say that delegation is unavailable.
- Do not assume Codex-only, Claude-only, or Cursor-only tools exist.

## Execution Steps

### Step 1: Ask For The PR URL

Prompt the user for the pull request URL if it was not provided already.

Example:

```text
Please provide the GitHub pull request URL you want me to maintain.
```

### Step 2: Verify GitHub CLI Availability

Run:

```bash
gh --version
```

If `gh` is not installed:

1. Stop the workflow.
2. Tell the user that GitHub CLI is required for this command.
3. Provide short install guidance:

```text
GitHub CLI (`gh`) is required but not installed.

Install options:
- macOS: `brew install gh`
- Windows: `winget install --id GitHub.cli` or `choco install gh`
- Linux: see https://cli.github.com/manual/installation

After install, run:
`gh auth login`

Then re-run this command.
```

If `gh` is installed but not authenticated, guide the user to run:

```bash
gh auth login
```

Do not continue until `gh` is available and authenticated.

### Step 3: Inspect The Pull Request

Use the PR URL with local `gh` commands to gather:

- PR title, state, branch, author
- Review summaries
- Review comments
- Open review threads
- Unresolved feedback
- CI/check status if available

Preferred commands may include:

```bash
gh pr view <pr-url>
gh pr checks <pr-url>
gh api graphql ...
gh api repos/<owner>/<repo>/pulls/<number>/comments
```

Use whatever local `gh` commands are appropriate for the environment. The agent should normalize all feedback into a list of discrete thread-level work items.

### Step 4: Classify Feedback

For each feedback item, determine whether it is:

- `valid-change`: technically correct and requires code, tests, docs, or config updates
- `valid-no-change`: correct concern, but already addressed in the branch or resolved by current code
- `invalid`: based on a misunderstanding, incorrect assumption, or out-of-scope request
- `blocked`: ambiguous, conflicting, or unsafe to resolve without user input

If there are no unresolved feedback items, skip to the final merge-readiness assessment.

### Step 5: Delegate One Worker Per Feedback Item

If sub-agents are available:

- Prefer a dedicated PR feedback worker agent from `./agents` if one exists.
- Spawn one sub-agent per feedback item.
- Give each sub-agent a single thread to own.
- Require each sub-agent to return:
  - thread identifier
  - classification
  - rationale
  - proposed fix plan or reply draft
  - affected files if a code change is needed
  - expected verification steps
  - explicit statement that no edits were made yet for `valid-change` items

If sub-agents are not available:

- Process one feedback item at a time in the main agent.
- State explicitly that the environment does not support delegation and sequential handling is being used instead.

### Step 6: Approval Gate For Valid-Change Plans

For every `valid-change` item:

1. Present the sub-agent's proposed fix plan to the user before any file edits.
2. Include the rationale, expected files to change, and verification plan.
3. Ask for explicit approval for that specific feedback item.

Rules:

- No code edits, test edits, commits, or thread replies for a `valid-change` item before the user approves that item's plan.
- Approval must be per feedback item, not assumed globally.
- If the user rejects or revises the plan, update the plan and ask again.

### Step 7: Handle Valid Feedback Requiring Changes

For every `valid-change` item:

1. Investigate the code path and confirm the feedback is correct.
2. Wait for user approval of the proposed fix plan.
3. Make the smallest defensible change that resolves the issue.
4. Add or update tests when appropriate.
5. Run relevant verification locally.
6. Prepare a local commit with a clear message.

The command should allow the agent to commit locally, but it must not push automatically.

Before any push, stop and ask the user to verify manually.

Example:

```text
I have prepared the local changes and commit(s) for the valid PR feedback. Please review them locally. I will only push after your confirmation.
```

### Step 8: Handle Valid Feedback That Needs No Change

For every `valid-no-change` item:

- Draft a concise reply explaining where the issue is already addressed.
- Reference the relevant file, behavior, commit, or test when possible.
- Mark the thread ready for closure after the reply is posted.

### Step 9: Handle Invalid Feedback

For every `invalid` item:

- Draft a concise, technical reply that explains why the requested change is not needed or would be incorrect.
- Keep the tone factual and non-defensive.
- Close the thread after the reply is posted.

### Step 10: Handle Blocked Feedback

For every `blocked` item:

- Do not guess.
- Present the blocker clearly to the user.
- Explain what information or decision is needed before proceeding.
- Do not resolve the thread until the blocker is removed.

### Step 11: Push Gate

After local fixes and commits are ready:

1. Summarize what changed.
2. Ask the user to review locally.
3. Ask whether to push.

Rules:

- Never run `git push` without explicit user confirmation.
- If the user does not approve, stop and wait.
- If the user approves, push the prepared branch and continue.

### Step 12: Reply And Resolve Threads

After the push is complete:

- Post the prepared replies using local `gh`.
- Resolve or close only the threads that are actually addressed.
- Do not resolve threads with missing changes, missing replies, or open blockers.

The agent should keep a strict mapping between each feedback item and the exact reply, commit, and thread-resolution action.

### Step 13: Final Merge-Readiness Assessment

At the end, report one of these outcomes:

- `ready to merge`: no unresolved actionable feedback remains, no blocked threads remain, and checks are green or acceptable
- `not ready`: unresolved valid feedback, blocked items, failed checks, or pending user verification remain

The final summary should include:

- number of feedback threads reviewed
- number fixed with code changes
- number replied-to without code changes
- number rejected as invalid
- number still blocked
- whether the PR appears clean to merge

## Decision Rules

- Resolve a thread only after the relevant fix has been pushed or the reply has been posted.
- Require plan approval before any `valid-change` implementation work begins.
- Prefer minimal changes over broad refactors.
- If multiple comments point to the same root cause, consolidate the fix and explain that in the replies.
- If the feedback is outdated because the branch already changed, reply with the current state and close the thread.
- If a requested change would introduce regressions or conflict with accepted design, explain that clearly and do not implement it blindly.

## Suggested Output Structure

Use a concise structure like this while operating:

```text
PR: <title> (<url>)
Status: reviewing feedback

Feedback items:
1. <thread summary> -> valid-change
2. <thread summary> -> invalid
3. <thread summary> -> blocked

Pending approvals:
- thread 1: awaiting plan approval

Local changes prepared:
- <commit summary or file summary once approved and implemented>

Waiting for user:
- verify local changes
- confirm whether to push

Final status:
- ready to merge / not ready
```

## Important Guardrails

- Do not continue past setup if `gh` is unavailable.
- Do not make file edits for a `valid-change` item until the user approves that item's plan.
- Do not treat one approval as approval for all feedback items.
- Do not push without user approval.
- Do not close unresolved or ambiguous threads prematurely.
- Keep the user updated when the PR is blocked or fully clean.
