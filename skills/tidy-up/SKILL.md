---
name: tidy-up
description: "Use when the user asks to tidy up, clean up, or remove leftover branches and work after a feature or task is finished; before deleting any branch, stash, or worktree left over from merged work."
---

# Tidy Up

Clean leftover git state after finished work. Nothing is cleaned until its work
is verifiably done: **merged** or **MR/PR closed**. Everything else: ask the
user — never decide for them, never delete to "find out later".

## Survey first, delete last

1. Inventory candidates, changing nothing:
   ```bash
   git branch -vv                 # local branches + tracking status
   git stash list                 # stashes
   git worktree list              # worktrees
   git status --short             # uncommitted changes on current branch
   git fetch --prune              # sync remote refs (origin/*: gone = deleted remotely)
   ```
2. Classify every branch into exactly one of:
   - **Cleanable** — work verifiably merged or MR/PR closed (below).
   - **Active** — current branch, ahead of its base, or referenced by a worktree.
   - **Unclear** — anything else. Stop and ask the user; list why it is unclear.

## Proving "merged" — do not trust one signal

`git branch --merged main` misses squash merges and rebase merges. Use at least
one remote/MR check when no local merge commit exists:

```bash
gh pr list --state merged --head <branch>     # PR merged?
gh pr list --state closed --head <branch>     # closed without merge → ask user
git cherry main <branch>                      # '-' prefix = patch already in main (squash-safe)
```

A branch counts as cleanable when ANY holds:
- fully merged into its base (`git branch --merged`), or
- squash/rebase-merged: `git cherry` shows all commits as `-`, or
- its MR/PR is merged on the remote (`gh`), or
- remote branch is gone after `fetch --prune` and local is not ahead.

**MR closed without merge does NOT count as done by itself** — the work was
rejected or abandoned. Ask the user whether to delete or keep it.

## Deletion rules

- Delete only classified-cleanable branches: `git branch -d <branch>` (never
  `-D` — a refused `-d` means git disagrees with your classification; stop and
  investigate, do not force).
- Stashes and worktrees: never remove without naming each one and getting
  explicit user confirmation, even when they look abandoned.
- After deletion, run `git fetch --prune` and show the user the final
  `git branch -vv` state.

## Common Mistakes

| Mistake | Why it hurts | Do instead |
|---|---|---|
| `-D` after `git branch -d` refuses | Deletes genuinely unmerged commits | Treat refusal as a classification error; re-verify |
| Trusting `--merged` alone | Squash-merged branches look unmerged; unmerged-but-empty ones look merged | Cross-check with `git cherry` / `gh pr` |
| Treating "closed MR" as "done" | Rejected work gets silently deleted | Ask the user |
| Deleting stashes/worktrees unasked | Irrecoverable uncommitted work | List them and confirm each |
| Silently keeping unclear branches | User asked to tidy; ambiguity hides leftover work | Ask, with reasons per branch |

## Red Flags — STOP

- You are about to run `git branch -D`, `git stash drop`, or `git worktree remove`
  without an explicit user yes for that exact item.
- You call a branch "safe to delete" based on its name (`feature-x-done`,
  `temp`) rather than merge state.
- You skip asking because "it's probably fine" or "the user said tidy up".

**All of these mean: stop and ask the user.**
