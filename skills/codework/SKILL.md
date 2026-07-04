---
name: codework
description: "Use when the user asks to build, implement, create, or add any feature, application, or non-trivial change. This skill owns the full 8-step delivery flow: brainstorm → research → design → plan → execute → review → git → follow-up. Start here for any work that involves code or a multi-step workflow."
---

# codework — Full Delivery Skill

## When to Use

Invoke `codework` when the user asks to:
- "build this", "implement that", "let's do this feature"
- "I want to create...", "let's add...", "can we build..."
- Any task that involves code, a multi-step workflow, or delivery of a feature

**Do NOT use** for simple one-off questions, file reads, quick edits, or documentation-only tasks.

## The 8-Step Flow

```
┌─────────────────────────────────────────────────────────────┐
│  1. BRAINSTORM   →  YOU (main orchestrator)                  │
│     Back-and-forth with user to understand intent           │
│                        ↓                                     │
│  2. RESEARCH     →  delegate to researcher                   │
│     Investigate codebase context, patterns, dependencies     │
│                        ↓                                     │
│  3. DESIGN DOC   →  YOU (main)                              │
│     System design / architecture. Present to user. Approve. │
│                        ↓                                     │
│  4. PLAN         →  delegate to plan agent                  │
│     Step-by-step implementation plan from approved design   │
│                        ↓                                     │
│  5. EXECUTE      →  delegate to coder                        │
│     Implement plan task-by-task                             │
│                        ↓                                     │
│  6. SELF REVIEW  →  delegate to qa                           │
│     QA review against design doc and acceptance criteria     │
│                        ↓                                     │
│  7. GIT ACTIONS  →  delegate to pr_monkey                   │
│     PR, labels, description, merge if ready                  │
│                        ↓                                     │
│  8. FOLLOW-UP    →  YOU (main)                              │
│     Present results, summarize what was done                │
└─────────────────────────────────────────────────────────────┘
```

## Step-by-Step Instructions

---

### Step 1 — BRAINSTORM (You — Main)

**Goal:** Understand what the user wants to build and why.

1. Announce: *"Starting the codework flow. Let's begin with understanding what we're building."*
2. Invoke the `brainstorming` skill:
   ```
   Skill({ name: "brainstorming" })
   ```
3. The brainstorming skill handles the back-and-forth with the user, presents the design, and writes the design doc to `docs/plans/YYYY-MM-DD-<topic>-design.md`.
4. Wait for user approval of the design doc before proceeding.

> **Key principle:** You (main) stay in the loop here. This is a conversation, not a delegation.

---

### Step 2 — RESEARCH (Delegate)

**Goal:** Gather deep context about the codebase before planning.

Announce: *"Research phase — delegating to the research agent."*

Spawn a researcher subagent:

```javascript
Agent({
  subagent_type: "researcher",
  prompt: "Investigate the codebase for context relevant to this task:\n\n" +
    "Topic: [from brainstorming/design doc]\n\n" +
    "Your job:\n" +
    "1. Read the design doc at docs/plans/[latest].md\n" +
    "2. Explore the relevant parts of the codebase (paths mentioned in the design)\n" +
    "3. Identify: existing patterns, conventions, dependencies, risks\n" +
    "4. Produce a research report with:\n" +
    "   - summary of what you found\n" +
    "   - assumptions (confirmed / unverified / contradicted)\n" +
    "   - risks and trade-offs\n" +
    "   - open questions for the design owner\n\n" +
    "Save findings to .draft/research-[date].md if wiki is configured, otherwise return inline.",
  description: "Research: [brief topic from design doc]",
  run_in_background: false,
})
```

---

### Step 3 — DESIGN DOC (You — Main)

**Goal:** System design and architecture — presented to user, approved.

1. Read the design doc saved by brainstorming.
2. Read the research findings from Step 2.
3. Synthesize: fill in the system design section with:
   - **Architecture overview** — how components fit together
   - **Data models** — if applicable
   - **API design** — endpoints, contracts
   - **Key decisions** — patterns chosen, trade-offs accepted
4. Present the design doc to the user section by section.
5. Get explicit approval ("Looks good, proceed" or similar) before moving to Step 4.

> If research reveals the design needs revision, loop back — go back to brainstorming for that section.

---

### Step 4 — PLAN (Delegate)

**Goal:** A step-by-step implementation plan from the approved design.

Announce: *"Planning phase — delegating to the plan agent."*

Spawn a plan subagent:

```javascript
Agent({
  subagent_type: "plan",
  prompt: "Create a step-by-step implementation plan based on this design doc:\n\n" +
    "Read: docs/plans/[latest-design-doc].md\n" +
    "Read: docs/plans/YYYY-MM-DD-<topic>-plan.md (if it exists)\n\n" +
    "Your job:\n" +
    "1. Read the approved design doc\n" +
    "2. Read the research findings from .draft/research-[date].md\n" +
    "3. Break the work into bite-sized tasks (each task = one action, 2-5 minutes)\n" +
    "4. Order tasks correctly (dependencies first)\n" +
    "5. For each task: specify target files, what to do, how to test\n" +
    "6. Flag: risks, out-of-scope items, prerequisites\n\n" +
    "Save to: docs/plans/YYYY-MM-DD-<topic>-plan.md\n\n" +
    "Each step format:\n" +
    "## N. [Task name]\n" +
    "**Files:** ...\n" +
    "**Action:** ...\n" +
    "**Verify:** ...\n",
  description: "Plan: [topic from design doc]",
  run_in_background: false,
})
```

After the plan agent completes, present the plan to the user. Get confirmation before executing.

---

### Step 5 — EXECUTE (Delegate)

**Goal:** Implement the plan task by task.

Announce: *"Execution phase — delegating to the coder agent."*

Spawn the coder subagent:

```javascript
Agent({
  subagent_type: "coder",
  prompt: "You are the coder agent. Execute the implementation plan at:\n\n" +
    "docs/plans/[latest-plan].md\n\n" +
    "Read the plan carefully. Execute each task in order:\n" +
    "1. Follow RED/GREEN phases — write failing tests first, then make them pass\n" +
    "2. Keep changes small and reviewable\n" +
    "3. Run the full test suite after GREEN phase\n" +
    "4. Commit after each meaningful unit of work\n" +
    "5. If a task reveals missing requirements → report to orchestrator before continuing\n" +
    "6. After all tasks: open or update the PR tied to the issue\n\n" +
    "Working rules:\n" +
    "- Stay within plan scope\n" +
    "- Execute the approved plan exactly\n" +
    "- Do not silently fix unrelated issues\n" +
    "- Record blockers and assumptions clearly",
  description: "Execute: [topic from plan]",
  run_in_background: false,
})
```

---

### Step 6 — SELF REVIEW (Delegate)

**Goal:** QA review against the design doc and acceptance criteria.

Announce: *"Review phase — delegating to the QA agent."*

Spawn a QA subagent:

```javascript
Agent({
  subagent_type: "qa",
  prompt: "You are the QA agent. Review the implementation against the design doc.\n\n" +
    "1. Read: docs/plans/[latest-design-doc].md\n" +
    "2. Read: docs/plans/[latest-plan].md\n" +
    "3. Review the changed files — check:\n" +
    "   - Does the code match the design doc?\n" +
    "   - Are all acceptance criteria met?\n" +
    "   - Are there failing tests?\n" +
    "   - Any security concerns, performance issues, or code quality problems?\n" +
    "4. Report findings: pass / needs-fix / blocked\n" +
    "5. If needs-fix: list specific changes required\n\n" +
    "Return your review report inline.",
  description: "QA Review: [topic]",
  run_in_background: false,
})
```

If QA reports issues → loop back to Step 5 (execute) with specific fix instructions.

---

### Step 7 — GIT ACTIONS (Delegate)

**Goal:** Finalize and manage the PR.

Announce: *"Git actions phase — delegating to the PR monkey."*

Spawn the pr_monkey subagent:

```javascript
Agent({
  subagent_type: "pr_monkey",
  prompt: "You are the PR monkey. Finalize the pull request.\n\n" +
    "1. Ensure the PR has a clear title and description\n" +
    "2. Add labels if applicable\n" +
    "3. Link to the related issue\n" +
    "4. If all checks pass and QA approved → merge the PR\n" +
    "5. If blocked → report what's blocking and to whom\n\n" +
    "Return the PR URL and a summary of actions taken.",
  description: "PR: [topic]",
  run_in_background: false,
})
```

---

### Step 8 — FOLLOW-UP (You — Main)

**Goal:** Present results to the user and wrap up.

1. Summarize what was done:
   - What was built
   - PR URL (if applicable)
   - Any trade-offs or limitations noted
   - Follow-up items or known issues
2. Ask if the user wants any refinements or has questions.
3. Mark the task complete in your notes.
4. If the user has follow-up requests → loop back to Step 1 or handle directly.

---

## When to Loop Back

| Situation | Action |
|-----------|--------|
| Research reveals design gap | Loop to Step 1 (brainstorm) for that section |
| QA finds issues | Loop to Step 5 (execute) with specific fixes |
| User changes requirements mid-flow | Loop to Step 1 (brainstorm) — start over for affected parts |
| User says "just fix this one thing" during a phase | Handle directly, don't restart the flow |

## Summary Cheat Sheet

| Step | Who | Skill / Agent | Output |
|------|-----|---------------|--------|
| 1. Brainstorm | **main** | `brainstorming` skill | Design doc in `docs/plans/` |
| 2. Research | delegate | `researcher` subagent | Research findings |
| 3. Design Doc | **main** | — | Approved system design |
| 4. Plan | delegate | `plan` subagent | Implementation plan in `docs/plans/` |
| 5. Execute | delegate | `coder` subagent | Code, commits, PR |
| 6. Self Review | delegate | `qa` subagent | QA report |
| 7. Git Actions | delegate | `pr_monkey` subagent | Merged PR |
| 8. Follow-up | **main** | — | Summary to user |
