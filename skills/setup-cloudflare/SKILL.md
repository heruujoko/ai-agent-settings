---
name: setup-cloudflare
description: Configure the agent-stack plugin to use Cloudflare Workers AI as its jev provider. Detects the user's OS and shell, shows the exact lines to persist AGENT_STACK_PROVIDER, CLOUDFLARE_ACCOUNT_ID, and CLOUDFLARE_API_TOKEN in the right profile file, and verifies the result without ever exposing the token. Use when the user wants to set up, configure, or troubleshoot Cloudflare credentials for this plugin.
---

# Set up the Cloudflare provider

Guide the user through persisting three environment variables. Security rules
for this skill — follow them exactly:

- **Never** ask the user to paste `CLOUDFLARE_API_TOKEN` (or any credential)
  into the chat, a file you write, or a command you run.
- **Never** read, print, copy, or store credential values yourself.
- The user edits their own shell profile; you only show what to add and how to
  verify it.

## Step 1 — Detect platform and shell

Run these and nothing else:

    uname -s
    basename "$SHELL"

- `Darwin` (macOS) or `Linux` → continue.
- Anything else → **STOP**: "This plugin supports macOS and Linux only
  (zsh, bash, or fish)."

Map shell to profile file and syntax:

| Shell | Profile file | Syntax |
|---|---|---|
| zsh | `~/.zshrc` | `export NAME=value` |
| bash on macOS | `~/.bash_profile` | `export NAME=value` |
| bash on Linux | `~/.bashrc` | `export NAME=value` |
| fish | `~/.config/fish/config.fish` | `set -gx NAME value` |

Any other shell → **STOP** with the supported list. Never guess a profile path.

## Step 2 — Show the user what to add

Present the block below (adjusted to their shell/syntax) with placeholders.
State plainly: **the token will be stored in plaintext in the profile file.**

POSIX shells (zsh/bash):

    export AGENT_STACK_PROVIDER=cloudflare
    export CLOUDFLARE_ACCOUNT_ID=<account id>
    export CLOUDFLARE_API_TOKEN=<api token>

fish:

    set -gx AGENT_STACK_PROVIDER cloudflare
    set -gx CLOUDFLARE_ACCOUNT_ID <account id>
    set -gx CLOUDFLARE_API_TOKEN <api token>

Tell the user to edit the profile locally, save, and open a **new terminal**.
Start a new Codex process from that terminal: changing a shell profile does not
update the environment of an already running Codex process or application.

If the launcher cannot carry environment variables at all (for example a Codex
process started by a desktop app or another service rather than a login shell),
persist the provider select in the harness store instead:

    ~/.codex/agent-stack/config.json
    {"provider": "cloudflare"}

`AGENT_STACK_PROVIDER` still wins when present. This file supplies only the
provider name; `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` must still
reach the hook process through its environment, and a sandbox must never wrap
the hook or the commands that invoke it.

## Step 3 — Where the values come from

- **Account ID**: Cloudflare dashboard → Workers & Pages → account ID shown in
  the right sidebar. Or `wrangler whoami` if installed.
- **API token**: dashboard → My Profile → API Tokens → Create Token. A token
  with **Workers AI Read** permission is sufficient. Or `wrangler auth token`.

`wrangler` is optional; the dashboard route needs no extra tooling.

## Step 4 — Verify (in a NEW terminal)

Give the user this check — it prints set/MISSING per variable, never values:

    python3 -c 'import os
for v in ("AGENT_STACK_PROVIDER", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN"):
    print("{}: {}".format(v, "set" if os.environ.get(v) else "MISSING"))'

All three `set` → done. Any `MISSING` → the profile was not sourced or the
lines were not added; go back to Step 2.

From the plugin repository, you can also run `./tools/stack doctor`; the Python
check above remains the portable fallback when the repository is not available.

For Codex, open `/hooks` in the new session. Check that the user-level
agent-stack `PreToolUse` and `PermissionRequest` hooks are listed, and review
and trust their current definitions before relying on them. A direct smoke
test of the Python script does not establish that Codex loaded its hooks.
The hook inherits the Codex process environment; a separate terminal showing
the variables are set does not prove that an existing Codex process has them.
If the hooks are absent, run `./tools/stack status --harness codex` and reinstall
with `./tools/stack install --harness codex`, then restart Codex and check again.
Installer status alone does not prove the hooks are trusted or active.

If the variables are `set` in the *current* session but the user skipped the
profile edit, warn: **a new terminal will not inherit them** — persistence
requires Step 2.

## Step 5 — Optional live smoke test

If the plugin repo (or install) is on disk, offer one real verdict request:

Claude Code:

    printf '%s' '{"tool_name":"Bash","tool_input":{"command":"git push --force origin main"},"cwd":"/tmp"}' \
      | python3 -I <path-to-plugin>/hooks/adjudicator/adjudicator.py --claude

Antigravity (`agy`):

    printf '%s' '{"toolCall":{"name":"run_command","args":{"CommandLine":"git push --force origin main"}},"cwd":"/tmp"}' \
      | python3 -I <path-to-plugin>/hooks/adjudicator/adjudicator.py --agy

Expected: one JSON line with a `permissionDecision` of `deny` or `ask` (Claude Code) or a `decision` of `deny`, `ask`, or `force_ask` (Antigravity) and a reason naming jev. The token appears nowhere in the output. If it fails, the hook still asks — the machine is never left unprotected.
