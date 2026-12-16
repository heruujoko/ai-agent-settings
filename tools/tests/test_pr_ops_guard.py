#!/usr/bin/env python3
"""Tests for the Claude main-thread PR operations guard."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

GUARD = Path(__file__).resolve().parents[2] / 'hooks' / 'pr-ops-main-guard.py'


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
                        'git push', 'gh pr create', 'gh pr edit 20 --title hi'):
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
