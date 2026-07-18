---
name: consult-wiki-kb
description: Read-only retrieval and synthesis from the filesystem-backed wiki knowledge base.
---

# Consult Wiki KB

Use this skill to answer questions from the persistent wiki knowledge base without modifying the vault.

## Canonical location and taxonomy

- **Vault root:** `/Users/herujokoutomo/Code/wiki/`
- **Project knowledge:** `/Users/herujokoutomo/Code/wiki/<Project>/`
  - Example: `/Users/herujokoutomo/Code/wiki/Henskristal/`
- **Cross-project knowledge:** top-level domain directories, such as `architecture/` or `llm/`.
- Existing directories, including `llm-wiki/`, are vault content. Do not move, rename, or infer a migration as part of a consult request.

## Read-only contract

Do not create, edit, move, delete, or otherwise mutate vault files. If the user asks to preserve a useful answer, suggest invoking `write-wiki-kb`.

## Workflow

1. **Clarify scope when needed.** Identify the project, domain, concept, or source being requested. If the request could refer to multiple projects, ask which project to prioritize.
2. **Start with the catalog.** Read `/Users/herujokoutomo/Code/wiki/index.md` when it exists. If it does not, say so and search the relevant project/domain directory directly.
3. **Discover narrowly.** List or search filenames and text under the most likely project or domain paths. Prefer targeted search over broad vault scans.
4. **Read the evidence.** Read the minimum relevant pages, including linked source summaries or raw sources only when needed to verify a claim.
5. **Synthesize faithfully.** Separate:
   - documented facts,
   - inference or recommendation,
   - missing evidence, and
   - conflicting claims.
6. **Cite the vault.** Give vault-relative source paths and use `[[wikilinks]]` where they make navigation useful.

## Cost-efficient routing

- When compatible delegation is available, use a low-cost Haiku-class text worker for routine file discovery, extraction, and concise page summaries.
- Keep the final answer with the primary agent when evidence is straightforward.
- Escalate to the primary agent before drawing conclusions when sources conflict, the task requires substantial cross-source synthesis, a taxonomy decision is involved, or confidence is low.
- If delegation is unavailable, perform the bounded discovery/read task directly; do not fail because a particular agent provider or role is unavailable.

## Filesystem interface today

Use generic filesystem operations: list files, search text, read files, and inspect links. Do not require Obsidian APIs, MCP servers, provider-specific tool names, or slash commands.

### Future storage adapter

The knowledge workflow is intentionally storage-neutral: **discover → read → synthesize**. An Obsidian-MCP adapter may later replace the filesystem I/O layer, but must preserve this taxonomy, read-only guarantee, and evidence-handling workflow.

## Response shape

Use this compact structure unless the user asks otherwise:

```markdown
## Answer

[Direct answer, with certainty appropriately qualified.]

## Evidence
- [[Page Name]] — `Project/page.md`: [relevant point]
- `domain/other-page.md`: [relevant point]

## Gaps or conflicts
- [Only when applicable]
```
