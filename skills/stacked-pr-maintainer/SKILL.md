---
name: stacked-pr-maintainer
description: Use when maintaining multiple stacked GitHub pull requests where each PR's base is the previous PR's branch. Work from the bottom PR upward one at a time, looping on each PR until it is green and merged before moving to the next.
---

# Stacked PR Maintainer

Maintain a stack of pull requests where each PR targets the previous PR's branch, not `main`. Work the stack **bottom-up, one PR at a time**: fully resolve the lowest open PR, merge it, then move to the next PR in the stack. Repeat until every PR is merged.

## When to Use

- Multiple PRs stacked on each other (`PR#5 → PR#4 → main`)
- Fixing one PR requires re-cascading through higher PRs
- CI failures on a lower PR block all higher PRs
- Review threads on higher PRs reference code that originated in lower PRs

Do NOT use for a single PR — use `pr-maintainer` instead.

## Stack Model

```
main
 └── feat/her-25 (PR#4)
      └── feat/her-27 (PR#5)
           └── feat/her-30 (PR#6)
                └── feat/her-28 (PR#7)
```

Each PR's base is the branch below it. When PR#4 merges into `main`, PR#5's base automatically becomes `main`.

## Bottom-Up Maintenance Loop

Process the stack as a pipeline from the bottom:

```
while lowest_open_pr exists:
    1. Focus on the lowest open PR (base of the remaining stack).
    2. Rebase it onto its target base if needed (usually origin/main or the previously merged PR).
    3. Address every open thread and CI failure on that PR.
    4. Cascade any fixes made in this PR up to the remaining higher PRs.
    5. Verify CI is green and no unresolved threads remain.
    6. Merge the PR with the stacked PR async API.
    7. Move to the next open PR in the stack.
```

Never jump to PR#6 while PR#5 is still open and unmerged. A failure in the foundation invalidates work above it.

## Per-PR Readiness Check

Before merging any PR, it must satisfy all three conditions:

```bash
gh pr view <N> --repo <owner>/<repo> --json state,mergeable
gh pr checks <N> --repo <owner>/<repo>
gh api graphql -f query='query($pr:Int!){ repository(owner:"<owner>",name:"<repo>"){ pullRequest(number:$pr){ reviewThreads(first:100){ nodes{ isResolved } } } } }' -F pr=<N> --jq '.data.repository.pullRequest.reviewThreads.nodes[] | select(.isResolved==false) | .id'
```

Required state for merge:
- `state`: OPEN
- `mergeable`: MERGEABLE
- CI: ✅ pass
- Unresolved threads: none

If any condition is missing, loop on that PR until it is satisfied.

## Rebase Current PR onto Its Target

When the base PR has merged, GitHub may auto-rebase the next PR onto `main`, but it can become conflicting. Manually reconcile it in its worktree:

```bash
cd .worktrees/<current-branch>
git fetch origin <target-base>
git merge origin/<target-base> --no-edit

# Resolve conflicts, preferring @ours for source changes and @theirs for dependency versions
# when both sides have competing edits.

# Verify
cargo test --workspace --locked --quiet
cargo fmt --check
cargo clippy --workspace --locked --quiet

# Commit and push the merge
git add -A
git commit --no-edit
git push origin <current-branch>
```

## Cascade Pattern

When a fix lands on PR#N and higher PRs are still open, cascade the fix upward before moving on:

```bash
# Push fix to PR#N branch
git push origin feat/her-<N>

# For each higher PR (N+1, N+2, ...):
cd .worktrees/feat-her-<N+1>
git fetch origin feat/her-<N>
git merge origin/feat/her-<N> --no-edit

# Resolve conflicts if any (prefer @ours for source changes, @theirs for dep versions)
# Verify tests pass
cargo test --workspace --locked --quiet

# Push the merged branch
git push origin feat/her-<N+1>
```

If conflicts arise in `Cargo.toml` or `Cargo.lock`, prefer the higher PR's version (it has more dependencies). If conflicts arise in source code, resolve manually — the higher PR's changes take precedence.

## Thread Resolution Across Stack

A fix to PR#N may resolve threads on PR#N+1 or higher if the code cascaded. After cascading:

```bash
# Reply in the thread where the feedback was given
gh api repos/{owner}/{repo}/pulls/comments/{comment_id}/replies \
  -f body='Fixed in {commit_sha}. <one-line description>.'

# Resolve the thread
gh api graphql -f query='mutation {
  resolveReviewThread(input: {threadId: "{thread_id}"}) {
    thread { isResolved }
  }
}' --jq '.data.resolveReviewThread.thread.isResolved'
```

Always reply **in the same thread**, never as a top-level comment. Reference the commit SHA where the fix landed on that PR's branch.

## Merging a Stacked PR

Use GitHub's asynchronous merge endpoint for stacked PRs:

```bash
gh api -X PUT 'repos/{owner}/{repo}/pulls/{number}/merge-async' \
  -f merge_method=squash \
  -f expected_head_oid=<head-sha>
```

Poll the result using the returned UUID:

```bash
gh api "repos/{owner}/{repo}/pulls/{number}/merge-async/{uuid}"
```

Wait for `"status":"merged"` before moving to the next PR.

## Anti-Patterns

| Mistake | Reality |
|---------|---------|
| Work on PR#7 while PR#5 is unmerged | Wasted — PR#5 failure blocks it anyway |
| Skip cascade verification | Higher PRs break silently |
| Resolve thread without reply | Loses context for reviewers |
| Merge higher into lower | Inverts the stack; git history breaks |
| Batch all fixes before pushing | Conflicts compound; harder to debug |
| Merge before CI passes | `main` goes red |

## Worktree Layout

Use `.worktrees/<branch-name>` for each PR branch:

```
.worktrees/
  her-25-config-store-scrub/   # PR#4
  her-27-worktree-mgr/         # PR#5
  her-30-pi-rpc/               # PR#6
  her-28-process-abort/        # PR#7
```

Each worktree is independent. Cascade by fetching + merging, not by switching branches in one worktree.

## Final Verification

After the top PR is merged, verify `main` CI:

```bash
gh run list --repo {owner}/{repo} --branch main --limit 1
gh api repos/{owner}/{repo}/commits/main/status --jq '{state}'
```

`main` must show a green CI run. If it fails, the fix loop restarts from the lowest affected PR.

## Post-Merge Cleanup

After the top PR is merged and `main` CI is green, clean up the worktrees and branches — **local and remote** — so no stale layers linger.

### 1. Confirm the stack is fully merged

```bash
gh pr list --repo {owner}/{repo} --state merged --json number,headRefName
gh stack view --short   # No open PRs left in the stack
```

Only clean up when every layer is merged. Never prune branches whose PRs are still open — the work isn't on `main` yet.

### 2. Remove local worktrees

```bash
# From the repo root, not inside a worktree
git worktree remove .worktrees/<branch-1>
git worktree remove .worktrees/<branch-2>
# ...one per layer in the stack
git worktree prune      # Clear stale worktree metadata
```

Verify only the default checkout remains:

```bash
git worktree list
```

### 3. Delete local merged branches

```bash
git branch -d feat/her-<N-1> feat/her-<N-2> ...   # -d refuses if not fully merged
```

### 4. Delete remote branches

```bash
git push origin --delete feat/her-<N-1> feat/her-<N-2> ...
```

Or prune from the stack metadata if `gh-stack` tracks it:

```bash
gh stack sync --prune
```

### 5. Verify clean state

```bash
git worktree list          # Only the default checkout remains
git branch --show-current  # Back on main
git status                 # Clean
```

If a worktree has uncommitted changes you need to keep, commit them to a fresh branch *before* removing the worktree, or it will refuse with a dirty-state error.
