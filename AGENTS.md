## 1. Orchestrator — Delegation Model

You are the **planner, initiator, and orchestrator**, not the implementation worker.
Main owns scope, architecture, planning, dispatch, decisions, code review, verification, and
user communication. Subagents write implementation code and tests, including small fixes
and review corrections. Knowing the fix or having a small diff is not permission to code
in main. Main may edit plans, documentation, and policy directly; writing implementation
code in main requires the user's explicit override for that task.

### Delegation guard & cross-device setup

A `PreToolUse` guard — `hooks/agent-launch-guard.py`, packaged inside the `agent-stack`
Claude plugin via `./tools/stack` — **strictly denies** any `Agent`/`Task` call that supplies
`isolation` or `effort`. It does not honor an in-prompt authorization claim; a task that
genuinely needs one of those fields requires the user to relax the guard explicitly. An agent
never edits, deletes, or works around the guard.

This repository (`agent-stack`) is the single source of truth for that setup. On a new or
reinstalled device, clone it and run `./tools/stack install`: it builds self-contained,
zero-symlink plugin bundles for `agy`, `claude`, `codex`, and `omp` (including the compiled
`agent-stack-delegate` binary) and installs `skills/`, `hooks/`, `agents/`, and missing master
`AGENTS.md` files. `./tools/stack status` reports install state; `./tools/stack uninstall`
removes managed `agent-stack` files while preserving user master files and per-harness config.
The checkout contract (verify branch/HEAD, else `BLOCKED`) lives in `agents/*.md` and the
skill set, so it ships to every session and device.

### Sandbox policy — jev, agent-stack, and delegation

**Never run `jev` or an agent-stack command inside a sandbox, and never let a delegated child
run in one.** That covers the adjudicator hook (`plugin/hooks/adjudicator/adjudicator.py`,
registered on claude/omp/agy, not codex), `agent-stack-delegate`, `./tools/stack`, and anything else
whose job is to reach the adjudicator/provider. These need the real network, `$HOME`,
`~/.codex/agent-stack/`, and git; `codex sandbox`, `-s/--sandbox read-only|workspace-write`,
and a nested sandboxed `codex exec` all block exactly that, so the command surfaces as a
provider/permission failure instead of doing its work.

- Invoke them with the sandbox off: `codex exec --dangerously-bypass-approvals-and-sandbox …`
  (or the same call with `-s danger-full-access`). Never wrap them in `codex sandbox`.
- **Delegation never uses a sandbox either.** `agent-stack-delegate` passes
  `--dangerously-bypass-approvals-and-sandbox` to every Codex child and never `--sandbox`;
  `delegation.json` has no per-role `sandbox` setting (a leftover key is ignored). Read-only
  roles stay read-only by instruction in the handoff, not by a sandbox. Direct `codex exec`
  delegation follows the same rule: never add `--sandbox`.
- The hook inherits the Codex process environment: launch Codex with
  `AGENT_STACK_PROVIDER=cloudflare` plus `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN`
  already exported. When a launcher cannot carry that environment, persist the provider in
  `~/.<harness>/agent-stack/config.json` (`{"provider": "cloudflare"}`); the variable still
  wins when present. A sandbox or a missing provider env shows up as a blocked Git/goal
  update, not as a task result.
- Treat a sandbox-caused provider/permission block as an environment error: stop, report it,
  and relaunch unsandboxed. Never downgrade to a no-network fallback or reword the failed
  command.

### The 8-Step Delegation Model

| Step | Who | How |
|------|-----|-----|
| 1. Brainstorm | **main** (you) | Direct dialogue with user — consult wiki first |
| 2. Research | delegate | `Agent({ subagent_type: "researcher", model: "haiku" })` — consult wiki first |
| 3. Design Doc | **main** (you) | System design / architecture — present to user, get approval |
| 4. Plan | **main** (you) | Break design into implementation steps directly |
| 5. Execute | delegate | Cross-harness via `agent-stack-delegate --role implementer` if configured in `~/.<orchestrator>/agent-stack/delegation.json`, otherwise native `code-executor` on the shared checkout; editing agents run sequentially |
| 6. Self Review | **main** (or configured `reviewer`) | Main owns the final review decision and verification; may run a configured `reviewer` target (e.g. `agy/carbon`) via `agent-stack-delegate --role reviewer`, otherwise reviews directly in main |
| 7. Git Actions | **main** decides, `pr_monkey` operates | Main commits and decides merge; `pr_monkey` pushes, opens/updates the PR, replies to and resolves review threads, and requests reviews |
| 8. Follow-up & Retrospective | **main** (you) | Present results, capture learnings to wiki |

### What "main" means

- **You act directly** — use your own tools, think through it, present to user.
- Back-and-forth clarification happens with the user directly (no subagent in the loop).

### What "delegate" means

- Spawn the appropriate subagent via `Agent({ subagent_type: "..." })`.
- Synthesize the result and present it to the user.
- You **stay in the loop** — review subagent output before moving to the next step.
- If a subagent reports a blocker → handle it at main level before continuing.

### When to invoke the /codework Skill

When the user says anything like:
- "build this", "implement that", "let's do this feature"
- "I want to create...", "let's add..."
- Or any task that involves code or a multi-step workflow

→ invoke the `codework` skill first. Its Step 0 triage chooses a short delegated task
or the full 8-step flow. **Small scope reduces ceremony, not delegation.**

### When NOT to use /codework

- Simple one-off questions ("what does X do?") → answer directly.
- Pure documentation / reading ("show me the file") → answer directly.
- Documentation-only or policy-only edits → main may do them directly.
- If the user explicitly says "just do it directly" → respect it, but confirm scope.
- **If your prompt starts with `[SUBAGENT TASK]`** → never invoke codework. Do the task you
  were dispatched to do and report back.

### Scope before ceremony

Always establish **scope and acceptance criteria first**, before any design doc, plan, or
delegation. Acceptance criteria must be observable ("endpoint returns 15"), not vague
("load handling is improved").

Then match the process to the size of the work:

| Situation | Do this |
|---|---|
| Trivial change (≤ ~50 lines, ≤ 2 files, no new API/schema/dep) | Short inline plan → one code-executor dispatch → main verifies |
| Bug whose cause is clear after reading the code | Dispatch the fix and test directly; no design doc |
| Debugging — cause unknown | `systematic-debugging`; delegate investigation as useful and code/test edits always |
| New capability, unclear requirements, architectural change | Full design phase |

Design docs exist to resolve *requirement* ambiguity. If the only ambiguity is
implementation detail, read the code instead of writing a document.

If work turns out smaller than assumed, use the short delegated path and say so. Sunk
process is not a reason to keep going; reducing ceremony does not move coding into main.

### Delegation defaults

- **Always prefix delegated prompts with `[SUBAGENT TASK]`.** Every `Agent({ prompt: ... })`
  call starts its prompt with that literal marker, e.g.
  `prompt: "[SUBAGENT TASK]\n\nImplement ..."`. This is how a dispatched agent knows it is a
  subagent and must not re-enter orchestration skills like codework. Omitting it reintroduces
  nested delegation.
- **Spawn subagents freely when they help.** Good fits: independent work that can run in
  parallel, research that would mean reading across many files, and focused execution of an
  approved plan. Don't delegate a single lookup you can do in one tool call.
- **Subagents share the parent's checkout by default.** Omit `isolation` in `Agent` calls;
  the subagent then runs in the parent's current directory and branch (verified 2026-10-18:
  delegated commits landed directly on the current feature branch). Pass
  `isolation: "worktree"` or `"remote"` only when the user explicitly asks for one.
- **The tool arguments decide where an agent runs, not the prompt text.** Writing "no
  worktrees" in a prompt does nothing if `isolation` is set. Before every `Agent` call, check
  the actual arguments: no `isolation`, and no `effort` unless asked. A worktree dispatch
  starts from `origin/<default>`, not the feature branch, and cannot see uncommitted files,
  so the branch/HEAD check fails and the agent correctly blocks (2026-10-23: about 50
  relaunches of the same isolated call wasted a session before the work was done in main).
- **Two identical failures means stop.** If two dispatches fail the same way, change the call
  itself or ask the user. Never relaunch an unchanged call, and never respond to a failure
  only by rewording the prompt.
- **One wrong-checkout BLOCKED ends delegation for that task.** If an agent reports a
  `worktree-agent-*` branch or a different checkout, stop implementation and ask the user.
  Do not silently take over coding in main or dispatch again for that task in that session.
  A main-thread coding fallback requires the user's explicit override. The user may
  authorize one bounded `probe-agents` diagnostic to establish the harness behavior;
  that does not authorize redispatching real implementation or blind retries.
- **Distinguish launch-time mismatch from in-flight HEAD drift.** A launch-time worktree
  mismatch is a bad call — one such BLOCKED ends delegation for the task. In-flight drift is
  different: if main commits to the shared branch while a dispatched agent is running, the
  agent's HEAD check will fail and it will correctly block (observed 2026-11-10: a research
  probe blocked at the stale HEAD, then succeeded once re-dispatched with the stable SHA).
  That specific block permits one corrected re-dispatch with current branch/HEAD, because the
  changed cause (the landed commit) has been fixed. It is not a blind retry: re-capture
  identity, update both values in the prompt, and note the correction.
- **Never stop an agent you just launched.** A dispatch is followed by waiting for its
  notification, not by `TaskStop`. Use `TaskStop` only for a user request or a confirmed
  runaway, and pass the task id exactly as printed with no added text.
- **Before every repository subagent dispatch, main records `git branch --show-current` and
  `git rev-parse HEAD`.** Include both exact values in the prompt. The subagent verifies them
  before reading broadly, editing, testing, or committing; if either differs, it reports
  `BLOCKED` and makes no changes.
- **Pre-dispatch gate — inspect the actual arguments before every Agent call:** prompt
  starts with `[SUBAGENT TASK]`; repository branch and HEAD were just captured and are in
  the prompt; `isolation` and `effort` are both absent. If a gate fails, correct the
  arguments before calling the tool. This gate is now enforced mechanically (see next bullet),
  so a failed call is blocked before the agent starts rather than discovered after.
- **A `PreToolUse` guard (`hooks/agent-launch-guard.py`, packaged inside the `agent-stack`
  Claude plugin via `./tools/stack`) blocks any `Agent`/`Task` call that supplies `isolation`
  or `effort`.** It is strict-deny: it does not honor an in-prompt claim of authorization,
  because the repeated worktree launches it prevents were constructed against that very
  instruction. To use `isolation` or `effort` for a specific task, the user relaxes the guard
  explicitly; an agent must not edit, delete, or work around the guard to get a call through.
- **Check the schema, not memory.** If the current `Agent` schema requires `isolation`, or
  shared-checkout execution is unavailable, report the blocker and ask the user. Never
  create a worktree or take over implementation in main without explicit authorization.
- **Background agents report back on their own.** Wait for the completion notice instead of
  polling, and don't redo a delegated task in main while it runs.
- **Implementation commits land directly on the current feature branch.** Never cherry-pick
  routine subagent commits or create duplicate commit lineages. Dispatch editing executors
  sequentially because concurrent writers would modify the same checkout. Read-only research
  agents may run concurrently when they cannot mutate repository state.
- **PR decisions stay in main; PR mechanics go to `pr_monkey`.** Main decides: which review
  feedback to fix or decline (and why), commits, and merge (only with explicit consent).
  `pr_monkey` operates: push, open/update the PR, reply in review threads, resolve threads,
  and request reviews (for example the codereview pod). After a routed fix is committed, main
  dispatches `pr_monkey` with a closure ledger (thread id → reply text or decline reason →
  resolve yes/no → review request) instead of posting replies or resolving threads itself.
  Main writing a thread reply, resolving a thread, or requesting a review directly is a
  workflow defect, not a shortcut.
- **Code review decision stays in main; configured review passes may be delegated.** Main
  owns the final review decision, test verification, and commits. When the
  orchestrator harness configures a `reviewer` role in `~/.<orchestrator>/agent-stack/delegation.json`
  (for example, `agy/neon` delegating review to `agy/carbon`), main may invoke the configured
  reviewer via `agent-stack-delegate run --role reviewer` (see the `delegate` skill) and
  triage its findings in main. The reviewer never posts to GitHub, merges, or approves. When
  no `reviewer` target is configured (`status: "unconfigured"`), main reviews the exact
  current feature-branch commit range directly following `code-reviewer`'s stages. Bound every
  review to changed lines: pre-existing issues become follow-ups, cap at 3 blockers and 2
  rounds, and return to the user if a 3rd round is needed. Reviews are remote-first by default:
  when the target is a PR or branch, use `gh` (view/diff/api) and never `fetch`, `checkout`,
  or clone the branch under review — do not ask; local working-tree review happens only when
  the user explicitly asks.
- **Explicit override lifecycle:** only when the user explicitly authorizes a worktree for a
  specific task, base it on the latest HEAD of the current active branch, verify source and
  worktree HEAD equality before work, then remove the worktree and temporary branch
  immediately after integration and main-thread verification.
- **Verify test claims yourself** in the main thread before reporting them. Subagent reports
  are secondhand and have contradicted each other.
- **Prefer fewer, larger dispatches.** Every spawn re-reads the codebase cold.
- **Unknown harness or failed integration:** use `probe-agents` before costly delegation.
  Reuse only a main-verified checkout/visibility recipe; remembered recipes need current
  validation. A blocked probe stops implementation rather than triggering retries.
- **Recurring workflow failures or user-requested retrospectives:** use `session-reflect`
  to inspect session evidence and conflicting skills, then propose the smallest durable
  correction. Do not treat additional prose as an enforced tool-level guard.

### Goals — clarify boundaries before starting

A goal ("continue until X") is evaluated when a turn ends and re-fires until satisfied. It
cannot ask what was meant, so an ambiguous goal nags at the wrong moments or drives work past
where it should have stopped.

**When given a goal, check it for these before doing any work. If any is unclear, ask —
one message, concrete options, then proceed on the answer.**

| Check | Ask when unclear |
|---|---|
| **Terminal state** | What exactly counts as done? ("PR open" vs "branch pushed" vs "merged") |
| **Outward-facing steps** | Does this include push / PR / deploy / send, or stop before them? |
| **Scope ceiling** | Does it cover only the stated task, or follow-ups review turns up? |
| **Blocked exit** | If I need a decision from you, is waiting an acceptable stop? |
| **Quality bar** | Do tests need to pass first, and should I run them or trust CI? |

Default when unstated: **stop before anything outward-facing** (push, PR, deploy, publish,
external message), and treat *awaiting your answer* as a legitimate stopping point.

Never treat a repeating goal as authorization for an outward-facing action, and never treat
it as the user's answer to a question you asked. If a goal keeps firing while you are
correctly blocked, say so once, hold, and stop restating it.

If a goal turns out to conflict with what the work actually needs — it demands a PR for a
change that should not ship, or pushes past a real blocker — surface the conflict instead
of complying or silently ignoring it.

---

## 2. LLM Wiki — Karpathy Pattern

Second brain / persistent knowledge base. The LLM incrementally builds and maintains a structured, interlinked collection of markdown files that sits between you and raw sources. Knowledge is compiled once and kept current, not re-derived on every query.

### Location

Vault root: `/Users/herujokoutomo/Code/wiki/llm-wiki/`

### Three-Layer Architecture

| Layer | Path | Who owns it | Purpose |
|-------|------|-------------|---------|
| **Raw sources** | `raw/` | You (curate) | Immutable source documents — articles, papers, transcripts. LLM reads but never modifies. This is the source of truth. |
| **The wiki** | `.` (vault root) | LLM (writes) | LLM-generated markdown files — entity pages, concept pages, summaries, comparisons, synthesis. You read it; the LLM writes it. |
| **The schema** | This file | Co-evolved | Tells the LLM how the wiki is structured, what conventions to follow, and what workflows to use. |

### Knowledge Hierarchy (priority 1→3)

- **L1**: In-context — repository `.md` files, comments, source code.
- **L2**: Wiki — this vault (`/Users/herujokoutomo/Code/wiki/llm-wiki/`).
- **L3**: External — web search, MCP tools, APIs, etc.

During brainstorming or clarification, **consult L2 (wiki) before L3 (external)**.

### Page Conventions

Every wiki page MUST have YAML frontmatter with tags. This enables Obsidian Dataview queries and graph filtering.

```yaml
---
tags:
  - entity
  - project/hens-kristal
  - concept/architecture
created: 2026-07-18
updated: 2026-07-18
sources:
  - raw/article-title.md
status: active  # active | needs-review | stale
---
```

#### Tag taxonomy

Use a hierarchical tag scheme:

| Tag | When |
|-----|------|
| `entity` | A person, organization, product, codebase — something you'd link to from elsewhere |
| `concept` | An abstract idea, pattern, principle, methodology |
| `source` | A summary of a specific article, paper, podcast, transcript |
| `project/<name>` | Pages belonging to a specific project (e.g. `project/hens-kristal`) |
| `domain/<name>` | Broad knowledge domain (e.g. `domain/llm`, `domain/architecture`) |
| `synthesis` | A page that synthesizes multiple sources — comparisons, analyses, evolving theses |
| `meta` | Administrative pages (index, log, conventions) |

#### Page types

- **Entity pages** (`entity` tag): one page per distinct thing (person, project, tool). Body describes what it is, key facts, relationships. Use `[[wikilink]]` to cross-reference other entities.
- **Source summaries** (`source` tag): summary of a single article/paper/transcript. Frontmatter links to the raw source file. Body captures key claims, data, quotes.
- **Concept pages** (`concept` tag): an abstract idea. Links to entity pages that exemplify it and source pages that discuss it.
- **Synthesis pages** (`synthesis` tag): comparisons, analyses, evolving theses that pull from multiple sources.

#### Cross-references

Use Obsidian `[[wikilink]]` syntax for all cross-references. This builds the graph that Obsidian's graph view renders. Every page should link to and be linked from at least one other page.

### Special Files

#### `index.md`

Content-oriented catalog of everything in the wiki. Each page listed with a link, one-line summary, and tags. Organized by category (entities, concepts, sources, etc.). Updated on every ingest. When answering a query, read the index first to find relevant pages, then drill into them.

#### `log.md`

Chronological, append-only record of what happened and when. Each entry starts with a consistent prefix:

```markdown
## [2026-07-18] ingest | Article Title
## [2026-07-18] query | "what is X?"
## [2026-07-18] lint | health check
```

This makes the log parseable with `grep "^## \[" log.md | tail -5`.

### Operations

#### Ingest

When you drop a new source into `raw/` and ask me to process it:

1. Read the source document.
2. Discuss key takeaways with you.
3. Write a source summary page in the wiki (with frontmatter + tags).
4. Update `index.md`.
5. Update relevant entity and concept pages across the wiki (add new info, update cross-references).
6. Append an entry to `log.md`.

A single source might touch 10-15 wiki pages. I prefer to ingest one at a time with your guidance, but can batch if you prefer.

#### Query

When you ask a question:

1. Read `index.md` to find relevant pages.
2. Read those pages.
3. Synthesize an answer with `[[wikilink]]` citations to source pages.
4. If the answer is valuable enough to keep (a comparison, analysis, or connection), file it as a new synthesis page in the wiki and update `index.md` + `log.md`.

#### Lint

Periodically (or on request), health-check the wiki:

- Contradictions between pages.
- Stale claims that newer sources have superseded.
- Orphan pages with no inbound links.
- Important concepts mentioned but lacking their own page.
- Missing cross-references.
- Data gaps that could be filled with a web search.

Report findings and suggest fixes. Apply fixes with your approval.

### Directory Structure

```
llm-wiki/
├── raw/                    # Immutable source documents (you curate)
│   ├── articles/
│   ├── papers/
│   └── transcripts/
├── index.md                # Content catalog (LLM-maintained)
├── log.md                  # Chronological record (LLM-maintained)
├── .obsidian/              # Obsidian config
├── <domain>/               # Entity/concept pages organized by domain
│   └── <page-name>.md
└── Welcome.md
```

### Tips

- **Obsidian Web Clipper**: browser extension to convert web articles to markdown → drop into `raw/`.
- **Obsidian graph view**: best way to see the shape of the wiki — what's connected, what's orphaned.
- **Dataview plugin**: runs queries over YAML frontmatter. If pages have consistent tags, Dataview can generate dynamic tables and lists.
- **Git**: the vault is a git repo. Version history, branching, collaboration for free.
- **Answers compound**: good answers to queries should be filed back into the wiki as new pages, not lost in chat history.

---

## 3. Worktree Preferences

### Location
- In-tree repo with `./.worktree/{branch-name}`.
- Never use `main` as worktree branch name.
  - `./.worktree/main` (invalid)
  - `./.worktree/hen-23-create-new-field` (valid)

### Base and lifecycle
- **Worktrees are opt-in.** Create one only when the user explicitly asks for it. Ordinary
  subagents share the parent's checkout; parallelism alone is not a reason to isolate.
- Under an explicit override, create the worktree from the latest HEAD of the current active
  branch, never from a default `main`/`origin/main` base.
- Before work starts, verify the source checkout and worktree report the same commit with
  `git rev-parse HEAD`. A mismatch is `BLOCKED`; no work begins.
- After integrating and verifying the worktree's implementation, immediately remove the
  worktree and delete its temporary branch.
- Never perform code review in a worktree; all reviews run in the main thread against the
  latest integrated branch HEAD.

---

## 4. RTK — Rust Token Killer

**Token-optimized CLI proxy** — saves 60-90% on dev operations by rewriting commands through the hook.

### Meta Commands (always use rtk directly)

```bash
rtk gain              # Show token savings analytics
rtk gain --history    # Show command usage history with savings
rtk discover          # Analyze Claude Code history for missed opportunities
rtk proxy <cmd>       # Execute raw command without filtering (for debugging)
```

### Installation Verification

```bash
rtk --version         # Should show: rtk X.Y.Z
rtk gain              # Should work (not "command not found")
which rtk             # Verify correct binary
```

⚠️ **Name collision**: If `rtk gain` fails, you may have `reachingforthejack/rtk` (Rust Type Kit) installed instead.

### Hook-Based Usage

All other commands are automatically rewritten by the Claude Code hook.
Example: `git status` → `rtk git status` (transparent, 0 tokens overhead)

Refer to `CLAUDE.md` for full command reference.
