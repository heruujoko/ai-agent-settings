---
name: pr-description
description: Generate a copyable markdown PR description from branch changes
---

# PR Description Generator

Generate a professional, copyable markdown PR description by analyzing the current branch's changes since divergence from main/master.

## What This Command Does

1. **Detects the base branch** (main/master) automatically or asks user
2. **Gathers all changes** since divergence:
   - Commit history with messages
   - Changed files grouped by type
   - Diff statistics
3. **Formats as PR-ready markdown** with:
   - Summary section
   - Changes by category
   - Testing checklist
   - Verification evidence and notes

## Execution Steps

### Step 1: Determine Base Branch

Ask user if base branch is `main` or `master`, or detect automatically:

```
User, which is your base branch? (default: main)
- main
- master
- develop
- other: [specify]
```

### Step 2: Gather Git Information

Run these commands in parallel:

```bash
# Get current branch name
git rev-parse --abbrev-ref HEAD

# Get divergence point
git merge-base HEAD origin/main  # or origin/master

# Get commits since divergence
git log $(git merge-base HEAD origin/main)..HEAD --oneline --no-decorate

# Get changed files with stats
git diff --stat $(git merge-base HEAD origin/main)..HEAD

# Get file list with type indicators
git diff --name-status $(git merge-base HEAD origin/main)..HEAD
```

### Step 3: Generate Markdown Output

**CRITICAL: Output must be RAW markdown in a code block for easy copying.**

Format:

````markdown
---
## 🔔 COPY THIS FOR YOUR PR DESCRIPTION

<!-- Copy everything below this line -->

# [PR Title based on branch/commits]

## Summary
[Generate 1-2 sentence summary based on commit messages]

## Changes

### 📝 Files Changed
[Group files by type/pattern]

### 🔧 Core Changes
[Main functional changes based on commits]

### 🐛 Bug Fixes
[If any commits contain "fix", "bugfix", etc.]

### ✨ Features
[If any commits contain "feat", "add", "new"]

### 📚 Documentation
[If any docs, readme, or comment changes]

### 🎨 Styling/Refactoring
[If any style, refactor, or cleanup changes]

## Testing

- [ ] Tested locally
- [ ] All tests passing
- [ ] No console errors
- [ ] Linting passes

## Verification Evidence
<!-- See "Verification Evidence" below -->

## Notes
<!-- Any additional context for reviewers -->

---
````

### Verification Evidence

If the project has local evidence verification (a `.agi/verification/` directory, an
evidence skill such as `local-e2e-verification` or `pr-visual-evidence`, or a requirement in
`AGENTS.md` / `CLAUDE.md`), this section is mandatory. Fill it with real results from the
current commit, following the `codework` **Local Verification Evidence** gate:

- **UI changes:** local screenshots, hosted only as the project documents; otherwise list
  the local paths for the user to attach. Follow the gate's image URL format and check that
  each image renders in the PR body.
- **API or logic changes:** one block per case with the `curl` command (secrets as
  `$TOKEN` placeholders), expected result, actual status and body, and DB state for
  mutations.

If it did not run, say why. Never invent results, and only tick Testing boxes for checks
that actually ran. In a project without local verification, keep screenshots for UI changes
and otherwise drop the section.

### Step 4: Display Results

After generating, show:

1. **Raw markdown code block** (for copying)
2. **Brief summary** of what was found
3. **Copy instruction**: "Copy the markdown above and paste it into your GitHub PR description"

## File Type Grouping

When grouping changed files:

| Pattern | Category |
|---------|----------|
| `*.ts`, `*.tsx`, `*.js`, `*.jsx` | Source Code |
| `*.css`, `*.scss`, `*.css` | Styles |
| `*.test.*`, `*.spec.*` | Tests |
| `*.md`, `*.txt` | Documentation |
| `package.json`, `tsconfig.json` | Config |
| `*.yml`, `*.yaml` | CI/CD |
| `*.sql`, `migrations/` | Database |

## Commit Message Analysis

Parse commit messages to categorize:

| Keyword | Category |
|---------|----------|
| `feat`, `add`, `new` | ✨ Features |
| `fix`, `bugfix`, `hotfix` | 🐛 Bug Fixes |
| `refactor`, `refactor` | 🔨 Refactoring |
| `style`, `format` | 🎨 Styling |
| `docs`, `document` | 📚 Documentation |
| `test`, `spec` | ✅ Tests |
| `chore`, `config` | 🔧 Configuration |
| `perf`, `performance` | ⚡ Performance |
| `breaking`, `major` | 💥 Breaking Changes |

## Tips

- If branch name follows convention (e.g., `feat/add-login`), use it for PR title
- If no clear summary emerges from commits, ask user for a brief description
- Keep output concise - don't include full diffs, just summaries
- Always use raw markdown code blocks for copyability
