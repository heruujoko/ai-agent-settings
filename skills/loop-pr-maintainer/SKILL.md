---
name: loop-pr-maintainer
description: Recurring PR-maintenance loop. Schedules /pr-maintainer every 3 minutes to triage and solve new review feedback, and self-terminates after 3 consecutive quiet cycles (no new actionable feedback). Use when the user wants hands-off, ongoing PR watching — e.g. "watch the PR", "keep maintaining this PR", "loop pr-maintainer", "auto-respond to reviews until it goes quiet".
---

# Loop PR Maintainer

Use this skill when PR maintenance should run on its own as a recurring loop,
not as a single one-shot triage.

It pairs two existing skills:

1. **`loop-designer`** — durable loop structure (objective, state, stop rules).
2. **`pr-maintainer`** — per-cycle triage + feedback routing + reply/resolve.

## How it runs

A recurring background PR monkey is scheduled every 3 minutes via the Agent
tool's `schedule` parameter:

```javascript
Agent({
  subagent_type: "pr_monkey",
  schedule: "3m",
  run_in_background: true,
  prompt: <iteration prompt, see below>,
})
```

Each scheduled firing is one loop **cycle**. Because each firing is a fresh
agent context, **all state persists in a loop-state file** so the loop never
re-handles threads it already resolved, the quiet-cycle counter survives
across firings, and overlapping scheduled runs can detect an already-active
cycle and exit safely.

## When to use

- "watch this PR", "keep maintaining it", "loop pr-maintainer every 3 minutes
  until it goes quiet"
- "auto-respond to reviews as they come in"
- The user wants the PR maintained continuously while they do something else.

Do NOT use when the user just wants a single triage pass — use `pr-maintainer`
directly instead.

## ⚠️  MANDATORY: Exit Condition Required (Non-Negotiable)

**No loop may be started without an explicit, verifiable exit condition.**

This is a hard requirement. Before spawning any scheduled pr_monkey, you MUST:

1. **Confirm the exit condition is defined** — the loop blueprint's `stopRules`
   must contain at least one reachable, verifiable stop rule.
2. **Confirm the user has seen and agreed to the exit condition** — explicitly
   present it to the user and get verbal confirmation ("yes", "looks good",
   "proceed") before starting the loop.
3. **If the user cannot or will not specify an exit condition, do NOT start
   the loop.** Surface the blocker clearly: "I cannot start a recurring loop
   without an exit condition. Please tell me when this loop should stop — for
   example: after 3 quiet cycles, after the PR is merged, or after N cycles."

Violating this rule means an agent loop runs indefinitely, consuming tokens
and API calls with no termination signal. This is never acceptable.

## Pre-flight (do once, at main level, before starting the loop)

1. **Exit condition check** — confirm the mandatory requirement above is met.
2. **Tooling**: confirm `gh` is installed and `gh auth status` succeeds for the
   target repo (see `pr-maintainer` tooling rule). If either is broken, stop and
   surface exact setup instructions for the user.
3. **Resolve the target PR**:
   - explicit PR number/URL argument, OR
   - the open PR for the current branch: `gh pr view --json number,url,state`
4. **If no open PR exists**, create one first using the `create-pr` skill.
5. **Seed state**: initialize the loop-state file (see State Model) with
   `quietCycles=0`, empty `handledThreadIds`/`inProgressThreadIds`, and capture
   the PR's current thread inventory so pre-existing feedback is NOT later
   double-counted as "new" (mark the already-present thread ids as handled).
6. **Save the loop blueprint** via `loop_designer({ action: "save", ... })`
   using the blueprint fields below.
7. **Spawn the recurring pr_monkey** with `schedule: "3m"`, `run_in_background: true`.

## Loop Blueprint

### Objective

The target PR reaches and stays at merge-readiness — every review thread is
replied, resolved, or explicitly still-open with a reason — and the loop
self-terminates after the PR goes quiet (zero new actionable feedback) for **3
consecutive cycles**, signaling it is safe to hand off to a human for the final
merge decision.

### State Model

Persist in `.pr-maintainer-loop/<owner>__<repo>__<pr>.json`:

```json
{
  "pr": { "owner": "...", "repo": "...", "number": 123, "url": "..." },
  "baseSha": "<branch HEAD sha when loop started>",
  "handledThreadIds": [],     // triaged+resolved OR explicitly no-action
  "inProgressThreadIds": [],  // routed to commander, fix pending reply+resolve
  "activeCycle": null,         // lock object while one cycle is actively running
  "quietCycles": 0,
  "cycleCount": 0,
  "lastCycleAt": "<ISO timestamp>",
  "history": [
    { "cycle": 1, "ts": "...", "newActionable": 0, "quietCycles": 0, "note": "..." }
  ]
}
```

- **`handledThreadIds`** — every thread id (inline comment id or review id) the
  loop has already triaged, replied to, resolved, or classified as
  informational/outdated. Prevents re-treating old threads as new.
- **`inProgressThreadIds`** — threads routed to commander for a fix that hasn't
  landed/replied yet. Prevents double-routing the same feedback across cycles.
- **`activeCycle`** — lock metadata for the currently-running cycle. If a new
  scheduled firing starts while another cycle is still active, the new firing
  must log and exit without doing work.
- **`quietCycles`** — consecutive cycles with zero **new** actionable threads.
- **`baseSha`** — branch HEAD at loop start; used to detect whether new pushes
  have landed since the last cycle (keeps "already applied" detection accurate).

### Iteration Prompt

Sent to the pr_monkey agent on every 3-minute firing (replace `<owner>`,
`<repo>`, `<pr>` with resolved values):

```
You are running ONE cycle of the PR-maintainer loop for PR <owner>/<repo>#<pr>.

Load loop state: .pr-maintainer-loop/<owner>__<repo>__<pr>.json

0. **Check state file exists.** If the file is missing:
   - This means a previous cycle already cleaned up after reaching a stop condition.
   - Log a checkpoint: `loop_designer({ action: "checkpoint", progress: "SKIPPED: state file gone, loop already terminated" })`
   - Exit immediately. Do NOT do any work, do NOT touch quietCycles.

If the file exists but you cannot read gh auth, STOP this cycle and surface
setup instructions — do NOT increment quietCycles.

Run this cycle, in strict order:

1. Acquire the cycle lock in the state file.
   - If `activeCycle` exists and is still fresh, log `skipped: overlapping cycle`
     in history and exit immediately without touching `quietCycles`.
   - Otherwise set `activeCycle` to the current cycle metadata and continue.

2. Verify `gh` is installed and `gh auth status` succeeds (pr-maintainer
   tooling rule). On failure: stop the cycle, log it in history, clear the
   lock, and do NOT touch `quietCycles`.

3. Enumerate ALL feedback threads — BOTH:
   - inline review comments: `gh api repos/<owner>/<repo>/pulls/<pr>/comments --paginate`
   - top-level reviews + issue comments: `gh pr view <pr> --json reviews,comments`
   Record for each: id, file:line (inline), author, author_type, body summary,
   commit_id (to detect outdated feedback).

4. Classify EVERY thread (per pr-maintainer):
   - actionable | already-applied | outdated/invalid | informational-only
   A bot/system author is NOT a reason to skip a thread.

5. Compute NEW actionable = actionable threads whose id is NOT in
   handledThreadIds AND NOT in inProgressThreadIds.

6. Branch on NEW actionable:
   - If NEW actionable exists:
     a. quietCycles = 0
     b. Process **ALL currently visible NEW actionable threads in this same
        cycle**, one by one, until the current visible set is exhausted.
     c. For each thread:
        - route it back to commander as scoped work (research → plan → coder →
          QA as needed)
        - push the fix
        - reply in the SAME thread via replies endpoint
        - resolve when appropriate
        - the reply must reference the fix commit SHA
        - move that thread id to `handledThreadIds` when terminal, or keep it
          in `inProgressThreadIds` only if the fix genuinely cannot finish in
          this cycle
     d. If processing one thread reveals another visible thread is now already
        applied/outdated/informational, classify it and move it directly to
        `handledThreadIds` in the same cycle.
   - If NO NEW actionable:
     a. quietCycles += 1
     b. For any inProgressThreadIds whose fix+reply have now landed, move them
        to handledThreadIds.

7. Reflect: re-run thread enumeration and confirm every actionable thread is in
   a terminal state (replied+resolved, OR explicitly still-open with a reason).

8. Update state file: lastCycleAt, quietCycles, handledThreadIds,
   inProgressThreadIds, cycleCount+1, clear `activeCycle`, append a history entry
   { cycle, ts, newActionable, quietCycles, note }.

9. Checkpoint the loop: loop_designer({ action: "checkpoint",
   progress: "cycle N: newActionable=X quiet=Y inProgress=Z handledBatch=all-visible" }).

10. STOP RULES — if ANY is true, proceed to step 11 (Cleanup):
   - quietCycles >= 3  →  3 consecutive quiet cycles, PR is calm. PRIMARY STOP.
   - PR is merged or closed  →  no maintenance left.
   - gh auth broken 2 cycles in a row  →  needs human setup.
   - cycleCount >= 20  →  runaway guardrail, escalate to commander.
   - scope drift / destructive command / secret access requested  →  escalate.

11. CLEANUP ON EXIT — perform ALL of the following:
    a. Delete the state file: `rm -f .pr-maintainer-loop/<owner>__<repo>__<pr>.json`
    b. Delete the parent directory if empty: `rmdir .pr-maintainer-loop/ 2>/dev/null; true`
    c. Checkpoint the loop as terminated:
       `loop_designer({ action: "checkpoint", progress: "TERMINATED: reason=<stop rule triggered>" })`
    d. Report the final summary to commander: PR url, total cycles run, final thread ledger,
       and which stop rule triggered.

    After cleanup, the next scheduled firing will find no state file and stop itself
    (per step 0: missing state file → STOP). No further cycles will do work.

12. If NOT stopping, do nothing else — the scheduler fires the next cycle in 3m.

NEVER:
- merge the PR without explicit human consent
- resolve a thread silently without a reply referencing the fix SHA
- report "quiet" while any non-informational thread is unclassified
- re-handle a thread id that is already in handledThreadIds
```

### Verification

Before updating state each cycle, confirm:

- [ ] Inline review comments enumerated via `gh api .../pulls/{pr}/comments --paginate`
- [ ] Top-level reviews + issue comments enumerated via `gh pr view --json`
- [ ] Every thread has a recorded classification
- [ ] Every currently visible actionable thread handled in this cycle has a reply; resolved threads reference fix SHA
- [ ] No overlapping cycle ran concurrently; lock was acquired and cleared safely
- [ ] `quietCycles` only incremented when NEW actionable (vs handled/in-progress) is empty
- [ ] State file updated atomically before cycle ends
- [ ] `loop_designer checkpoint` recorded

### Reflection Cadence

Reflect **every cycle** (the loop is short and feedback-driven). Re-evaluate
strategy if:

- A routed fix fails QA twice → pause the loop, escalate to commander.
- The same thread keeps re-appearing as "new" (id mismatch) → fix thread-id
  extraction before continuing.
- New comments arrive faster than 3-minute cycles can clear them → escalate to
  commander; do NOT auto-shorten the interval below 1 minute.
- The PR receives a force-push/rebase → thread commit_ids change; re-run full
  enumeration and migrate `handledThreadIds`/`inProgressThreadIds` by
  **file:line** mapping rather than raw thread id.

### Stop Rules

- ✅ `quietCycles >= 3` → primary success stop.
- ✅ PR merged or closed → objective achieved.
- ⛔ `gh auth` broken for 2 consecutive cycles → human setup needed.
- ⛔ `cycleCount >= 20` → runaway guardrail, surface to commander.
- ⛔ Scope drift / destructive command / secret access → escalate immediately.

### Cleanup on Exit

When ANY stop rule triggers, the cycle **must** clean up before exiting:

1. **Delete the state file** — `rm -f .pr-maintainer-loop/<owner>__<repo>__<pr>.json`
2. **Remove the parent directory** if empty — `rmdir .pr-maintainer-loop/ 2>/dev/null; true`
3. **Checkpoint termination** — `loop_designer({ action: "checkpoint", progress: "TERMINATED: <reason>" })`
4. **Report to commander** — PR url, total cycles, final thread state, which stop rule triggered

This ensures:
- No stale state files litter the repo
- The next scheduled firing finds no state file and exits harmlessly (per iteration prompt step 0)
- The loop blueprint is marked as terminated in the loop_designer history
- Commander has a clear final summary

### Risks / Guardrails

- **Never auto-merge.** Final merge is always a human decision.
- **Cap total cycles (~20)** to prevent runaway loops on contentious PRs.
- **Handle all currently visible actionable threads per cycle** so the loop
  clears the visible queue instead of artificially throttling to one item.
- **Don't shorten the interval below 1 minute** (API rate limits + noise).
- **`handledThreadIds` is authoritative** — it's the only thing stopping the
  loop from re-litigating resolved threads every 3 minutes.
- **Force-push/rebase invalidates thread ids** — remap by file:line, never by
  raw id.
- **State file is the only memory** across fresh-context firings — always write
  it before ending the cycle; if a cycle crashes mid-write, the next cycle
  re-runs enumeration and reconciles.
- **Cleanup is the last thing before exit** — once stop rules trigger, the cycle
  deletes the state file and checkpoints termination. The next scheduled firing
  finds no state file and stops itself. This prevents stale state from surviving
  across restarts or repo clones.
- **Fix timeline vs 3-minute cadence**: a routed fix batch may take longer than
  3 minutes. Use `activeCycle` as a lock so overlapping scheduled firings do
  not start a second concurrent pass. Threads genuinely still underway live in
  `inProgressThreadIds` so they are neither re-routed nor counted as quiet.

### Next Agent Prompt

The first scheduled pr_monkey firing uses the **Iteration Prompt** above,
populated with the resolved `<owner>/<repo>#<pr>` and the seeded state file.

## Sources

- `pr-maintainer` — per-cycle triage, thread enumeration, reply/resolve rules,
  anti-skip checklist.
- `loop-designer` — loop blueprint shape and `loop_designer` tool usage.
- `create-pr` — used in pre-flight when no open PR exists yet.