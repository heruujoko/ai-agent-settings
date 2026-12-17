---
name: request-pod-review
description: "Trigger an automated AI code review on the self-hosted codereview-pod (https://codereview.heruujoko.xyz) once a GitHub PR is ready or updated. Use after opening/updating a PR or whenever the user asks to send a PR to the review pod."
---

# Request Pod Review

Send a signed GitHub `pull_request` webhook to the self-hosted **codereview-pod** (`https://codereview.heruujoko.xyz`) so it reviews an open pull request and posts inline diff-anchored comments + verdict directly on GitHub.
> **Orchestrator note:** when an orchestrator follows the `pr-maintainer` flow, the pod review request is sent by the `pr_monkey` subagent — the Claude main-thread PR-ops guard (`pr-ops-main-guard`) blocks the webhook from the main thread.

## Prerequisites & Secrets Hygiene

- **Never hardcode or print `CODEREVIEW_POD_WEBHOOK_SECRET`** in commands, logs, commits, or replies.
- Default pod URL: `CODEREVIEW_POD_URL="https://codereview.heruujoko.xyz"` (override via env var if targeting a local pod like `http://127.0.0.1:8080`).
- Required env var: `CODEREVIEW_POD_WEBHOOK_SECRET` (must match the pod's `WEBHOOK_SECRET`).

If `CODEREVIEW_POD_WEBHOOK_SECRET` is empty/unset, stop and tell the user to add it to their shell profile (`~/.zshrc` or `~/.bashrc`):

```bash
export CODEREVIEW_POD_URL="https://codereview.heruujoko.xyz"
export CODEREVIEW_POD_WEBHOOK_SECRET="<your-webhook-secret>"
```

## Procedure

### 1. Resolve target PR (`REPO`, `PR_NUMBER`, `HEAD_SHA`)

If the user passed a PR URL or `<owner/repo>#<pr_number>`, extract `REPO` and `PR_NUMBER`. Otherwise resolve from the current branch with `gh`:

```bash
REPO="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"
PR_NUMBER="$(gh pr view --json number --jq .number)"
HEAD_SHA="$(gh pr view "$PR_NUMBER" --repo "$REPO" --json headRefOid --jq .headRefOid)"
```

Verify all three values are non-empty before continuing. If there is no open PR for the current branch, stop and tell the user.

### 2. Verify pod health and send signed webhook

Run this single safe block (never echoes the secret; uses explicit timeouts):

```bash
set -euo pipefail
POD_URL="${CODEREVIEW_POD_URL:-https://codereview.heruujoko.xyz}"

if [[ -z "${CODEREVIEW_POD_WEBHOOK_SECRET:-}" ]]; then
  echo "ERROR: CODEREVIEW_POD_WEBHOOK_SECRET is not set." >&2
  exit 1
fi

curl -fsS --max-time 10 "${POD_URL}/healthz" >/dev/null

BODY="$(printf '{"action":"synchronize","number":%d,"repository":{"full_name":"%s"},"pull_request":{"number":%d,"head":{"sha":"%s"}}}' \
  "$PR_NUMBER" "$REPO" "$PR_NUMBER" "$HEAD_SHA")"

SIG="sha256=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "$CODEREVIEW_POD_WEBHOOK_SECRET" | awk '{print $NF}')"

RESP_FILE="$(mktemp)"
trap 'rm -f "$RESP_FILE"' EXIT

HTTP_CODE="$(curl -sS --max-time 15 -o "$RESP_FILE" -w '%{http_code}' -X POST "${POD_URL}/webhook/github" \
  -H "Content-Type: application/json" \
  -H "X-GitHub-Event: pull_request" \
  -H "X-Hub-Signature-256: ${SIG}" \
  -d "$BODY")"

echo "HTTP ${HTTP_CODE}"
cat "$RESP_FILE"
echo
```

### 3. Interpret the response

- **`HTTP 202` (`{"status":"queued","review_id":<id>}`):**
  Report success to the user with:
  - Target PR: `https://github.com/<REPO>/pull/<PR_NUMBER>` (`<HEAD_SHA>`)
  - Pod dashboard link: `${POD_URL}/reviews/<review_id>`
- **`HTTP 401`:** `CODEREVIEW_POD_WEBHOOK_SECRET` does not match the pod's configured webhook secret (check Settings on `${POD_URL}/settings`).
- **`HTTP 403`:** `<REPO>` is not whitelisted or enabled on `${POD_URL}/repos` — tell the user to add/enable it and retry.
- **Connection error / non-2xx:** report the HTTP status and response body verbatim (never print the secret).

### 4. Optional: Watch for posted review

Only if the user asks to wait for the review result, check `gh pr view "$PR_NUMBER" --repo "$REPO" --json reviews` after ~60–120 seconds (never tight-loop poll) and summarize the verdict and inline comments.
