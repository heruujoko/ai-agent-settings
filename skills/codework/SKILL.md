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

**Do NOT use** for simple one-off questions, file reads, or documentation/policy-only tasks.
Small implementation changes still use this skill's short delegated path.

**Ownership:** main plans, initiates, dispatches, decides, reviews, and verifies. Subagents
(or delegated external targets) write implementation code and tests, including small fixes
and review corrections. Main may write documentation/policy; coding in main requires the
user's explicit task override.

---

## Before Step 0 — Understand the task (You — Main)

Before routing, planning, or delegation, restate the user's goal and problem in your own
words, then establish a working task contract with:

- **Expected output and boundaries:** what will be delivered and what is out of scope.
- **Acceptance criteria:** observable outcomes that demonstrate the goal is met.
- **Definition of done:** applicable checks, review, delivery stopping point, and a
  verification method and expected evidence for each acceptance criterion.
- **Evidence, assumptions, and open questions:** distinguish confirmed facts from inference.

Scale the contract to the task: a brief inline statement for a small change; record it in
the design or plan for larger work. Do not mistake silence for approval. When intent is
clear, state the understanding and proceed; when a material uncertainty remains, resolve
it before decisions that depend on it.

When understanding is incomplete, identify the uncertainty and investigate proportionately:
read the current codebase and documentation, consult the wiki, search relevant nearby or
related local projects, and research external facts when useful. Distinguish evidence from
assumptions. Ask the user as a last resort when available evidence cannot establish their
intent or a consequential choice; explain the evidence and ask a focused question. For an
immaterial uncertainty, state a reasonable assumption and proceed. Research cannot substitute
for the user's decision between materially different outcomes.

Treat the contract as provisional as evidence emerges. Update it when findings change the
understanding, surface material changes in scope or expected outcome to the user, and carry
the current contract into the plan, handoff, review, and final report.

## Step 0 — TRIAGE (You — Main). MANDATORY.

Never enter the 8-step flow without triaging. Read enough code to know what the change
actually touches, then write out — in your reply to the user, before any delegation:

1. **Scope** — the files and functions the change touches.
2. **Acceptance criteria** — the observable conditions in the task contract that mean done.
   ("POST /x returns 15 for initial 12 + load 3" — not "load handling is improved.")
3. **Route** — which lane below, and why.

### Routing table

| Signal | Route |
|---|---|
| Lightweight mechanical subtask (curl, API/data fetch, git query/housekeeping) | **OPS DELEGATE** (`--role ops`) |
| Bug with a known symptom; fix is understood after reading the code | **SHORT DELEGATED** |
| Debugging — cause not yet known | **DEBUG** — consult wiki first, then `systematic-debugging`; delegate code/test edits |
| Trivial change: ≤ ~50 lines, ≤ 2 files, no new API/schema/dependency | **SHORT DELEGATED** |
| You already have enough context to specify the fix now | **SHORT DELEGATED** |
| New feature, new capability, or unclear requirements | **FULL FLOW** |
| Multi-component, architectural, or breaking change | **FULL FLOW** |

**SHORT DELEGATED lane:** main states scope, acceptance criteria, and a short inline plan;
dispatch one `implementer` via the **Unified Delegation Protocol** below (cross-harness
`agent-stack-delegate` first, native harness agent fallback if unavailable/failed).
Main reviews the exact diff and reruns the check before reporting. No design doc, plan
file, or full 8-step ceremony. Report each criterion as passed, failed, or unverified
with evidence or reason, and disclose unmet definition-of-done checks. Then stop.
If the work ends in a PR, the **Local Verification Evidence** gate still applies.

**NEVER take the short path without a written plan first ("no shortpath without
planning").** The SHORT lane is a shortcut for delegation ceremony, not for design. Before
dispatching anything, main produces a written plan — a scoped inline plan for genuinely
small changes, a full design doc + implementation plan under `docs/plans/` for anything
multi-step — and the plan must survive grilling before execution:

1. **Plan first, always.** Write down scope (files/functions), acceptance criteria with
   verification methods, route, and ordered steps with `Files / Action / Verify` per step.
   If the change is more than a one-file mechanical edit, follow the `brainstorming`
   checklist (context → clarifying questions → 2–3 approaches with trade-offs → design
   doc approved by the user → `writing-plans`) instead of an inline plan.
2. **Grill the plan before execution.** Attack it like a hostile reviewer before a
   single edit: the "mattpocock grill" — for every step demand the concrete file, the
   exact edit, the command that verifies it, and the failure scenario if it's wrong.
   Kill every step that cannot answer "what breaks if this is skipped?" Drop steps that
   cannot name their verification. Question every assumption the plan rests on; replace
   [INFERENCE] with evidence or mark the step blocked. The plan that survives is the one
   that gets dispatched — if the plan cannot survive the grill, the work goes back to
   brainstorming, never to improvisation at the keyboard.
3. **Do not re-route to skip planning.** Discovering mid-flight that the task is bigger
   than planned does not authorize skipping the gate; stop, plan the rest, grill it, then
   continue. The only exception is an explicit user instruction to proceed unplanned.

Ambiguity about *requirements* justifies the full flow. Ambiguity about *implementation*
does not — read the code.

If you find yourself in the full flow for something that turned out trivial, say so and
drop to SHORT DELEGATED. Reduce ceremony, not delegation; do not take over coding in main.

---

## Unified Delegation Protocol (Delegation-First + Native Fallback)

Every delegated step in `codework` follows this exact order:

### 1. Role-to-Step Matrix

| Role | `codework` Steps | Purpose |
|---|---|---|
| `planner` | Step 3–4 (optional when main isn't already the planner model) | Architecture, design doc draft, implementation plan (read-only) |
| `implementer` | Step 0 (`SHORT DELEGATED`), Step 5 (`EXECUTE`), Step 6 review fixes | Code + tests in shared checkout |
| `reviewer` | Step 6 (`SELF REVIEW`) | Read-only diff review pass; main still re-runs tests and owns approval |
| `ops` | Any step (lightweight subtasks) | Curl, data fetch, git queries/housekeeping, quick probes |
| `researcher` | Step 2 (`RESEARCH`) | Read-only codebase investigation (falls back to `ops` or native `researcher`) |

For bounded, scripted verification or operations with explicit steps and expected results,
prefer a capable configured lightweight target when available, using the `delegate` skill's
selection and risk guidance. Main retains the acceptance decision and evaluates returned
evidence; unexpected results return to main for judgment rather than improvised execution.
Low reasoning complexity does not imply low operational risk or justify broader permissions.

### 2. Primary Path — `agent-stack-delegate` (`jev` Routing)

0. **Single-harness machine fast-path:** If this machine only has the current orchestrator harness installed (no other harness binaries present and no multi-model `delegation.json` configured for the role), skip `agent-stack-delegate` and go straight to **Section 4 (Native Harness Agent Fallback)**. Re-enable cross-harness routing once the user installs or informs you of another harness and updates `delegation.json`.
1. Capture `git branch --show-current` and `git rev-parse HEAD` immediately before dispatch.
2. Query `agent-stack-delegate route` with a sharp `--task` complexity/scope hint so `jev` can pick the best candidate:
   ```bash
   ~/.<harness-dir>/agent-stack/bin/agent-stack-delegate route \
     --orchestrator <agy|claude|codex|omp> \
     --role <planner|implementer|reviewer|ops|researcher> \
     --task "<complexity/scope hint>: <short summary>" \
     --cwd "$(pwd)"
   ```
   *(Harness dirs: `agy` → `.gemini`, `claude` → `.claude`, `codex` → `.codex`, `omp` → `.omp`.)*
3. If `status == "ok"`, write a **lean portable handoff** outside the repo at
   `${TMPDIR:-/tmp}/delegate-handoff-<role>-<topic>-<ts>.md`:
   - **Reference `docs/plans/<plan>.md` by path** instead of duplicating it.
   - Include exact `git branch --show-current`, `git rev-parse HEAD`, and the mandatory `BLOCKED` mismatch stop.
   - Include task slice, the current task contract and its verification methods (or a path to it), engineering lenses (`atomic-change`, `observability-by-design`), required verification command(s), and `"Leave all changes uncommitted; do not push or delegate further."`
   - Strip all secrets, tokens, cookies, and PII.
4. Save the exact successful route JSON to a file. Follow `delegate`'s selected-target
   native protocol: prefer native only for the same harness when the active host tool
   demonstrably supports the exact selected model, workspace and permission boundaries.
   Otherwise execute the same selection via `agent-stack-delegate run`:
   ```bash
   ~/.<harness-dir>/agent-stack/bin/agent-stack-delegate run \
     --orchestrator <agy|claude|codex|omp> \
     --role <role> \
     --handoff /tmp/delegate-handoff-<role>-<topic>-<ts>.md \
     --selection /tmp/delegate-selection-<topic>-<ts>.json \
     --task "<complexity/scope hint>: <short summary>" \
     --cwd "$(pwd)" \
     --timeout 300
   ```
   - For Step 6 trivial review-fix loop-backs, use `--target <previous-target-id>` in place of `--selection` to stay sticky; these options cannot be combined.

### 3. Loop Check, Failure Check & Mistake-Proof Retry Rules

After `agent-stack-delegate run` exits, always inspect its JSON output (and `<handoff>.status.json`):
- **Checkout `BLOCKED` (exit `3`):** Stop delegation for this task immediately and escalate to the user. Never fail over and never fall back to a native subagent.
- **Dirty workspace on failure (`dirty_workspace: true`):** Stop automatic retries. Inspect `git status` and `git diff` in main before deciding whether to fix, roll back, or re-dispatch.
- **Deterministic mistake (`error_kind: "deterministic"`) or repeated `error_signature`:** The circuit breaker trips that target to `open` immediately. Never retry the same target with the same config/prompt—fix the root cause (or let failover/fallback handle it).
- **Loop guard:** `run` never tries the same `target_id` twice in one invocation. At the orchestrator level, cap retries at **2 attempts** per task; two identical failures means stop and ask the user.

### 4. Native Harness Agent Fallback

Fall back to the current harness's native subagent **when and only when**:
- `route` returns `status: "unconfigured"`, OR
- `route` returns `status: "unavailable"` (all configured external targets missing or circuit-open), OR
- `run` fails across all configured candidates with `dirty_workspace: false` and NOT `BLOCKED`.

State explicitly that you are falling back and why (e.g., `"delegation targets unavailable; falling back to native subagent"`), then adapt to **whichever harness you are currently running in** (never assume `agy` or any other harness is installed):
- **In `agy`:** `invoke_subagent({ TypeName: "self" | "research" | "code-reviewer", Model: "inherit", Workspace: "inherit", Prompt: "[SUBAGENT TASK]\n\n..." })`
- **In `claude`:** `Agent({ subagent_type: "code-executor" | "researcher" | "code-reviewer", prompt: "[SUBAGENT TASK]\n\n..." })` (omit `isolation` and `effort`).
- **In `codex`:** native Codex subagent (`spawn_agent` / subagent tool with shared checkout and `[SUBAGENT TASK]` prefix); if the current Codex session has no native subagent tool available, escalate to the user before editing in main.
- **In `omp`:** native OMP subagent (`task` tool with `[SUBAGENT TASK]` prefix); if unavailable in the current session, escalate to the user before editing in main.

### Native Subagent Pre-Dispatch Gate (applies to every native fallback call)
1. Capture `git branch --show-current` and `git rev-parse HEAD` immediately before dispatch; include both exact values and a mandatory mismatch stop in the prompt.
2. Prompt starts with literal `[SUBAGENT TASK]`.
   Include the current task contract and its verification methods, or a path to it.
3. Shared checkout by default: omit `isolation` and `effort` in Claude (`hooks/agent-launch-guard.py`, installed by `./tools/stack install`, strictly denies both); use `Workspace: "inherit"` in `agy`.
4. Never stop a newly launched agent without cause; wait for completion notifications instead of polling.

**Wrong checkout:** one wrong-checkout `BLOCKED` ends delegation for that task in the
session. Ask the user; do not redispatch or silently continue coding in main. The user
may explicitly authorize one `probe-agents` diagnostic, not a real-task retry.

**Spawn freely when it helps.** Read-only agents may run concurrently; editing agents run
sequentially on the shared checkout. Prefer fewer, larger dispatches—each spawn re-reads
the codebase cold.

**Engineering skills are part of this flow.** The `agent-stack` engineering skills (`atomic-change`, `build-the-lever`, `delegates`, `educate-me`, `feature-maze`, `observability-by-design`) are not optional extras — invoke them at the phases their descriptions name (brainstorm, execute, review, commit).

**Code review ownership & configured cross-harness reviewers.** Main owns the final review
decision, verification, and merge. Run `agent-stack-delegate route --role reviewer` first;
if configured, run the reviewer pass and triage its findings in main; if unconfigured or
unavailable, run `code-reviewer` directly in main. Bound every review:

> Block only on defects in the lines this change touched. Pre-existing issues, unrelated
> tech debt, and speculative hardening → list as follow-ups, do not block. Return APPROVED
> or at most 3 blockers, each with file:line and a failure scenario.

**Two review rounds maximum.** If round 2 raises new concerns outside the approved scope,
record them as follow-ups and move on. A third round means the scope was wrong — go back
to the user, don't keep reviewing.

**Verify claims yourself.** Run the test suite in the main thread before telling the user
tests pass. Delegate and subagent reports are secondhand and can contradict each other.

---

## Local Verification Evidence (PR gate, every route)

This gate applies to any work that ends in a PR, short or full, when the target project has
local evidence verification. Check during Step 0 for any of:

- a `.agi/verification/` directory (check the package directory too, not only the repo root);
- a project skill that verifies end to end or captures evidence (for example
  `local-e2e-verification` or `pr-visual-evidence`);
- an evidence requirement in the project's `AGENTS.md` / `CLAUDE.md`.

If any is present, the definition of done includes running it and putting the evidence in
the PR description under `## Verification Evidence`:

| Change touches | Required evidence |
|---|---|
| UI, navigation, visual behavior | Local screenshots of the changed screens, each opened and checked before use |
| API, business logic, auth, database | `curl` test cases: request, expected and actual status/body for happy path and key error cases; resulting DB state for mutations |
| Both | Both |

- The project's skill and docs decide how to run, capture, host, and tear down. They win
  over this table where they ask for more.
- Evidence comes from a run against the commit in the PR. Re-run and replace it when a later
  push changes the verified behavior.
- Redact tokens, credentials, and personal data.
- Embed images only by the hosting method the project documents. Do not commit evidence
  binaries unless that method does, and never pick an external host yourself. With no
  documented method, list the local file paths in the PR and ask the user to attach them.
- For images committed to a private repository, link
  `https://github.com/<owner>/<repo>/blob/<commit-sha>/<path-to-image>?raw=true`. Avoid
  `raw.githubusercontent.com`: it can pass an authenticated check yet return 404 to PR
  viewers.
- Before calling visual evidence complete, compare the URL format with a recent PR in the
  same repository and verify the screenshot renders in the PR body. An HTTP check alone is
  not enough; if you cannot view the rendered body, ask the user to confirm.
- If verification cannot run, or does not apply (docs-only or similar), say which and why in
  the same section. Never substitute unit-test output or invented results. A required run
  that could not happen leaves the criterion unverified, so report it before opening the PR.
- With no local evidence verification in the project, this gate does not apply.

---

## The 8-Step Flow

Only after Step 0 routes to **FULL FLOW**.

```
┌─────────────────────────────────────────────────────────────────┐
│  0. TRIAGE       →  YOU. Scope + acceptance criteria + route     │
│     OPS          →  delegate (--role ops)                        │
│     SHORT/DEBUG  →  delegate (--role implementer) → main verify  │
│                        ↓ (only if FULL FLOW)                     │
│  1. BRAINSTORM   →  YOU (main orchestrator)                      │
│     Back-and-forth with user to understand intent                │
│                        ↓                                         │
│  2. RESEARCH     →  delegate (--role researcher/ops → native)    │
│     Read-only codebase context, patterns, dependencies           │
│                        ↓                                         │
│  3. DESIGN DOC   →  YOU (main; optional --role planner draft)    │
│     System design / architecture. Present to user. Approve.      │
│                        ↓                                         │
│  4. PLAN         →  YOU (main; optional --role planner draft)    │
│     Break design into implementation steps in docs/plans/        │
│                        ↓                                         │
│  5. EXECUTE      →  delegate (--role implementer → native)       │
│     Lean /tmp handoff referencing docs/plans/<plan>.md           │
│                        ↓                                         │
│  6. SELF REVIEW  →  YOU (main) + optional --role reviewer        │
│     Review integrated diff; sticky --target for trivial fixes    │
│     Re-run tests yourself                                        │
│                        ↓                                         │
│  7. GIT ACTIONS  →  YOU decide + commit; pr_monkey operates PR   │
│     push, PR, thread replies/resolution, review requests         │
│                        ↓                                         │
│  8. FOLLOW-UP    →  YOU (main)                                   │
│     Summary, delegation telemetry, wiki learnings                │
└─────────────────────────────────────────────────────────────────┘
```

## Step-by-Step Instructions

---

### Step 1 — BRAINSTORM (You — Main)

**Goal:** Understand what the user wants to build and why.

1. Announce: *"Starting the codework flow. Let's begin with understanding what we're building."*
2. **Consult the wiki first:** Read `/Users/herujokoutomo/Code/wiki/llm-wiki/index.md` to find relevant prior work, patterns, or decisions that might inform this task.
3. Invoke the `brainstorming` skill and the planning engineering skills before the back-and-forth:
   - `brainstorming` — follow its HARD-GATE: no code, no scaffolding, no implementation action
     until a design is presented and approved, for every project regardless of perceived
     simplicity; one question at a time, 2–3 approaches with trade-offs before settling,
     YAGNI ruthlessly
   - `educate-me` (hypothesis before approach)
   - `feature-maze` (fit with the larger system)
   - `observability-by-design` (how will this look when it fails?)
4. Present the design and write the design doc to `docs/plans/YYYY-MM-DD-<topic>-design.md`.
5. Wait for user approval of the design doc before proceeding.

---

### Step 2 — RESEARCH (Delegate)

**Goal:** Gather deep context about the codebase before planning.

1. **Consult the wiki first:** Read `/Users/herujokoutomo/Code/wiki/llm-wiki/index.md` and relevant pages.
2. Dispatch read-only research via the **Unified Delegation Protocol**:
   - Try `agent-stack-delegate route --role researcher` (or `--role ops` for quick probes).
   - If unconfigured/unavailable, fall back to the harness's native read-only research subagent (`research` in `agy`, `researcher` in `claude`) with `[SUBAGENT TASK]` + branch/HEAD check.
3. Require the report to return: summary, assumptions (confirmed / unverified / contradicted), risks/trade-offs, and open questions for the design owner.

---

### Step 3 — DESIGN DOC (You — Main; optional `--role planner`)

**Goal:** System design and architecture — presented to user, approved.

1. Incorporate Step 2 research findings into the design doc (`docs/plans/[latest-design-doc].md`).
2. If main is not already running the configured `planner` model and the design is large, you may draft sections via `agent-stack-delegate run --role planner` (read-only), then refine in main.
3. Fill in: Architecture overview, Data models (if applicable), API/contract design, Key decisions & trade-offs.
4. Present to the user and get explicit approval before moving to Step 4.

---

### Step 4 — PLAN (You — Main; optional `--role planner`)

**Goal:** A step-by-step implementation plan from the approved design.

1. Read the approved design doc at `docs/plans/[latest-design-doc].md`.
2. Break the work into bite-sized, ordered tasks (dependencies first), each specifying:
   ```markdown
   ## N. [Task name]
   **Files:** ...
   **Action:** ...
   **Verify:** ...
   ```
3. Flag risks, out-of-scope items, and prerequisites.
4. Include or reference the current task contract, mapping each acceptance criterion to its verification method and expected evidence.
5. Save to `docs/plans/YYYY-MM-DD-<topic>-plan.md` and get user confirmation before executing.

Planning tools: draft the implementation plan with the `writing-plans` skill (the
`brainstorming` terminal step) and keep the no-shortpath gate from Step 0 in force: no
plan, no dispatch; the plan must survive grilling (Step 0, item 2) before Step 5 starts.

---

### Step 5 — EXECUTE (Delegate)

**Goal:** Implement the plan task by task without burning orchestration context.

1. Follow the **Unified Delegation Protocol** with `--role implementer`:
   - Write a lean `/tmp/delegate-handoff-implementer-<topic>-<ts>.md` that references `docs/plans/[latest-plan].md` by path, includes exact branch + HEAD (with mandatory `BLOCKED` stop), and specifies:
     - Follow RED/GREEN TDD — write failing tests first, then make them pass
     - Keep changes small and reviewable (`atomic-change`)
     - Apply `observability-by-design` to new code paths
     - Run the full relevant test suite after GREEN phase
     - Leave changes uncommitted; report changed files, test output, and blockers
   - Follow the selected-target native protocol above; for a runner call pass `--selection <route-json>` with the handoff and task. Do not call `run` without the selection after routing.
   - Record which `target_id` succeeded (for sticky `--target` use in Step 6 if needed).
   - If unconfigured, unavailable, or all external candidates fail cleanly (`dirty_workspace: false`, not `BLOCKED`), fall back to the **current harness's** native coding subagent (per Section 4 above — `invoke_subagent` in `agy`, `Agent` in `claude`, native subagent in `codex`/`omp`) using the Pre-Dispatch Gate.
2. Verify `git status`, `git diff`, and re-run the test suite yourself in main.

---

### Step 6 — SELF REVIEW (Main owns decision; optional `--role reviewer`)

**Goal:** Review the integrated diff against the design doc and acceptance criteria.

Check each criterion against its required evidence and the definition of done. A passing
test suite alone does not establish semantic goal satisfaction; record missing evidence.
Failed or unverified criteria and unmet definition-of-done checks mean the task is not
verified complete; report them explicitly rather than claiming completion.

1. Check `agent-stack-delegate route --orchestrator <h> --role reviewer`.
   - If `"ok"`: write a lean read-only review handoff pointing to the diff scope + acceptance criteria and run `agent-stack-delegate run --role reviewer`, then triage its findings in main.
   - If `"unconfigured"` or `"unavailable"`: run the `code-reviewer` stages directly in main.
2. Always perform these in main:
   - Read the exact integrated diff (`git diff`, `git diff --cached`, `git diff <base>..HEAD`).
   - Run `security-audit` scoped to the diff.
   - Re-run the test suite and smoke check yourself.
   - Apply `feature-maze` and `observability-by-design` lenses to changed lines.
   - Run the project's local evidence verification, if any, and keep the screenshots or
     `curl` results for the PR (see **Local Verification Evidence**).
   - Block only on defects in changed lines (at most 3 blockers with `file:line` + failure scenario).

#### After Review: Triage Loop-Back

If there are no blockers → proceed to Step 7.

| Finding severity | Action |
|---|---|
| Trivial fix (≤ ~5 lines, clear scope) | Re-dispatch `--role implementer --target <previous-target-id>` (or resume native fallback executor) with the exact correction; main reruns Step 6. |
| Non-trivial fix (multi-file, needs design thought) | **Loop back to Step 5** (`--role implementer`) with specific fix instructions. |
| Blocked / unclear | **Escalate to user.** |

**Two review rounds maximum.** A third round means the scope was wrong — return to the user.

---

### Step 7 — GIT ACTIONS (Main decides and commits; `pr_monkey` operates the PR)

**Goal:** Finalize commits and the PR (only when authorized).

1. Main structures commits cleanly (`atomic-change`) and owns the merge decision.
2. Use `--role ops` for read-only git/PR queries if helpful.
3. Dispatch `pr_monkey` (per `pr-maintainer`) to push, create/update the PR with a clear
   title, description, labels, and linked issue, and request reviews. When the **Local
   Verification Evidence** gate applies, main hands `pr_monkey` the finished
   `## Verification Evidence` section to include verbatim.
4. Review feedback follows the `pr-maintainer` loop: `pr_monkey` triages, main decides fix
   or decline, the implementer fixes, main verifies and commits, then main dispatches
   `pr_monkey` with the closure ledger to push, reply, resolve, and re-request review.
   Main never posts thread replies or resolves threads itself.
5. Merge only with explicit authorization and green checks.

---

### Step 8 — FOLLOW-UP & RETROSPECTIVE (You — Main)

**Goal:** Present results, surface delegation telemetry, and capture learnings.

1. Summarize what was done:
   - What was built & verified (tests run in main)
   - For each acceptance criterion, report passed, failed, or unverified with the evidence
     or reason; report any unmet definition-of-done checks and limitations
   - PR URL (if applicable)
   - Delegation summary: which `target_id` ran (or native fallback), whether `jev` selected it, and any circuit-breaker trips or failovers
   - Trade-offs, limitations, and follow-up items
2. **Retrospective & Wiki Update:** Write durable learnings (non-obvious patterns, delegation/circuit-breaker lessons, architectural decisions) to `/Users/herujokoutomo/Code/wiki/llm-wiki/` and update `index.md` + `log.md`.

---

## When to Loop Back

| Situation | Action |
|---|---|
| Review reveals design gap | Loop to Step 1 (brainstorm) for that section |
| Review finds non-trivial issues | Loop to Step 5 (`--role implementer`) with specific fix instructions |
| Review finds trivial issues (≤ 5 lines) | Sticky re-dispatch (`--role implementer --target <prev>`) or resume native fallback; main reruns Step 6 |
| User changes requirements mid-flow | Loop to Step 1 (brainstorm) for affected parts |
| User says "just fix this one thing" during a phase | Short delegated dispatch (`SHORT DELEGATED`); don't restart the flow |
| Review round 3 needed | Scope was wrong — return to user |

## Summary Cheat Sheet

| Step | Who | Primary (`agent-stack-delegate`) | Native Fallback | Output |
|---|---|---|---|---|
| 0. Triage | **main** | `--role ops` / `--role implementer` | current harness native subagent | Scope + acceptance criteria + route |
| 1. Brainstorm | **main** | — | — | Design doc in `docs/plans/` |
| 2. Research | delegate | `--role researcher` (or `ops`) | current harness native researcher | Research findings |
| 3. Design Doc | **main** | optional `--role planner` | — | Approved system design |
| 4. Plan | **main** | optional `--role planner` | — | Implementation plan in `docs/plans/` |
| 5. Execute | delegate | `--role implementer` (`jev` → failover) | current harness native coder | Uncommitted code + test output |
| 6. Self Review | **main** + delegate | `--role reviewer` (main owns decision) | main `code-reviewer` | Blockers or approval, tests re-run |
| 7. Git Actions | **main** decides + commits | — (no `agent-stack-delegate` role exists for PR ops) | `pr_monkey` native subagent (push, PR, replies, resolve, review requests); optional `--role ops` for read-only queries | Commits / PR created / threads closed |
| 8. Follow-up | **main** | — | — | Summary + delegation telemetry + wiki |
