# PR Maintainer Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a reusable `pr-maintainer` command document and matching worker agent that guide an agent through PR review triage, delegated feedback handling, per-item plan approval, local commits, manual push confirmation, and final merge-readiness reporting.

**Architecture:** The implementation is documentation-only. The command file defines a universal workflow that relies on local `gh` for PR interaction and optional sub-agent delegation for per-thread handling. A dedicated worker agent in `agents/` standardizes per-thread classification and requires plan-first behavior before any valid-change edits are allowed.

**Tech Stack:** Markdown, GitHub CLI (`gh`), git, local agent definitions

---

### Task 1: Create planning artifacts

**Files:**
- Create: `docs/plans/2026-04-03-pr-maintainer-design.md`
- Create: `docs/plans/2026-04-03-pr-maintainer.md`

**Step 1: Write the design document**

Document the approved workflow, portability constraints, and guardrails.

**Step 2: Save the implementation plan**

Record the concrete file to modify and the verification step.

**Step 3: Review both files**

Confirm the design and plan match the approved direction.

### Task 2: Write the command specification

**Files:**
- Modify: `commands/pr-maintainer.md`

**Step 1: Add command frontmatter**

Create a `name` and `description` matching the command purpose.

**Step 2: Define the execution workflow**

Describe startup checks, `gh` installation guidance, PR inspection, feedback classification, delegated handling, per-item plan approval, commit policy, manual push gate, thread reply/resolve flow, and merge-readiness output.

**Step 3: Add portability guidance**

Include generic terminology for sub-agents and a sequential fallback for environments without delegation support.

### Task 3: Add the worker agent

**Files:**
- Create: `agents/pr-feedback-worker.md`

**Step 1: Add agent frontmatter**

Define the reusable worker agent name, description, model, and color in the same style as existing `agents/*.md` files.

**Step 2: Define single-thread responsibilities**

Specify classification rules, plan-first behavior for `valid-change`, reply drafting behavior for `invalid` and `valid-no-change`, and blocked handling.

**Step 3: Add hard guardrails**

State that the worker must not edit files, commit, push, or resolve threads, and must always report `Edits Made: none`.

### Task 4: Verify the output

**Files:**
- Test: `commands/pr-maintainer.md`
- Test: `agents/pr-feedback-worker.md`
- Test: `docs/plans/2026-04-03-pr-maintainer-design.md`
- Test: `docs/plans/2026-04-03-pr-maintainer.md`

**Step 1: Read the generated files**

Run:

```bash
sed -n '1,260p' commands/pr-maintainer.md
sed -n '1,220p' agents/pr-feedback-worker.md
sed -n '1,220p' docs/plans/2026-04-03-pr-maintainer-design.md
sed -n '1,260p' docs/plans/2026-04-03-pr-maintainer.md
```

Expected: all files exist, are readable, and reflect the approved workflow.

**Step 2: Commit if requested**

```bash
git add commands/pr-maintainer.md agents/pr-feedback-worker.md docs/plans/2026-04-03-pr-maintainer-design.md docs/plans/2026-04-03-pr-maintainer.md
git commit -m "docs: add pr maintainer workflow"
```

Expected: a clean documentation commit, only if the user wants a commit in this session.
