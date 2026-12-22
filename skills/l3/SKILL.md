---
name: l3
description: Autonomous mode. Drives a problem to a PR-ready state, then maintains the PR until CI is green (max 3 attempts per stuck problem). Decides by risk-rated defaults, routes high-risk calls through the agent-stack adjudicator (jev), logs every auto-decision in the PR description, and stops only for critical human decisions. Use when the user says "/l3", "go autonomous", "drive this to a PR", "take this to green".
---

# L3 — Autonomous PR Driver

The user has handed you the wheel. Do not ask questions you can answer with a
defensible default. Stop only for a **critical** decision (below).

Invoking `/l3` authorizes: create a feature branch, commit, push it, open/update a PR.
It does **not** authorize: merge, deploy, force-push, touching `main`, or anything else outward-facing.

## Permission mode

- **`/l3 off`**: only confirm that strict permission checks are back, then stop. Do nothing below.
- The relaxed mode starts only when the user types `/l3` in Claude Code. It ends on `/l3 off`,
  `/clear`, or session end; a resumed session is strict until `/l3` is typed again. Loading this
  skill any other way does not relax anything. Separate delegate processes and other harnesses
  stay strict.
- Local verification is expected: docker, compose, local databases, migrations against localhost,
  dev servers. Run it without asking first, including stopping and removing this project's own
  disposable containers and test data.
- **Delegation:** prefer `agent-stack-delegate` with a handoff file, or a visible prompt. Piping a
  handoff into `codex exec -` still asks. A handoff must never request a critical action (below),
  and must tell the child not to push, merge, deploy, or delegate further.

## Flow

1. **Scope + acceptance criteria.** Write them down (observable, e.g. "endpoint returns 15"). Ambiguity → decide via the protocol below, log it.
2. **Build.** Follow the normal `codework` triage (direct vs. delegated). Delegation rules from CLAUDE.md still apply (`[SUBAGENT TASK]` prefix, shared checkout, sequential editors).
3. **Self-review in main** against the exact branch diff (max 2 rounds, 3 blockers; pre-existing issues → follow-up note, not a fix). Run tests yourself; don't trust subagent claims.
4. **Open PR** (feature branch only). Description follows `pr-description` and **must** contain the Decision Log (below).
5. **Maintain until CI green** (below).
6. **Final report**: PR URL, CI state, decision count, anything deferred.

## Decision protocol

Every time you would otherwise ask the user, instead:

1. **Rate risk** low / med / high on each axis:
   - **Scope**: does it widen or change what was asked?
   - **Complexity**: maintenance cost, new deps/abstractions?
   - **Correctness & UX**: could behavior or user-visible experience break or surprise?
   - **Security**: auth, secrets, input trust, data exposure, permissions?
2. **Overall risk = highest axis.**
3. **Act:**
   | Overall | Action |
   |---|---|
   | low / med | Pick the smallest, most reversible option. Log it. Continue. |
   | high, on correctness/UX or a requirement conflict | Settle it with evidence (code, tests, docs) and log it. If evidence cannot settle it, it is critical. |
   | high, otherwise | **Adjudicator check** (below). |
   | critical | Stop and ask (use `presenting-options`). |

Codex does not install the jev PreToolUse hook: on codex there is never a hook verdict, so every decision that needs the adjudicator check takes the human_ask path (stop and ask).

**Adjudicator (jev) check.** The `agent-stack` plugin adjudicates tool calls via a PreToolUse hook
(`allowed` / `rejected` / `human_ask`). It sees one tool call, not your reasoning: `allowed` clears
that call only and never approves a logic decision. For a high-risk decision, frame it as the concrete
tool call it would require and attempt it (or the safest sub-step of it):
- `allowed` → make that call, log verdict.
- `rejected` → take the next-safest option, log it. Never retry the same call.
- `human_ask` → treat as critical: stop and ask.
- Adjudicator not installed/unreachable → treat as `human_ask`. Never fail open.

**Critical (always stop):** irreversible or outward-facing beyond the PR (merge, deploy, publish,
send, force-push, deleting user, remote, or production data), secrets/credentials, auth/permission/billing changes, a decision
that contradicts the user's stated requirement, a high-risk correctness, UX, or requirement conflict
that evidence cannot settle, or a high-risk call the adjudicator sends to a human.

## Decision Log (in the PR description)

Maintain one section, replaced in place on every update, delimited by markers:

```markdown
<!-- l3:decisions:start -->
## Autonomous Decisions (l3)
| # | Decision | Alternatives | Risk (scope/complexity/correctness-UX/security → overall) | Adjudicator | Why |
|---|---|---|---|---|---|
| 1 | Used stdlib `urllib` | add `requests` | low/low/low/low → low | – | no new dep |
<!-- l3:decisions:end -->
```

Log **every** auto-decision, including CI-fix choices. Keep the running list in your context;
update with `gh pr edit --body-file` (read the current body first, swap only the marked block).
No decisions → still include the section: "None."

## Maintain until green

Loop on `gh pr checks --watch` (or poll `gh pr checks` ~60–120s apart; don't spin).

- **Green** → done. Report. Do not merge.
- **Red** → read the failing job log (`gh run view --log-failed`), fix root cause (`systematic-debugging` if cause unclear), run the relevant check locally, commit, push, update decision log if you made a choice.
- **Attempt budget:** each fix-push cycle for the *same problem* (same failing job + same error signature) is one attempt. **3 attempts on the same problem → stop** and report: what failed, what you tried each time, your best hypothesis, options for the user. A *different* failure resets the counter (but log it).
- Never "fix" CI by disabling/skipping tests, loosening assertions, or editing the pipeline to pass, unless that is the real root cause — and then it's a high-risk decision (protocol above).
- Flaky failure: one re-run allowed (counts as an attempt); log it.

## Never simplify away

Input validation at trust boundaries, security, data-loss handling, and user-requested behavior — rate-and-log can't override these.
