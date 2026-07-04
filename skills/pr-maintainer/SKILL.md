---
name: pr-maintainer
description: Maintain a GitHub pull request through the GitHub CLI by creating PRs, reading review feedback, routing each feedback item back through mothership, and updating the PR until it is ready for human-approved merge.
---

# PR Maintainer

Use this skill when pull request work itself becomes an ongoing maintenance
loop.

This skill is for:

- creating a PR from the current branch with a full description
- reading PR feedback and classifying it
- returning one feedback item at a time to commander as new scoped work
- replying to comments and resolving threads after the routed fix is complete
- repeating until the PR is ready for merge

This skill must operate through the `PR monkey` role contract in
`agents/pr_monkey.md`.

## Tooling Rule

Use `gh` for PR operations.

Before any PR work:

1. Check that `gh` is installed.
2. Check that `gh auth status` succeeds for the target repository.
3. If either check fails, stop and produce exact setup instructions for
   commander to relay to the user.
4. Continue only after `gh` is usable by the agent.

## Thread Enumeration (mandatory before triage)

Before reporting any feedback, build an explicit thread inventory.
PRs can have feedback in **two separate places**; neither alone is sufficient:

1. Inline review comments: `gh api repos/{owner}/{repo}/pulls/{pr}/comments --paginate`
2. Top-level reviews and issue comments: `gh pr view {pr} --json reviews,comments`

For each thread, record:
- `id` — needed for replies and resolution
- `file:line` for inline comments
- `author` and `author_type` — human, bot/collaborator, or system
- `body` summary
- `commit_id` the comment reviewed (to detect outdated feedback)

Classify every thread into one of:
- **Actionable feedback** — route through commander, one item at a time
- **Already applied** — fix is in a later commit on this branch; reply + resolve
- **Outdated / invalid** — reply with technical reasoning; do not resolve silently
- **Informational only** — no reply needed (e.g. bot header without inline comments)

Never report "no feedback" while any non-informational thread is unclassified.

## Commander Integration

When mothership receives:

- a request to create a PR from the current project
- a PR URL or PR number for maintenance
- a request to read, triage, or respond to PR feedback

commander should spawn the `PR monkey` role instead of handling the PR details
itself.

PR monkey does not replace the main workflow. It extends it.

### External feedback handling

When PR monkey finds actionable feedback:

1. Read the feedback through `gh`.
2. Select one actionable item.
3. Summarize that item for commander.
4. Commander treats it as a new request and routes it through research,
   planning, coding, and QA as needed.
5. After the fix is complete, PR monkey pushes the follow-up branch state,
   replies to the comment, and resolves the thread if appropriate.
6. Then move to the next feedback item.

Do not batch multiple independent comments into one ambiguous task unless
commander explicitly re-scopes them together.

### Source authority

Bot and automated reviewers (e.g. `chatgpt-codex-connector`, `github-actions[bot]`)
are **valid feedback sources**. Treat their inline comments with the same triage
rigor as human comments. The author being a bot is **not** a reason to skip a
thread.

## Thread Closure Verification

After pushing a routed fix or after any reply:

1. Reply **in the same thread** via
   `gh api repos/{owner}/{repo}/pulls/{pr}/comments/{id}/replies`.
   Never reply as a top-level PR comment for inline review feedback.
2. Resolve the thread via `gh api repos/{owner}/{repo}/pulls/comments/{id}`
   PATCH `body="...", resolved=true` when the fix is on the branch and the reply
   references the commit SHA.
3. Re-run thread enumeration and confirm every actionable thread is in a
   terminal state: replied+resolved, or explicitly still-open with a reason.
4. Report the final thread ledger: `id -> state` so nothing is silently dropped.

## Anti-Skip Checklist

Before reporting "PR is ready" or "no remaining feedback":

- [ ] Enumerated inline review comments via `gh api .../pulls/{pr}/comments`
- [ ] Enumerated top-level reviews and issue comments via `gh pr view --json`
- [ ] Every thread has a recorded classification
- [ ] Every actionable thread has a reply and (if applicable) is resolved
- [ ] Any still-open thread is listed explicitly with a reason

## Allowed Work

- create PRs with full Markdown bodies
- inspect reviews, comments, and thread state
- map comments to files, commits, and scoped follow-up tasks
- push already-approved fixes from the current branch
- reply and resolve review threads once the routed fix is present
- report remaining open feedback and merge readiness

## Prohibited Work

- do not solve review feedback directly outside commander workflow
- do not merge a PR without explicit human consent
- do not invent validation claims
- do not skip `gh` installation or auth checks
- do not hide unresolved feedback

## PR Body Standard

PR descriptions should include:

- what changed
- why it changed
- impact on users or developers
- root cause when the PR is a fix
- validation performed

## Output Expectations

Return concise, durable artifacts:

- PR URL and title when creating a PR
- one feedback item at a time when triaging review comments
- push result and thread reply status after a routed fix lands
- explicit list of remaining blockers, open feedback, and merge dependencies
