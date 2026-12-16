#!/usr/bin/env python3
"""Block PR thread writes from Claude's main thread."""
import json
import re
import sys


MESSAGE = (
    'PR thread operation blocked in main: dispatch the pr_monkey subagent with a closure ledger '
    '(thread id -> reply text -> resolve yes/no -> review requests). Do not retry unchanged or disable this guard. '
    'An exception requires the user to explicitly change the guard via /hooks.'
)


def guard():
    payload = json.load(sys.stdin)
    if not isinstance(payload, dict) or not isinstance(payload.get('tool_name'), str):
        raise ValueError('Missing tool_name in hook payload')
    if payload['tool_name'] != 'Bash':
        return 0
    agent_id = payload.get('agent_id')
    if isinstance(agent_id, str) and agent_id:
        return 0
    inputs = payload.get('tool_input')
    if not isinstance(inputs, dict) or not isinstance(inputs.get('command'), str):
        raise ValueError('Bash tool_input.command must be a string')
    command = inputs['command']
    gh_api = re.search(r'\bgh\s+api\b', command)
    api_write = gh_api and (
        re.search(r'\bpulls/\d+/(?:comments/\d+/replies|requested_reviewers)\b', command[gh_api.end():])
        or (re.search(r'\bgh\s+api\s+graphql\b', command) and re.search(
            r'\b(?:resolveReviewThread|unresolveReviewThread|addPullRequestReviewThreadReply|'
            r'addPullRequestReviewComment|requestReviews)\b', command))
    )
    pr_write = re.search(r'\bgh\s+pr\s+(?:comment|review)\b', command) or re.search(
        r'\bgh\s+pr\s+edit\b[^;&|]*--add-reviewer\b', command)
    if api_write or pr_write or '/webhook/github' in command:
        print(MESSAGE, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    try:
        if len(sys.argv) != 1:
            raise ValueError('Usage: pr-ops-main-guard.py')
        code = guard()
    except (ValueError, OSError) as error:
        print(f'PR ops guard error: {error}', file=sys.stderr)
        code = 2
    sys.exit(code)
