# Feedback: medium-tier execution in shared-checkout subagents

Date: 2026-09-12
Status: resolved 2026-10-18. Kept below as the incident record.

## Resolution (2026-10-18)

The isolation-only schema was session-specific, not a permanent harness limit. In later
sessions the `Agent` tool accepted calls with no `isolation` argument, and those subagents
committed directly to the parent's feature branch in the parent's checkout (bpn-dev-ds-episodes,
rate-limit episode). One session was wrongly skipped on the strength of this old note.

Policy now in AGENTS.md and codework:
- Spawn subagents freely when they help; omit `isolation` so they share the checkout.
- Fall back to main only if the current schema actually requires `isolation`, and say so once.
- Delegated implementation uses `model: "sonnet"`; DIRECT-lane work stays in main.
- Review stays in main; worktrees remain opt-in.

## Required behavior

Code execution uses an explicitly selected medium-tier model in a subagent, in the parent's current checkout and feature branch. Dispatch editing agents sequentially. Main handles orchestration and integrated review. Do not ask the user to switch the main session model. Do not infer permission for a worktree from a request to use subagents. A task-specific override to execute in main does not change this default.

## Incident

During the Armada Dio version-header fix, the assistant repeatedly asked the user to switch models because the execution skill required a medium-tier model. The user requested a subagent instead. The assistant then dispatched Sonnet with `isolation: "worktree"` despite the shared-checkout restriction. The agent was stopped and reported BLOCKED before edits. The user ultimately authorized execution in the main session; the fix passed all 40 Flutter tests.

The dispatch was an assistant error: a prompt saying “no worktree” cannot override a tool argument explicitly requesting one. The assistant should not have made that call.

## What is established

### The exposed tool contract is the immediate blocker

This session's Agent tool schema requires an `isolation` argument and accepts only `"worktree"` or `"remote"`. It supports an explicit `model: "sonnet"`, so selecting a medium-tier model is not the missing capability. There is no exposed valid shared-checkout choice.

The tool description discusses optional isolation, while its actual callable schema makes isolation mandatory. This mismatch must be investigated at the host/tool-schema adapter layer. It is not proof that all Claude Code installations require isolation, nor that the underlying native Agent implementation lacks shared-checkout support.

The failed agent reported a harness-created worktree and refused a command targeting the shared checkout. No edits/tests were performed by that agent. Whether the unchanged worktree was subsequently auto-cleaned was not verified.

### Skills already prohibit worktrees, but their fallback rules conflict

`AGENTS.md:77-87` explicitly prohibits isolated dispatch unless authorized and says to execute in main if shared checkout is unavailable. The codework skill loaded during the session instead requires medium-tier execution even for DIRECT changes and says to report a blocker if that tier cannot be selected. With a non-medium main model and an isolation-only Agent schema, these requirements have no common execution path.

The skill also contains stale review/delegation wording inconsistent with main-only review. Consolidating policy would reduce confusion, but changing prompt text alone cannot add a missing tool capability.

### Local configuration does not establish a worktree default

The inspected `~/.claude/settings.json` has `worktree: {"baseRef": "head"}`. That selects the base for a requested worktree; it is not evidence that agents must default to worktrees. No supported shared-checkout configuration switch was established in this investigation. Do not invent an `isolation: "none"` setting or remove baseRef as a purported fix.

`agents/code-executor.md` in this settings repository declares `model: 9router/defenders`. The failed call explicitly selected Sonnet and was accepted. No medium-model availability failure was observed. Cross-provider aliases still need a verified mapping in the settings synchronization layer.

## Proposed corrections

1. Fix or select the harness adapter so Agent can omit isolation and actually inherit the parent's cwd and branch. If a native shared mode exists, expose it faithfully; do not add unsupported enum values only in prompts.
2. Map medium-tier executors to a supported model per host: explicit Sonnet for the observed Claude tool, or a verified Defenders/X-Men alias on hosts supporting those IDs. Never use fork for a model override: its documented behavior inherits the parent model.
3. Consolidate the execution policy across AGENTS.md, codework, and executor definitions: medium-tier subagent, shared checkout, sequential writers. Avoid asking the user to switch the orchestrator model.
4. Define one fallback: if shared-checkout medium-tier execution is unavailable, report the exact capability blocker once; never silently isolate or substitute a model. Main execution requires the user's explicit override, as provided in this incident.
5. Preserve main-thread review, branch/HEAD guards, dirty-file protection, and explicit authorization for commits/pushes.

## Acceptance checks for the harness/configuration fix

- The callable Agent schema permits a genuinely non-isolated dispatch.
- Dispatching `code-executor` with an explicit medium-tier model and no isolation yields exactly the parent's cwd, branch, and HEAD.
- No worktree or temporary branch is created, and the agent can access the parent's existing uncommitted changes.
- A tiny authorized edit appears directly in the parent checkout; main independently verifies it. Existing unrelated changes remain intact.
- Executor calls run sequentially and the selected model is confirmed through host metadata, not the agent's self-description.
- If shared execution is unavailable, dispatch is blocked before any worktree is created. The assistant does not ask for a main-session model switch.

## Scope of this feedback

This file records observed session behavior and proposed remedies. It does not claim to identify the specific adapter source file responsible for the schema, verify native CLI behavior in a separate session, or implement configuration changes.

## Resolved policy decisions

These decisions resolve the contradictions identified during review on 2026-09-12. They are policy decisions for a later configuration change; this document does not implement them.

### DIRECT lane remains main execution

The medium-tier requirement applies only to delegated implementation. DIRECT-lane changes remain main-thread work, as defined by the direct route. Remove language requiring a medium-tier implementer for DIRECT-lane changes, fixes, or retries. A trivial, understood change must not block on subagent availability or the main-session model.

### Shared-checkout capability blocker

If a requested medium-tier implementation subagent cannot run in the parent's checkout, report the exact capability blocker once. Do not silently create a worktree, select remote isolation, substitute another model, or ask the user to switch the main session model. Main-thread execution is allowed only when the user explicitly overrides this default for that task.

This replaces the current AGENTS.md fallback that directs automatic main execution when shared checkout is unavailable.

### Worktree authorization and session boundary

Worktrees are opt-in:

- Create a worktree only when the user explicitly asks for one.
- One Claude session may use at most one user-authorized worktree.
- Never spawn multiple worktrees from the same session.
- Ordinary subagents share the parent's checkout and write sequentially.

Stacked-PR workflows are an exception only when the user explicitly requests independent stacked branches. Their purpose is to create separately authorized worktrees; they must not establish a default for ordinary subagent execution.

### Claude adapter boundary

CLAUDE.md and ~/.claude/settings.json cannot repair an isolation-only Agent schema. CLAUDE.md supplies instructions, not tool capabilities. The verified Claude Code 2.1.236 CLI exposes --worktree only to create a worktree; `claude agents --help` exposes no shared-checkout or isolation selector. The existing `worktree.baseRef` setting selects a base ref only after a worktree has been requested.

The required fix is therefore in the Claude/host Agent adapter or orchestration harness: it must make isolation optional and ensure omission dispatches into the parent cwd, branch, HEAD, and dirty working tree. Do not invent `isolation: "none"` in prompts or local settings.

### Harness-native executor registry

Use the harness-native discovered `code-executor` agent rather than a parallel Claude mapping in agents/registry.yaml. The registry currently maps Claude's `coder` role to `general-purpose`, while codework dispatches `code-executor`; that mapping is stale and must not drive execution.

For Claude delegated implementation, request `model: "sonnet"` explicitly. The verified local Claude configuration maps Sonnet to Defenders through `ANTHROPIC_DEFAULT_SONNET_MODEL=defenders`; do not encode a provider-specific raw model identifier in shared policy text. Any other host alias, including X-Men, requires host-level verification before use.

### Consolidation scope

The eventual policy update must cover AGENTS.md, codework, executing-plans, subagent-driven-development, writing-plans, using-git-worktrees, and finishing-a-development-branch. The unconditional worktree requirements in the execution/planning skills are incompatible with the shared-checkout default and must become explicit-authorization paths. Main-thread integrated review remains the governing review model.
