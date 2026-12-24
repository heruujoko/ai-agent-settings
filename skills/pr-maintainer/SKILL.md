---
name: pr-maintainer
description: Maintain a GitHub pull request through the GitHub CLI by creating PRs, reading review feedback, routing each feedback item back through the main workflow, and updating the PR until it is ready for human-approved merge.
---

# PR Maintainer

Use this skill when pull request work itself becomes an ongoing maintenance
loop.

This skill is for:

- creating a PR from the current branch with a full description
- reading PR feedback and classifying it
- returning one feedback item at a time to main as new scoped work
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
   main to relay to the user.
4. Continue only after `gh` is usable by the agent.

## Thread Enumeration (mandatory before triage)

Before reporting any feedback, build an explicit thread inventory.
PRs can have feedback in **two separate places**; neither alone is sufficient:

1. Inline review comments: `gh api repos/{owner}/{repo}/pulls/{pr}/comments --paginate`
2. Top-level reviews and issue comments: `gh pr view {pr} --json reviews,comments`
3. GraphQL review threads (maps REST comment ids to thread node ids used for
   resolution, and reports resolution state). Page with `-F after=<endCursor>`
   until `hasNextPage` is false so no thread is silently omitted:
   `gh api graphql -f query='query($pr:Int!, $after:String){ repository(owner:"<owner>",name:"<repo>"){ pullRequest(number:$pr){ reviewThreads(first:100, after:$after){ pageInfo{ hasNextPage endCursor } nodes{ id isResolved isOutdated comments(first:100){ nodes{ databaseId } } } } } } }' -F pr=<pr>`
   (omit `-F after=...` on the first call; pass the previous page's
   `endCursor` on subsequent calls)
   The nested `comments(first:100)` covers the first 100 comments per thread;
   for the rare thread with more, page its comments via a per-thread query on
   the `node(id:"<PRRT_...>")` ReviewThread (or fall back to the REST comment
   list and normalize by `in_reply_to_id`)

For each thread, record:
- `id` (REST comment id) — needed for replies. The REST listing also returns
  reply comments, so map every comment id in a thread (root and replies) to
  its thread id, and normalize a reply id to the thread's root comment id
  (the comment with `in_reply_to_id: null`) before calling
  `/comments/{id}/replies`
- `threadId` (GraphQL `PRRT_...` node id) and `isResolved` — needed for
  resolution and for verifying terminal state; resolve REST comment `id`s to
  thread ids with the `reviewThreads` mapping above
- `file:line` for inline comments
- `author` and `author_type` — human, bot/collaborator, or system
- `body` summary
- `commit_id` the comment reviewed (to detect outdated feedback)

Classify every thread into one of:
- **Actionable feedback** — route through main, one item at a time
- **Already applied** — fix is in a later commit on this branch; reply + resolve
- **Outdated / invalid** — reply with technical reasoning; do not resolve silently
- **Informational only** — no reply needed (e.g. bot header without inline comments)

Never report "no feedback" while any non-informational thread is unclassified.

## Main Integration

When the main workflow receives:

- a request to create a PR from the current project
- a PR URL or PR number for maintenance
- a request to read, triage, or respond to PR feedback

main should spawn the `PR monkey` role instead of handling the PR details
itself.

PR monkey does not replace the main workflow. It extends it.

### External feedback handling

When PR monkey finds actionable feedback:

1. Read the feedback through `gh`.
2. Select one actionable item.
3. Summarize that item for main.
4. Main treats it as a new request and routes it through research,
   planning, coding, and QA as needed.
5. After the fix is verified and committed by main, main dispatches PR monkey
   **again** with a closure ledger (see "Closure Dispatch"). PR monkey pushes
   the follow-up branch state, replies to the comment, resolves the thread if
   appropriate, and requests any follow-up review.
6. Then move to the next feedback item.

### Closure Dispatch (main → PR monkey, mandatory after every routed feedback decision — fix or decline)

The triage dispatch and the closure dispatch are two separate PR monkey runs.
Restricting the triage run to read-only does **not** move replies, resolution,
or review requests into main. Main never posts thread replies, resolves
threads, or requests reviews itself.
Threads classified **Already applied** or **Outdated / invalid** close the same
way: they are rows in the closure ledger (reply = the SHA that already applied
the fix, or the technical reasoning) and are never closed by the triage run or
by main.

The closure handoff contains:

- PR URL, branch, and the fix commit SHA(s) to push — present only when the
  decision was a fix; a decline-only closure pushes nothing
- one row per thread: `REST comment id + GraphQL thread id (PRRT_...) -> reply
  text (fix SHA or decline reason) -> resolve: yes/no`
- review re-requests to make (for example `request-pod-review`)
- for decline-only closures: reply with the decline reason, resolve as decided
  in the ledger, and re-request review only if main names it

PR monkey returns the post-closure thread ledger.

Do not batch multiple independent comments into one ambiguous task unless
main explicitly re-scopes them together.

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
2. Resolve the thread with the GraphQL mutation
   `gh api graphql -f query='mutation{resolveReviewThread(input:{threadId:"<PRRT_...>"}){thread{isResolved}}}'`
   when the fix is on the branch and the reply references the commit SHA. (REST
   has no resolve endpoint; get thread ids from `reviewThreads` in GraphQL.)
3. Re-run thread enumeration (REST comments, `gh pr view --json reviews,comments`,
   and the GraphQL `reviewThreads` query) and confirm via `isResolved` that every
   actionable thread is in a terminal state: replied+resolved, or explicitly
   still-open with a reason.
4. Report the final thread ledger: `id -> state` so nothing is silently dropped.

## Anti-Skip Checklist

Before reporting "PR is ready" or "no remaining feedback":

- [ ] Enumerated inline review comments via `gh api .../pulls/{pr}/comments`
- [ ] Enumerated top-level reviews and issue comments via `gh pr view --json`
- [ ] Every thread has a recorded classification
- [ ] Every actionable thread has a reply and (if applicable) is resolved
- [ ] Replies, resolutions, and review requests were made by a PR monkey
      dispatch (creation or closure), not by main
- [ ] Any still-open thread is listed explicitly with a reason

## Allowed Work

- create PRs with full Markdown bodies
- inspect reviews, comments, and thread state
- map comments to files, commits, and scoped follow-up tasks
- push already-approved fixes from the current branch
- reply and resolve review threads once the routed fix is present
- request and re-request reviews (for example `request-pod-review`) after
  pushing a fix
- report remaining open feedback and merge readiness

## Prohibited Work

- do not solve review feedback directly outside the main workflow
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
- `## Verification Evidence` when the project has local evidence verification (a
  `.agi/verification/` directory, an evidence skill, or a documented requirement): local
  screenshots for UI changes, `curl` request/response test cases for API or logic changes.
  Follow the `codework` **Local Verification Evidence** gate, and refresh the section after
  a push that changes the verified behavior

## Output Expectations

Return concise, durable artifacts:

- PR URL and title when creating a PR
- one feedback item at a time when triaging review comments
- push result and thread reply status after a routed fix lands
- explicit list of remaining blockers, open feedback, and merge dependencies
