---
name: stacko
description: "Use when the user wants to work on multiple tasks in parallel using GitHub stacked PRs, asks to 'stack tasks', 'do the next N tasks', or wants to batch several issues/tickets into a layered PR stack with isolated worktrees."
---

# Stacko — Stacked PR Task Runner

Batch multiple tasks into a GitHub stacked PR chain. Each task gets its own branch, worktree, and PR layer. Analyze dependencies first, present the plan, execute only on human ACK.

## Prerequisites

```bash
gh stack --help    # Must work — install with: gh extension install github/gh-stack
gh auth status     # Must pass
```

If either fails, stop and surface setup instructions. Do NOT proceed.

## When to Use

- "stacko", "stack the next tasks", "do 4 tasks as stacked PRs"
- "work on these tickets in parallel with stacked PRs"
- User points at a backlog and says "let's knock out the next batch"

Do NOT use for a single task — use `codework` or `create-pr` directly.

## Defaults

| Setting | Default | Override |
|---|---|---|
| Max tasks per stack | **4** | User specifies a different number |
| Worktree location | `.worktrees/<branch-name>` | Per project CLAUDE.md |
| PR state on create | **draft** | User says "open" or "ready" |
| Branch naming | `feat/<issue-id>-<slug>` | User specifies |

## The Flow

```
┌──────────────────────────────────────────────────────┐
│  1. ANALYZE   →  Fetch not-done tasks, build DAG     │
│  2. PLAN      →  Present stack plan to user          │
│  3. ACK       →  WAIT for explicit human approval    │
│  4. SETUP     →  Create worktrees, init gh-stack     │
│  5. EXECUTE   →  Implement each task (bottom-up)     │
│  6. SUBMIT    →  gh stack submit → create PR stack   │
│  7. REPORT    →  Summary with PR links               │
└──────────────────────────────────────────────────────┘
```

**HARD GATE:** Never proceed past step 2 without explicit user ACK ("yes", "go", "proceed", "approved"). Presenting the plan is not approval.

---

## Step 1 — ANALYZE

### 1a. Fetch not-done tasks

Query the project's task tracker for open/not-done items. Priority order:

1. **Linear** — if `LINEAR_*_WORKSPACE_KEY` env var exists, query via GraphQL
2. **GitHub Issues** — `gh issue list --state open --label ...`
3. **Ask user** — if no tracker is configured

For each task, collect: **identifier, title, description, state, estimate, dependencies**.

### 1b. Build dependency DAG

Read each task's description for:
- Explicit dependency references (other issue IDs, phase numbers)
- File/module overlap (same files = serial, different files = parallel candidates)
- Phase ordering (Phase N depends on Phase N-1)

Classify every pair of tasks:

| Relationship | Rule |
|---|---|
| **Serial** | Task B explicitly depends on Task A's output, or they modify the same files |
| **Parallel** | Tasks touch different files/modules AND neither depends on the other's output |
| **False dependency** | Task B is stacked above A in the PR chain but doesn't actually need A — mark it, accept the stack ordering cost |

### 1c. Select tasks for this stack

From the DAG, pick up to **max tasks** (default 4) starting from the highest-priority not-done items that form a valid linear chain. Prefer:

1. Tasks with no unmet dependencies (ready to start now)
2. Tasks that unlock the most downstream work
3. Tasks within the same phase (minimize cross-phase stacks)

If fewer than max tasks are ready, take what's available. Do NOT pad with tasks that have unmet dependencies.

---

## Step 2 — PLAN

Present to the user in this exact format:

```markdown
## Stacko Plan: <N> tasks → stacked PRs

**Stack order (bottom → top):**

| # | Issue | Title | Parallel? | Worktree |
|---|---|---|---|---|
| 1 | HER-25 | Config + store + scrub | — (foundation) | `.worktrees/her-25-config-store` |
| 2 | HER-27 | Worktree manager | ✅ could parallel with HER-36 | `.worktrees/her-27-worktree-mgr` |
| 3 | HER-30 | Pi RPC adapter | Serial (needs HER-27) | `.worktrees/her-30-pi-rpc` |
| 4 | HER-28 | Process-group abort | ✅ could parallel with HER-30 | `.worktrees/her-28-process-abort` |

**Dependency chain:**
```
main ← HER-25 ← HER-27 ← HER-30 ← HER-28
```

**Parallelism notes:**
- HER-28 and HER-30 are logically independent (both need HER-27 only)
  but must be ordered in the stack. HER-30 goes first (HER-29 depends on it).

**Total estimate:** ~6h across 4 tasks

**Proceed?** Reply "yes" to start, or adjust (e.g. "swap HER-28 for HER-36").
```

### Parallelism analysis rules

When deciding order within a stack for tasks that COULD be parallel:
- Put the task that unlocks more downstream work lower in the stack
- Put the riskier/harder task lower (so it's reviewed and merged first)
- If truly independent, note it — the user may want to split into two stacks

---

## Step 3 — ACK

**WAIT.** Do not create branches, worktrees, or touch any code until the user explicitly approves.

Acceptable ACKs: "yes", "go", "proceed", "approved", "looks good", "do it"
NOT ACKs: silence, questions about the plan, "what about X?", modifications

If the user modifies the plan (swaps tasks, changes order, adjusts count), re-present the updated plan and wait for ACK again.

---

## Step 4 — SETUP

After ACK:

### 4a. Ensure clean baseline

```bash
git status              # Must be clean
git branch --show-current  # Must be main (or agreed trunk)
```

### 4b. Create worktrees

For each task in the stack (bottom to top):

```bash
# Task 1 (bottom of stack) — based on main
git worktree add .worktrees/<branch-name> -b feat/<issue-id>-<slug> main

# Task 2 — based on Task 1's branch
git worktree add .worktrees/<branch-name> -b feat/<issue-id>-<slug> feat/<prev-issue-id>-<slug>

# Task 3 — based on Task 2's branch
# ...and so on
```

### 4c. Initialize gh-stack

From the repo root (on main):

```bash
gh stack init feat/<issue-1>-<slug> feat/<issue-2>-<slug> feat/<issue-3>-<slug> feat/<issue-4>-<slug>
```

This creates the stack tracking metadata. Existing branches are adopted automatically.

### 4d. Verify worktrees

```bash
git worktree list       # Confirm all created
gh stack view --short   # Confirm stack order
```

---

## Step 5 — EXECUTE

**Execution model:** Always execute implementation tasks, fixes, and retries with an explicitly selected medium-tier model such as Sonnet, Defenders, or X-Men. Use the provider's configured model ID; never inherit the parent model or silently substitute a small or premium-tier model. If the current session is not medium-tier, hand off execution to a medium-tier implementer. If the harness cannot select one or none is available, report the blocker rather than executing on another tier. Research and review model choices are unchanged.

Work **bottom-up** through the stack (Task 1 first, then Task 2, etc.):

For each task:

1. **Enter the worktree:**
   ```bash
   cd .worktrees/<branch-name>
   ```

2. **Implement the task** — follow the task description's scope exactly.
   - Read the issue/ticket description for acceptance criteria
   - Consult the project plan doc if referenced
   - Run tests after implementation
   - Commit with a descriptive message referencing the issue ID

3. **Verify:**
   ```bash
   cargo test --workspace   # or project-appropriate test command
   cargo fmt --check        # or project formatter
   cargo clippy --workspace # or project linter
   ```

4. **Stage and commit via gh-stack add (for the first task, it's already in the stack from init):**
   ```bash
   # For tasks after the first, if you need to add commits:
   gh stack add -Am "feat(<scope>): <description> (<issue-id>)"
   ```

5. **Move to next task:**
   ```bash
   cd ../..  # back to repo root
   cd .worktrees/<next-branch>
   ```

### Execution rules

- **One commit per task** — keep the diff clean per stack layer
- **No cross-task changes** — Task N must not modify files outside its scope
- **If a task reveals a blocker** — stop, report to user, do NOT skip or work around
- **If tests fail** — fix before moving to the next task
- **Respect the worktree boundary** — never edit files in another task's worktree

---

## Step 6 — SUBMIT

After all tasks are implemented:

```bash
cd /path/to/repo/root    # Must be at repo root, not in a worktree
gh stack submit --auto   # Push all branches and create PR stack
```

The `--auto` flag uses auto-generated PR titles. For custom titles, omit `--auto` to open the interactive editor.

For draft PRs (default), each PR is created as draft. The user can mark them ready individually or the whole stack at once.

---

## Step 7 — REPORT

Present the final summary:

```markdown
## Stacko Complete ✅

**Stack:** <N> tasks → <N> stacked PRs

| Layer | PR | Issue | Title | Status |
|---|---|---|---|---|
| 1 (base) | #4 | HER-25 | Config + store | Draft, CI pending |
| 2 | #5 | HER-27 | Worktree manager | Draft, CI pending |
| 3 | #6 | HER-30 | Pi RPC adapter | Draft, CI pending |
| 4 (top) | #7 | HER-28 | Process abort | Draft, CI pending |

**Stack URL:** https://github.com/<owner>/<repo>/stacks/<N>

**Next steps:**
- Review each layer independently
- Merge the bottom layer → upper layers auto-rebase
- Or merge the whole stack in one click when all layers are approved
```

---

## Post-Merge Cleanup

Once the whole stack is merged, clean up **local** and **remote** worktrees and branches. Run from the repo root (not inside a worktree).

### 1. Confirm the stack is fully merged

```bash
gh pr list --state merged --json number,headRefName
gh stack view --short   # No open PRs left in the stack
```

Only clean up when every layer is merged. Never prune a stack with open PRs — the branches still carry unmerged work.

### 2. Remove local worktrees

```bash
# Remove each stack worktree (force only if it has uncommitted leftovers you accept discarding)
git worktree remove .worktrees/<branch-1>
git worktree remove .worktrees/<branch-2>
# ...
git worktree prune   # Clean up stale worktree metadata
```

Verify all are gone:

```bash
git worktree list
```

### 3. Delete local merged branches

```bash
git branch -d feat/<branch-1> feat/<branch-2> ...   # -d refuses if not fully merged
```

### 4. Delete remote branches

```bash
git push origin --delete feat/<branch-1> feat/<branch-2> ...
```

Or if `gh-stack` is tracking them, prune from the stack metadata too:

```bash
gh stack sync --prune
```

### 5. Verify clean state

```bash
git worktree list          # Only the default checkout remains
git branch --show-current  # Back on main (or agreed trunk)
git status                 # Clean
```

---

## Adjustments the User Can Make

| User says | Effect |
|---|---|
| "do 6 tasks" | Override max to 6 |
| "swap HER-28 for HER-36" | Replace task in the plan |
| "skip HER-25, start from HER-27" | Change the base of the stack |
| "two stacks of 2" | Split into two independent stacks |
| "open, not draft" | Create PRs as ready for review |
| "use branch name X" | Override auto-generated branch name |

---

## Common Mistakes

**Creating worktrees before ACK** — the plan might change. Wait for approval.

**Stacking tasks with unmet dependencies** — if Task 2 needs something from a task NOT in the stack, it will fail to compile/test. Only stack tasks whose dependencies are either already merged or earlier in the same stack.

**Editing across worktrees** — each worktree is isolated. A change in one worktree is invisible to another. If tasks share code, the lower task must commit it first.

**Forgetting gh stack init** — without it, `gh stack submit` won't know the branch ordering. Run it right after creating worktrees.

**Committing to the wrong worktree** — always `cd` into the correct worktree before implementing. Verify with `git branch --show-current`.

**Merging out of order** — stacked PRs must merge bottom-up. Merging a middle layer breaks the chain. GitHub handles this automatically when merging the whole stack.

---

## Integration

**Pairs with:**
- `codework` — for design/research on complex individual tasks
- `loop-pr-maintainer` — to maintain the stack's PRs after creation
- `create-pr` — for single-task PRs (not stacked)

**Called by:**
- User directly: "stacko", "stack the next tasks"
