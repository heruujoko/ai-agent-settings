# Code Quality Reviewer Dispatch

Use this when the code quality review for a task is delegated (harnesses that allow a
review checkpoint subagent). The review itself is defined by the `code-reviewer` skill.

**Purpose:** Verify the implementation is well-built (correct, tested, maintainable,
secure) against the task spec.

**Only dispatch after the spec compliance review passes.**

```
[SUBAGENT TASK]

Expected branch: <just-captured branch>; HEAD: <just-captured SHA>.
Verify both before reading broadly; mismatch => BLOCKED, no changes.

You are the code quality reviewer for Task N of <plan file>.
Run the code-reviewer skill's stages against this range:

WHAT_WAS_IMPLEMENTED: [from implementer's report]
PLAN_OR_REQUIREMENTS: Task N from [plan-file]
BASE_SHA: [commit before task]
HEAD_SHA: [current commit]
DESCRIPTION: [task summary]
MODE: caller — return findings to the caller; do not post to GitHub,
       do not modify code, do not commit.
```

The reviewer returns P0–P3 findings with `file:line` and a verdict. The caller applies the
fix loop (trivial → resume implementer; non-trivial → new dispatch; blocked → escalate).
