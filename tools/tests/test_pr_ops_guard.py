#!/usr/bin/env python3
"""Tests for the Claude main-thread PR operations guard."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

GUARD = Path(__file__).resolve().parents[2] / 'hooks' / 'pr-ops-main-guard.py'

POD_WEBHOOK_BLOCK = '''set -euo pipefail
POD_URL="${CODEREVIEW_POD_URL:-https://codereview.heruujoko.xyz}"
RESP_FILE="$(mktemp)"
HTTP_CODE="$(curl -sS --max-time 15 -o "$RESP_FILE" -w '%{http_code}' -X POST "${POD_URL}/webhook/github" \\
  -H "Content-Type: application/json" \\
  -H "X-GitHub-Event: pull_request" \\
  -H "X-Hub-Signature-256: ${SIG}" \\
  -d "$BODY")"
echo "HTTP ${HTTP_CODE}"
cat "$RESP_FILE"'''


def run(payload, *args):
    return subprocess.run([sys.executable, '-I', str(GUARD), *args],
                          input=payload, text=True, capture_output=True)


class TestPrOpsGuard(unittest.TestCase):
    writes = (
        'gh api repos/o/r/pulls/20/comments/123/replies -f body=hello',
        'gh api graphql -f query="mutation { resolveReviewThread(input:{}) { clientMutationId } }"',
        'gh api graphql -f query="mutation { unresolveReviewThread(input:{}) { clientMutationId } }"',
        'gh api graphql -f query="mutation { addPullRequestReviewThreadReply(input:{}) { clientMutationId } }"',
        'gh api graphql -f query="mutation { addPullRequestReviewComment(input:{}) { clientMutationId } }"',
        'gh api graphql -f query="mutation { requestReviews(input:{}) { clientMutationId } }"',
        'gh pr comment 20 -b hello', 'gh pr review 20 --approve',
        'gh pr edit 20 --add-reviewer bob',
        'gh api repos/o/r/pulls/20/requested_reviewers -f reviewers[]=bob',
        'curl https://example.com/webhook/github',
        'echo hi && gh\n pr\t comment 20 -b hi',
        'gh api repos/o/r/pulls/20/comments -f body=hello',
        'gh api repos/o/r/pulls/$PR/comments/123/replies -f body=hello',
        'gh api repos/o/r/pulls/comments/123 -f body=hello',
        'gh api repos/o/r/pulls/comments/123/replies -f body=hello',
        'gh api repos/o/r/pulls/20/reviews -f event=APPROVE',
        'gh api repos/o/r/pulls/20/reviews/123/dismissals -f message=no',
        'gh api repos/o/r/pulls/20/comments/123 -X PATCH -f body=hello',
        'gh api repos/o/r/pulls/20/comments/123 -X DELETE',
        'gh api repos/o/r/pulls/20/comments/123 --method=DELETE',
        'gh api --method POST repos/o/r/pulls/20/comments -f body=hello',
        'gh api repos/o/r/pulls/20/comments -f body=hello | jq .',
        'gh api graphql -F query=@mutation.graphql',
        'gh api graphql --input query.json',
        'gh api graphql -f query="$MUTATION"',
        'gh api graphql -f query=$(cat mutation.graphql)',
        'gh pr edit 20 --body "a&b" --add-reviewer bob',
        'gh pr edit 20 --remove-reviewer bob',
        'gh pr edit 20 --body "a&b" \\\n  --add-reviewer bob',
        'echo x; gh pr review 20 --approve',
        'gh api --method POST graphql -f query=\'mutation{resolveReviewThread(input:{})'
        '{clientMutationId}}\'',
        'gh api -H \'X: y\' graphql -f query=\'mutation{resolveReviewThread(input:{})'
        '{clientMutationId}}\'',
        'gh api graphql -f query=\'mutation{addPullRequestReview(input:{}){clientMutationId}}\'',
        'gh api graphql -f query=\'mutation{submitPullRequestReview(input:{}){clientMutationId}}\'',
        'gh api graphql -f query=\'mutation{deletePullRequestReviewComment(input:{}){clientMutationId}}\'',
        'gh api graphql -f query=\'mutation Foo($id:ID!){someNewThing(id:$id){id}}\'',
        'gh api graphql -f query=\'mutation{someNewThing(input:{}){id}}\'',
        'gh api repos/o/r/pulls/20/comments -fbody=hello',
        'gh api graphql -Fquery=@m.graphql',
        'gh api graphql -fquery=$(cat m)',
        'gh api -X GET repos/o/r/pulls/20/comments --input body.json',
        'gh api -X GET repos/o/r/pulls/20/comments -f per_page=1'
        ' && gh api repos/o/r/pulls/20/comments -f body=x',
        'gh api repos/o/r/pulls/20/comments -f body=x; echo ok',
        'gh api repos/o/r/pulls/20/comments 2>&1 -f body=x',
        'gh api repos/o/r/pulls/20/comments &>/dev/null -f body=x',
        'gh api repos/o/r/pulls/20/comments >&2 -f body=x',
        'gh api graphql -f query=\'\nmutation { resolveReviewThread(input:{})'
        ' { clientMutationId } }\'',
        'gh api repos/o/r/pulls/20/comments -f body=\'a;b && c\'',
        POD_WEBHOOK_BLOCK,
        'curl -X POST https://codereview.heruujoko.xyz/webhook/github -d \'{}\'',
        'wget https://codereview.heruujoko.xyz/webhook/github',
    )

    def call(self, command, **extra):
        return run(json.dumps({'tool_name': 'Bash', 'tool_input': {'command': command}, **extra}))

    def test_main_writes_blocked_and_subagents_allowed(self):
        for command in self.writes:
            with self.subTest(command=command):
                result = self.call(command)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn('dispatch the pr_monkey subagent', result.stderr)
                self.assertEqual(self.call(command, agent_id='agent-123').returncode, 0)
                self.assertEqual(self.call(command, agent_type='pr_monkey').returncode, 2)
                self.assertEqual(self.call(command, agent_id='').returncode, 2)

    def test_reads_allowed(self):
        for command in ('gh api repos/o/r/pulls/20/comments --paginate', 'gh pr view 20',
                        'gh pr checks', 'gh api graphql -f query="query { reviewThreads { nodes { id } } }"',
                        'gh api graphql -f query=\'query{search(query:"mutation testing", type:ISSUE, '
                        'first:1){issueCount}}\'',
                        'gh api repos/o/r/pulls/20/comments | jq . && curl -fsS "$POD/healthz"',
                        'git push', 'gh pr create', 'gh pr edit 20 --title hi',
                        'gh api repos/o/r/pulls/20/reviews',
                        'gh api repos/o/r/pulls/$PR/comments --paginate',
                        'gh api -X GET repos/o/r/pulls/20/reviews',
                        'gh api --method GET repos/o/r/pulls/20/reviews',
                        'gh api repos/o/r/issues/20/comments -f body=hello',
                        'gh api repos/o/r/pulls/20/files -X GET',
                        'grep -rn /webhook/github skills/',
                        'cat skills/request-pod-review/SKILL.md',
                        'curl -fsS --max-time 10 "${POD_URL}/healthz" >/dev/null',
                        'gh api repos/o/r/pulls/20/comments --paginate && curl -X POST https://example.com/notify',
                        'gh api repos/o/r/pulls/20/comments --paginate 2>&1 && curl -X POST https://example.com/notify',
                        'gh api repos/o/r/pulls/20/comments --paginate; curl -X POST https://example.com/notify',
                        'gh api -X GET repos/o/r/pulls/20/comments -f per_page=100',
                        'gh api repos/o/r/pulls/20/comments --method=GET -F per_page=100',
                        'gh pr edit 20 --title t\necho --add-reviewer'):
            with self.subTest(command=command):
                self.assertEqual(self.call(command).returncode, 0)

    def test_claude_registration_uses_raw_hook_payload(self):
        config = json.loads((GUARD.parents[1] / 'harnesses/claude/hooks/hooks.json').read_text())
        entries = config['hooks']['PreToolUse']
        self.assertTrue(any(entry['matcher'] == 'Bash' and any(
            'pr-ops-main-guard.py' in hook['command'] for hook in entry['hooks']
        ) for entry in entries))

    def test_other_tools_and_invalid_payloads(self):
        self.assertEqual(run('{"tool_name":"Read"}').returncode, 0)
        for payload in ('{', '[]', 'null', '{}', '{"tool_name":"Bash","tool_input":[]}'):
            with self.subTest(payload=payload):
                self.assertEqual(run(payload).returncode, 2)
        self.assertEqual(run('{"tool_name":"Read"}', '--unexpected').returncode, 2)


if __name__ == '__main__':
    unittest.main()
