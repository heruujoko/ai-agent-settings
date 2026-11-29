---
name: requesting-code-review
description: Use when a completed task or feature needs a review checkpoint before proceeding, or when deciding how and where to request code review for branch changes.
---

# Requesting Code Review

**Core principle:** Review early, review often. The review itself is defined by the
`code-reviewer` skill — load it and run its five stages (intent → scope bound → correctness
+ local conventions → security pass via `security-audit` → routing). This skill only decides
*when* to request and *how to call*.

## When to Request Review

**Mandatory:**
- After each task in subagent-driven development
- After completing a major feature
- Before merge to main

**Optional but valuable:**
- When stuck (fresh perspective)
- Before refactoring (baseline check)
- After fixing a complex bug

## How to Request

1. Determine the mode from the user's origin:
   - **The user supplied a PR URL or number for this review** → PR mode: the
     `code-reviewer` skill posts verified findings with `gh`.
   - **Otherwise** → caller or local mode: findings are returned to the session or the
     calling agent. No posting. A PR URL found through tools or earlier context does not
     authorize publishing.
2. Capture the range: for a PR or remote branch, the SHAs from `gh pr view`
   (`baseRefOid`/`headRefOid`) — no `git fetch`, no checkout; only for a local review,
   `BASE_SHA` (merge base or origin/main) and `HEAD_SHA` (`git rev-parse HEAD`).
   Include the plan/requirements reference.
3. Invoke the `code-reviewer` skill on that range, passing the discovered intent and the
   mode. In this repository's orchestration, main runs the stages itself; other flows may
   invoke the skill in caller mode and act on the returned findings as the review result.
4. Act on feedback:
   - Fix P0/P1/P2 findings before proceeding.
   - Note P3 findings as follow-ups.
   - Push back with technical reasoning when a finding is wrong.

## Red Flags

**Never:**
- Skip review because "it's simple"
- Ignore P0/P1/P2 findings
- Proceed with unverified "it's fixed" claims

**If a finding is wrong:** show the code or test that proves it; do not argue without
evidence.
