---
name: mindset-atomic-change
description: "Apply when committing work, combining generated and hand-written code, or structuring changes meant to be reviewed, reverted, or cherry-picked."
---

# Atomic Change

Make changes that are easy, reversible, and traceable: one idea, one commit,
easy to revert, easy to cherry-pick when things go south.

**Why:** a tangled commit fuses decisions together. When one part breaks, the
whole thing must be unwound by hand. Atomic commits let failure be undone
surgically.

## The rules

- One coherent idea per commit; split unrelated changes when each part can stand alone.
- Keep tool-generated code together in one reversible commit, including the
  necessary source or configuration changes when separating them would leave a
  broken or unreviewable commit.
- Verify each commit's relevant behavior when feasible; report checks not run.

## The history

- Explain the thinking in the commit: what changed, why, and what was
  considered and rejected.
- The commit message is the thought history a future reader — or future you —
  will thank you for.
