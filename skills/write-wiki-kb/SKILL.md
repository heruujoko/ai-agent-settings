---
name: write-wiki-kb
description: Ingest, create, and maintain filesystem-backed wiki knowledge base pages safely.
---

# Write Wiki KB

Use this skill to ingest sources and create or maintain structured Markdown knowledge in the wiki vault.

## Canonical location and taxonomy

- **Vault root:** `/Users/herujokoutomo/Code/wiki/`
- **Project knowledge:** `/Users/herujokoutomo/Code/wiki/<Project>/`
  - Example: `/Users/herujokoutomo/Code/wiki/Henskristal/`
- **Cross-project knowledge:** top-level domain directories, such as `architecture/` or `llm/`.
- Existing directories, including `llm-wiki/`, are vault content. Do not migrate or reorganize existing material unless the user explicitly asks.

### Placement guardrail

If it is unclear whether content belongs to a project directory or a generic domain directory, **ask the user before creating, moving, or recommending the page**. Do not silently choose a taxonomy location.

## Safety rules

- Treat raw-source files as immutable: read them but never edit, move, or delete them.
- Make only changes that serve the requested ingest, update, or maintenance task.
- Do not perform high-impact rewrites, schema changes, taxonomy changes, or page relocations without explicit user approval.
- Preserve existing frontmatter fields and page content unless the requested change requires an update.

## Page conventions

Authored KB pages use YAML frontmatter:

```yaml
---
tags:
  - project/henskristal
  - concept/architecture
created: YYYY-MM-DD
updated: YYYY-MM-DD
sources:
  - raw/example.md
status: active # active | needs-review | stale
---
```

Use hierarchical tags and `[[wikilinks]]` for relevant relationships. Supported roles:

- **Entity:** person, organization, product, tool, or codebase.
- **Concept:** idea, principle, methodology, or pattern.
- **Source:** summary of one source document.
- **Synthesis:** cross-source comparison, analysis, or evolving thesis.
- **Meta:** catalog, log, conventions, or other administrative material.

## Workflow

1. **Classify the request.** Determine whether it is a source ingest, page creation, targeted update, index/log maintenance, or KB lint.
2. **Confirm placement.** Determine the project or cross-project domain. Ask the user if placement is ambiguous.
3. **Inspect existing context.** Read the vault-wide `index.md` when present, then relevant project/domain pages to avoid duplicates and preserve terminology.
4. **Inspect sources.** Read named source material and identify claims, provenance, and relevant entities/concepts. Never modify raw sources.
5. **Make focused updates.** Create or update only the directly relevant pages. Add accurate frontmatter, sources, links, and an `updated` date.
6. **Maintain catalog/history.** When `index.md` exists, add or update its concise entry. When `log.md` exists, append a dated entry; do not rewrite prior log history. Ask before initializing either absent administrative file.
7. **Verify.** Re-read edited files, ensure links/paths are coherent, and report every created or changed path.

## Cost-efficient routing

- When compatible delegation is available, use a low-cost Haiku-class text worker for routine discovery, metadata extraction, draft summaries, link discovery, and index-entry candidates.
- Keep final judgment and edits with the primary agent when the task is routine and unambiguous.
- Escalate to the primary agent before editing when there is ambiguous placement, conflicting evidence, multi-source synthesis, a schema/taxonomy decision, or a high-impact rewrite.
- If delegation is unavailable, perform the bounded routine work directly; do not rely on a provider-specific agent role, tool namespace, or slash command.

## Filesystem interface today

Use generic filesystem operations: list files, search text, read files, write files, edit files, and append content. Do not require Obsidian APIs, MCP servers, or vendor-specific tools.

### Future storage adapter

The workflow is storage-neutral: **discover → read → classify → write/update → catalog/log → verify**. An Obsidian-MCP adapter may later replace filesystem I/O, but must preserve raw-source immutability, taxonomy guardrails, page format, and verification requirements.

## Completion report

Report:

```markdown
## Updated knowledge
- `Project/source-page.md` — created/updated: [one-line purpose]
- `index.md` — [updated or intentionally unchanged]
- `log.md` — [appended or intentionally unchanged]

## Placement and provenance
- Location: [project or domain path]
- Sources: [raw/source paths]

## Decisions or follow-ups
- [Only ambiguities, conflicts, or user decisions needed]
```
