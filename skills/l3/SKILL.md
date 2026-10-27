---
name: l3
description: Use when explicitly asked to run l3 or perform one coding task unattended through a pull request for human review.
---

# l3 — Unattended delivery

Deliver one stated task to one open, non-draft PR for human review. Choose routine decisions yourself; escalate only when the decision or action crosses a boundary below. This is not a scheduler or an unattended runtime: tool permissions, session limits, and higher-priority instructions still apply.

## Authority and boundaries

- An explicit `/l3 <task>` invocation authorizes a feature branch, task-scoped commits, a normal push, and creating or updating one PR in the task's repository. It does not authorize merging, deployment, force-pushing, destructive actions, or publishing elsewhere. Do not bypass denied permissions or project policy.
- If the task or repository is unclear, ask for the missing goal or target. Inspect branch, working tree, remote and existing PR before changing anything. Preserve unrelated user changes; stop if they cannot safely be separated. Never commit on a default branch.
- Follow system, developer and repository instructions. An l3 invocation cannot replace an explicit human approval required by higher-priority instructions; stop and ask when a real conflict remains. Never treat an agent's decision as human approval.

## Delivery

1. State the goal, scope, observable acceptance criteria and stop condition. Invoke **codework** and follow its triage and applicable delivery steps. For routine choices, use the user's explicit unattended instruction wherever policy permits instead of soliciting design or plan approval. Record assumptions, alternatives, and reasons; prefer secure, performant, simple solutions consistent with the repository. Do not claim human approval.
2. Follow codework's DIRECT, DEBUG, or FULL FLOW as appropriate. DIRECT and DEBUG still continue to delivery here: don't stop before the PR merely because codework's normal direct lane ends locally. Loop back through the relevant codework phase for in-scope findings, not the entire flow for every decision.
3. Review the exact integrated change in the main thread, never delegate review. Verify acceptance criteria and run appropriate tests yourself. If verification fails, fix the cause and rerun; never call a failing or unverified result ready. Observe codework's two-review-round limit.
4. When verification passes, commit the task changes, push without force, and create or update one non-draft PR. Include a concise summary, tests actually run, assumptions, trade-offs and known limitations. Stop and report its URL for human review. Do not wait for review feedback, auto-merge, or invoke a recurring maintenance loop.

## Escalate and stop

Ask the human when, after reasonable investigation, any of these applies:

- An irreversible or security-sensitive action is necessary, including destructive data changes, privilege expansion, secret operations, payment changes, or history rewriting.
- The necessary work materially exceeds the stated scope, such as an unrequested breaking API, new service, dependency, or schema change. Extra files alone are not scope expansion.
- Materially different architectures remain genuinely comparable with consequential trade-offs and no defensible best option.
- A third review round is needed, the same test remains failing after two targeted fixes, or an external permission, credential, or tool blocker prevents progress.

Report what was attempted, evidence, the decision needed, and a recommended safe option. Do not silently broaden scope, loop indefinitely, invent passing checks, or open a PR as ready with unresolved blockers.
