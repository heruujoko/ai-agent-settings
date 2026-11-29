# Reviewer Context Block (template)

Legacy template. The review workflow now lives in the `code-reviewer` skill (intent →
scope bound → correctness + local conventions → security pass → routing). Use this file
only to carry context when dispatching a review subagent; the dispatched reviewer must
load and follow the `code-reviewer` skill.

```
[SUBAGENT TASK]

Expected branch: <branch>; HEAD: <SHA>. Verify both; mismatch => BLOCKED, no changes.

Review the code changes per the code-reviewer skill, in caller mode:
return P0–P3 findings with file:line to the caller. Do not post to GitHub,
do not modify code, do not commit.

WHAT_WAS_IMPLEMENTED: {WHAT_WAS_IMPLEMENTED}
PLAN_OR_REQUIREMENTS: {PLAN_OR_REQUIREMENTS}
BASE_SHA: {BASE_SHA}
HEAD_SHA: {HEAD_SHA}
DESCRIPTION: {DESCRIPTION}
```
