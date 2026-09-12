---
name: codework
description: "Use when the user asks to build, implement, create, or add any feature, application, or non-trivial change. This skill owns the full 8-step delivery flow: brainstorm → research → design → plan → execute → review → git → follow-up. Start here for any work that involves code or a multi-step workflow."
---

# codework — Full Delivery Skill

<SUBAGENT-STOP>
**If your task prompt begins with `[SUBAGENT TASK]`, STOP. Do not run this skill.**
That marker means a parent thread dispatched you to do one specific piece of work.
Do that work and report back.

Also stop if — marker or not — you were dispatched as a subagent to execute a specific task.
The marker is a reliable positive signal; its absence does not prove you are the main thread.

codework is an orchestration flow. Running it inside a subagent spawns nested delegation,
re-derives context the parent already has, and duplicates the parent's work.
</SUBAGENT-STOP>

## When to Use

Invoke `codework` when the user asks to:
- "build this", "implement that", "let's do this feature"
- "I want to create...", "let's add...", "can we build..."
- Any task that involves code, a multi-step workflow, or delivery of a feature

**Do NOT use** for simple one-off questions, file reads, quick edits, or documentation-only tasks.

---

## Step 0 — TRIAGE (You — Main). MANDATORY. DO THIS FIRST.

Never enter the 8-step flow without triaging. Read enough code to know what the change
actually touches, then write out — in your reply to the user, before any delegation:

1. **Scope** — the files and functions the change touches.
2. **Acceptance criteria** — the observable condition that means done. One or two lines.
   ("POST /x returns 15 for initial 12 + load 3" — not "load handling is improved.")
3. **Route** — which lane below, and why.

### Routing table

| Signal | Route |
|---|---|
| Bug with a known symptom; fix is understood after reading the code | **DIRECT** |
| Debugging — cause not yet known | **DEBUG** — consult wiki first, then `systematic-debugging`, fix, capture learnings |
| Trivial change: ≤ ~50 lines, ≤ 2 files, no new API/schema/dependency | **DIRECT** |
| You already have enough context to write the fix now | **DIRECT** |
| New feature, new capability, or unclear requirements | **FULL FLOW** |
| Multi-component, architectural, or breaking change | **FULL FLOW** |

**DIRECT lane:** state scope + acceptance criteria, make the change, add or update one test,
run it, report. No design doc. No plan file. No delegation. At most **one** review pass, and
only if the change is risky. After completion, capture any non-obvious learnings to the wiki. Then stop.

Ambiguity about *requirements* justifies the full flow. Ambiguity about *implementation*
does not — read the code.

If you find yourself in the full flow for something that turned out trivial, say so and
drop to DIRECT. Sunk process is not a reason to continue.

---

## Delegation Rules (apply to every Agent call in this skill)

**Always prefix the prompt with `[SUBAGENT TASK]`.** Every `Agent({ prompt: ... })` call in
this skill — and anywhere else you delegate — starts its prompt with that literal marker:

```javascript
Agent({
  subagent_type: "code-executor",
  prompt: "[SUBAGENT TASK]\n\nImplement ...",
})
```

This is what lets the dispatched agent detect it is a subagent and refuse to re-enter
codework. Skipping the prefix reintroduces nested delegation. Every prompt template below
already includes it — keep it there.

**Never pass `isolation`.** Subagents work in the current directory on the current branch,
same as the main thread. An isolated worktree means the agent cannot see or edit the files
you are working on, and its commits land on a branch you did not ask for. Only use isolation
when the user explicitly asks for parallel isolated work.

**Bound every review prompt.** A reviewer without limits will keep finding things:

> Block only on defects in the lines this change touched. Pre-existing issues, unrelated
> tech debt, and speculative hardening → list as follow-ups, do not block. Return APPROVED
> or at most 3 blockers, each with file:line and a failure scenario.

**Two review rounds maximum.** If round 2 raises new concerns outside the approved scope,
record them as follow-ups and move on. A third round means the scope was wrong — go back
to the user, don't keep reviewing.

**Verify claims yourself.** Run the test suite in the main thread before telling the user
tests pass. Subagent reports are secondhand and have contradicted each other.

**Prefer fewer, larger dispatches.** Each spawn re-reads the codebase cold. Related work
belongs in one agent, not five.

## The 8-Step Flow

Only after Step 0 routes to **FULL FLOW**.

```
┌─────────────────────────────────────────────────────────────┐
│  0. TRIAGE       →  YOU. Scope + acceptance criteria + route │
│     DIRECT / DEBUG → do it now, skip everything below       │
│                        ↓ (only if FULL FLOW)                 │
│  1. BRAINSTORM   →  YOU (main orchestrator)                  │
│     Back-and-forth with user to understand intent           │
│                        ↓                                     │
│  2. RESEARCH     →  delegate to researcher (shared checkout) │
│     Investigate codebase context, patterns, dependencies     │
│     Uses smaller model to save tokens                       │
│                        ↓                                     │
│  3. DESIGN DOC   →  YOU (main)                              │
│     System design / architecture. Present to user. Approve. │
│                        ↓                                     │
│  4. PLAN         →  YOU (main)                               │
│     Break design into implementation steps directly          │
│                        ↓                                     │
│  5. EXECUTE       →  delegate to code-executor               │
│     Implement plan task-by-task                             │
│                        ↓                                     │
│  6. SELF REVIEW  →  delegate to code-reviewer (READ-ONLY)    │
│     Review against design doc and acceptance criteria        │
│     Reports findings → main decides how to act              │
│                        ↓                                     │
│  7. GIT ACTIONS  →  YOU (main)                               │
│     Create PR, add labels, merge if ready                    │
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
2. **Consult the wiki first:** Read `/Users/herujokoutomo/Code/wiki/llm-wiki/index.md` to find relevant prior work, patterns, or decisions that might inform this task.
3. Invoke the `brainstorming` skill:
   ```
   Skill({ name: "brainstorming" })
   ```
4. The brainstorming skill handles the back-and-forth with the user, presents the design, and writes the design doc to `docs/plans/YYYY-MM-DD-<topic>-design.md`.
5. Wait for user approval of the design doc before proceeding.

> **Key principle:** You (main) stay in the loop here. This is a conversation, not a delegation.
> **Wiki integration:** Consult L2 (wiki) before L3 (external sources) to leverage accumulated knowledge.

---

### Step 2 — RESEARCH (Delegate)

**Goal:** Gather deep context about the codebase before planning.

Announce: *"Research phase — delegating to the research agent."*

**Consult the wiki first:** Read `/Users/herujokoutomo/Code/wiki/llm-wiki/index.md` and relevant pages to find prior research, architectural decisions, or similar implementations.

Spawn a researcher subagent:

```javascript
Agent({
  subagent_type: "researcher",
  prompt: "[SUBAGENT TASK]\n\n" +
    "Investigate the codebase for context relevant to this task:\n\n" +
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
    "Return your findings inline.",
  description: "Research: [brief topic from design doc]",
  model: "haiku",
  run_in_background: false,
})
```

> **Why delegate?** Research is read-only exploration. The researcher agent uses a smaller
> model to save tokens when the main model is large. No isolation needed — shared checkout
> gives read access to the design doc and codebase.

---

### Step 3 — DESIGN DOC (You — Main)

**Goal:** System design and architecture — presented to user, approved.

1. Read the design doc saved by brainstorming.
2. Incorporate what you found in Step 2 (research).
3. Synthesize: fill in the system design section with:
   - **Architecture overview** — how components fit together
   - **Data models** — if applicable
   - **API design** — endpoints, contracts
   - **Key decisions** — patterns chosen, trade-offs accepted
4. Present the design doc to the user section by section.
5. Get explicit approval ("Looks good, proceed" or similar) before moving to Step 4.

> If research reveals the design needs revision, loop back — go back to brainstorming for that section.

---

### Step 4 — PLAN (You — Main)

**Goal:** A step-by-step implementation plan from the approved design.

Announce: *"Planning phase — breaking this down into steps."*

You (main) create the implementation plan:

1. Read the approved design doc at `docs/plans/[latest-design-doc].md`.
2. Break the work into bite-sized tasks (each task = one action, 2-5 minutes).
3. Order tasks correctly (dependencies first).
4. For each task: specify target files, what to do, how to test.
5. Flag: risks, out-of-scope items, prerequisites.
6. Save to `docs/plans/YYYY-MM-DD-<topic>-plan.md`.

Each step format:
```markdown
## N. [Task name]
**Files:** ...
**Action:** ...
**Verify:** ...
```

Present the plan to the user. Get confirmation before executing.

> **Why main, not delegate?** This step reads the design doc and research findings just
> created in Steps 1-3. Planning is sequential and depends entirely on local uncommitted
> context. No benefit from parallel execution.

---

### Step 5 — EXECUTE (Delegate)

**Goal:** Implement the plan task by task.

**Execution model:** Always execute implementation tasks, including DIRECT-lane changes, fixes, and retries, with an explicitly selected medium-tier model such as Sonnet, Defenders, or X-Men. Use the provider's configured model ID; never inherit the parent model or silently substitute a small or premium-tier model. If the current session is not medium-tier, hand off execution to a medium-tier implementer. If the harness cannot select one or none is available, report the blocker rather than executing on another tier. Research and review model choices are unchanged.

Announce: *"Execution phase — delegating to the code-executor agent."*

Spawn the code-executor subagent:

```javascript
Agent({
  subagent_type: "code-executor",
  model: "sonnet", // Or the configured medium-tier Defenders / X-Men model ID.
  prompt: "[SUBAGENT TASK]\n\n" +
    "You are the code-executor agent. Execute the implementation plan at:\n\n" +
    "docs/plans/[latest-plan].md\n\n" +
    "Read the plan carefully. Execute each task in order:\n" +
    "1. Follow RED/GREEN phases — write failing tests first, then make them pass\n" +
    "2. Keep changes small and reviewable\n" +
    "3. Run the full test suite after GREEN phase\n" +
    "4. Commit after each meaningful unit of work\n" +
    "5. If a task reveals missing requirements → report to orchestrator before continuing\n\n" +
    "Working rules:\n" +
    "- Stay within plan scope\n" +
    "- Execute the approved plan exactly\n" +
    "- Do not silently fix unrelated issues\n" +
    "- Record blockers and assumptions clearly",
  description: "Execute: [topic from plan]",
  run_in_background: false,
})
```

> **Why delegate?** Execution benefits from a focused agent that can work through the plan
> systematically. The code-executor operates in shared checkout (no isolation) so it sees and edits
> the current working tree.

---

### Step 6 — SELF REVIEW (Delegate, READ-ONLY)

**Goal:** Review the implementation against the design doc and acceptance criteria.

Announce: *"Review phase — delegating to the code-reviewer agent."*

Spawn a code-reviewer subagent:

```javascript
Agent({
  subagent_type: "code-reviewer",
  prompt: "[SUBAGENT TASK]\n\n" +
    "You are the code-reviewer agent. Review the implementation against the design doc.\n\n" +
    "⚠️  YOU ARE READ-ONLY. Do NOT edit, create, or delete any files.\n" +
    "Do not attempt fixes. Report findings only.\n\n" +
    "Block only on defects in the lines this change touched. Pre-existing issues and\n" +
    "speculative hardening → list as follow-ups, do not block. Return APPROVED or at\n" +
    "most 3 blockers, each with file:line and a concrete failure scenario.\n\n" +
    "1. Read: docs/plans/[latest-design-doc].md\n" +
    "2. Read: docs/plans/[latest-plan].md\n" +
    "3. Review the changed files — check:\n" +
    "   - Does the code match the design doc?\n" +
    "   - Are all acceptance criteria met?\n" +
    "   - Are there failing tests?\n" +
    "   - Any security concerns, performance issues, or code quality problems?\n" +
    "4. Report findings: APPROVED / NEEDS-FIX\n" +
    "5. If NEEDS-FIX: list specific changes required with file:line\n\n" +
    "Return your review report inline.",
  description: "Code Review: [topic]",
  run_in_background: false,
})
```

> **Why read-only?** The reviewer observes the dirty working tree from Step 5. If it tries
> to fix what it finds, two agents write the same checkout without coordination — the
> hkdev/backend failure mode. The reviewer reports; the orchestrator decides.

#### After Review: Triage Loop-Back

If the reviewer returns APPROVED → proceed to Step 7.

If NEEDS-FIX, you (main) triage the findings:

| Finding severity | Action |
|---|---|
| Trivial fix (≤ ~5 lines, clear scope) | **You fix directly in main.** No re-delegation. Then re-run Step 6. |
| Non-trivial fix (multi-file, needs design thought) | **Loop back to Step 5** (code-executor) with the reviewer's specific fix instructions. |
| Blocked / unclear | **Escalate to user.** |

**Two review rounds maximum.** If round 2 raises new concerns outside the approved scope,
record them as follow-ups and move on. A third round means the scope was wrong — go back
to the user.

> **Verify claims yourself.** Run the test suite in the main thread before telling the user
> tests pass. Subagent reports are secondhand.

---

### Step 7 — GIT ACTIONS (You — Main)

**Goal:** Finalize and manage the PR.

Announce: *"Git actions phase — creating the pull request."*

You (main) handle the PR workflow:

1. Create or update the pull request with a clear title and description.
2. Add labels if applicable.
3. Link to the related issue.
4. If all checks pass and review approved → merge the PR.
5. If blocked → report what's blocking and to whom.

> **Why main, not delegate?** PR creation and merging operate on the current branch state.
> Delegating to an agent that starts from committed state cannot see the uncommitted changes
> from Steps 1-6. The `finishing-a-development-branch` skill is designed for main-thread use.

---

### Step 8 — FOLLOW-UP & RETROSPECTIVE (You — Main)

**Goal:** Present results to the user, wrap up, and capture learnings.

1. Summarize what was done:
   - What was built
   - PR URL (if applicable)
   - Any trade-offs or limitations noted
   - Follow-up items or known issues
2. Ask if the user wants any refinements or has questions.
3. Mark the task complete in your notes.
4. If the user has follow-up requests → loop back to Step 1 or handle directly.
5. **Retrospective & Wiki Update:** Reflect on the session. Identify:
   - Non-obvious patterns or conventions discovered
   - Failure modes, bugs, or delegation mistakes (like the worktree incident)
   - Architectural decisions and their rationale
   - Debugging breakthroughs or dead ends
   
   Write these learnings to the wiki (`/Users/herujokoutomo/Code/wiki/llm-wiki/`).
   - Create or update relevant entity/concept pages.
   - Append an entry to `log.md`.
   - Update `index.md` if new pages were added.
   
   > **Why?** The wiki is the compounding memory. If a lesson isn't written down, the next
   > session (or the next agent) will re-discover it the hard way. Consult wiki at the start,
   > write wiki at the end.

---

## When to Loop Back

| Situation | Action |
|-----------|--------|
| Review reveals design gap | Loop to Step 1 (brainstorm) for that section |
| Review finds non-trivial issues | Loop to Step 5 (execute) with specific fix instructions |
| Review finds trivial issues (≤5 lines) | Fix directly in main, then re-run Step 6 |
| User changes requirements mid-flow | Loop to Step 1 (brainstorm) — start over for affected parts |
| User says "just fix this one thing" during a phase | Handle directly, don't restart the flow |
| Review round 3 needed | Scope was wrong — return to user |

## Summary Cheat Sheet

| Step | Who | Skill / Agent | Output |
|------|-----|---------------|--------|
| 0. Triage | **main** | — | Scope + acceptance criteria + route |
| 1. Brainstorm | **main** | `brainstorming` skill (consult wiki first) | Design doc in `docs/plans/` |
| 2. Research | delegate | `researcher` subagent (shared checkout, model: haiku, consult wiki first) | Research findings |
| 3. Design Doc | **main** | — | Approved system design |
| 4. Plan | **main** | — | Implementation plan in `docs/plans/` |
| 5. Execute | delegate | `code-executor` subagent (shared checkout) | Code, commits |
| 6. Self Review | delegate | `code-reviewer` subagent (READ-ONLY) | Review report |
| 7. Git Actions | **main** | — | PR created/merged |
| 8. Follow-up & Retrospective | **main** | — | Summary to user + wiki learnings |
