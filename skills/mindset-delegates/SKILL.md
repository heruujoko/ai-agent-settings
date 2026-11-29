---
name: mindset-delegates
description: "Use when delegating work to subagents, changing agent harnesses, encountering wrong checkouts or invisible edits, or assessing a delegate's completion report."
---

# Delegates

Delegate work, not responsibility. A launch being accepted is not proof that the
agent works in the intended checkout. A completion report is not proof that the
result works.

## Contract before dispatch

- Give one bounded slice: goal, owned files, observable acceptance condition,
  allowed actions, and evidence to return. Prefix the brief `[SUBAGENT TASK]`;
  delegates do the slice, not restart orchestration or delegate further.
- Capture physical checkout/root, branch, and exact HEAD immediately before
  dispatch. Include them in the brief. The delegate verifies them before broad
  reading, editing, or testing; mismatch means `BLOCKED`, no changes.
- Inspect the live host schema and actual launch arguments. Prompt wording cannot
  override isolation flags or create a missing host capability. Shared checkout
  is the default; worktrees require explicit authorization. Do not bypass guards.

## Prove the working relationship

When the harness or checkout mechanics are unknown, prove visibility before real
implementation: one bounded probe creates a unique disposable file containing a
nonsecret nonce. Main independently checks its exact contents in the intended
checkout, confirms it is a new regular non-symlink file inside that root, then
removes only that file. Matching branch and HEAD alone is insufficient.

Keep HEAD stable while a shared-checkout delegate runs. Run readers concurrently,
writers sequentially. A remembered successful recipe needs renewed verification
when the harness, checkout, or configuration changes.

## Accept evidence, not assurances

Main owns integrated review and final verification. Inspect the actual changes
and run the relevant check before reporting success; preserve unrelated work.
Require paths, commands, observed results, and limitations—not just “tests pass.”

Wrong checkout or invisible output stops delegation for that task. Do not chase
another branch, cherry-pick invisible work, retry with louder wording, silently
isolate, or take over implementation. Report the evidence and ask; a bounded
diagnostic requires authorization and does not authorize real implementation.

Distinguish a bad launch from in-flight HEAD drift: if main advanced a previously
verified checkout, stabilize it and capture fresh identity. That corrected cause
permits one corrected dispatch; it is not permission to repeat an unchanged failure.

When a needed builder, planner, or butler role is unavailable, use the best
existing equivalent, report the gap to the user, and await a decision. Route to
**mindagent-open-sesame** only when the user approves setup work; setup ends in
a human stop, never auto-provisioning, and its creation still requires explicit
user confirmation.

Derived from the author's `ai-agent-settings` delegation contracts and probe
protocol, not a claim that every harness has already been verified.
