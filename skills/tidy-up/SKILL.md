---
name: tidy-up
description: "Use when the user asks to tidy up, clean up, or remove leftover branches and work after a feature or task is finished; before deleting any branch, stash, or worktree left over from merged work."
---

# Tidy Up

Clean up artifacts of the finished work in the current task context. A tidy-up request
authorizes removing its unused, finished worktrees and discarding uncommitted changes
proven to have been created by this session. It does not authorize discarding unrelated
or unknown work. Follow the active harness's sandbox and approval requirements for every
operation; this skill does not override them.

## Survey and classify

Inventory before deleting: `git branch -vv`, `git stash list`, `git worktree list`, and
`git status --short` in the main checkout and each candidate worktree. Inspect staged,
unstaged, untracked, and relevant ignored files as well as stash contents. Fetch and prune
remote refs when appropriate. Do not use a name, timestamp, or location alone to infer
ownership, completion, or lack of use.

For each candidate, identify its relationship to the current task, completion, use, and
ownership. Use session actions and recorded pre-work state to identify changes created by
this session; use the diff and stash contents as supporting evidence. A clean status alone
does not prove a worktree is unused: check known active agents, processes, or other users
of it. A locked worktree or uncertain use is not safe to remove. Never remove the main
checkout or a worktree in active use.

Treat a related branch or worktree as finished only when its work is verified merged into
its intended base (including a remotely confirmed merged PR), or the user explicitly
identifies its work as disposable. A closed PR without merge or a missing remote branch
alone is not proof of completion. For squash/rebase merges, check the PR or `git cherry`;
do not rely solely on `git branch --merged`.

Classify each item:

- **Cleanable:** related to the current task, finished and unused, with every change to
  discard proven session-created or explicitly authorized by the user.
- **Preserve:** active or unrelated work, including unrelated branches and stashes.
- **Unclear:** a relevant item's provenance, completion, use, or content is uncertain.
  Preserve it and ask a focused question naming the item and uncertainty. Continue with
  independent cleanable items.

## Clean up

Remove cleanable task worktrees without a separate per-worktree confirmation. Before
removing a dirty worktree, verify ownership of every affected change, including ignored
and untracked files; discard only proven session-created changes. If changes from this
session and another source share a file, preserve the file unless the session changes
can be safely separated and verified. Do not use a broad reset or clean command that
could remove unknown work. If any remaining content is unrelated or uncertain, preserve
the worktree and ask about it rather than removing it.

Discard session-created uncommitted changes in the main checkout only when they are
identified as disposable remnants of the completed task. Preserve unrelated or unknown
changes and ask before discarding them. Do not discard a stash merely because it exists:
confirm it belongs to this session and contains only disposable task work; otherwise
preserve it and ask if relevant to the requested cleanup.

Delete only related, finished local branches with `git branch -d`. If Git refuses, stop
and investigate; never use `-D` without explicit authorization for that branch. Do not
delete or prune other people's remote branches as a side effect of local cleanup.

Afterward, inspect `git status --short`, `git worktree list`, and `git branch -vv`; report
what was removed, retained, and any unresolved items. A request to tidy does not justify
guessing about unknown work or bypassing permission controls.
