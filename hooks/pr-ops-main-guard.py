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

GRAPHQL = re.compile(r'\bgraphql\b')
MUTATION = re.compile(
    r'\b(?:resolveReviewThread|unresolveReviewThread|addPullRequestReviewThreadReply|'
    r'addPullRequestReviewComment|requestReviews|addPullRequestReview|submitPullRequestReview|'
    r'deletePullRequestReviewComment)\b')
# Fail closed on any GraphQL mutation operation, listed by name or not.
MUTATION_OP = re.compile(r'\bmutation\b\s*\w*\s*(?:\([^)]*\)\s*)?\{')
# gh api writes: field/body input flags, an --input file, or a mutating method override.
WRITE_FLAG = re.compile(r'(?:^|[\s&|;(])(?:(?:-f|-F)(?:[\s=]|$|[A-Za-z_][\w.\[\]]*=)|(?:--field|--raw-field)(?=[\s=]|$))')
INPUT_FLAG = re.compile(r'(?:^|[\s&|;(])--input(?=[\s=]|$)')
WRITE_METHOD = re.compile(
    r'(?:^|[\s&|;(])(?:-X|--method)\s*=?\s*(?:POST|PATCH|PUT|DELETE)\b', re.I)
READ_METHOD = re.compile(
    r'(?:^|[\s&|;(])(?:-X|--method)\s*=?\s*GET\b', re.I)
# Issue/PR conversation comments (issues/{n}/comments, gh issue comment) are intentionally out of scope:
# main posts issue updates legitimately and PR vs issue numbers can't be distinguished offline.
# PR thread/review endpoints; ids accept any token so $PR works.
THREAD_PATH = re.compile(
    r'\bpulls/(?:[^/\s]+/comments|comments/[^/\s]+|[^/\s]+/reviews\b|[^/\s]+/requested_reviewers\b)')
# GraphQL query supplied indirectly (file, variable, command substitution).
INDIRECT_QUERY = re.compile(r'(?:\b|(?<=-[fF]))query=\s*[\'"]?(?:[@$]|\()')


def _segment_end(text, start):
    """End of this shell segment: first unquoted separator at or after start.

    Separators are ; & | and newline (&&/|| included) outside quotes and
    $(...). Quote-aware so multi-line GraphQL stays in its segment; an
    unterminated quote or $( fails closed by running to end of text.
    An & belonging to a redirection (2>&1, >&2, <&3, &>) is not a
    separator, so following arguments stay in this segment; && and a
    bare background & still separate.
    """
    quote = None
    escape = False
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if quote == "'":
            if char == "'":
                quote = None
        elif escape:
            escape = False
        elif char == '\\':
            escape = True
        elif quote == '"':
            if char == '"':
                quote = None
        elif char in '\'"':
            quote = char
        elif char == '$' and text[index + 1:index + 2] == '(':
            depth += 1
            index += 1
        elif depth:
            if char == ')':
                depth -= 1
        elif char in ';&|' or char == '\n':
            if not (char == '&' and (text[index - 1:index] in '><'
                                     or text[index + 1:index + 2] == '>')):
                return index
        index += 1
    return len(text)


def is_pr_thread_write(command):
    """Detect PR-thread writes; backslash-newline continuations are joined first."""
    joined = re.sub(r'\\\s*\n', ' ', command)
    if re.search(r'\bgh\s+pr\s+(?:comment|review)\b', joined):
        return True
    for line in joined.split('\n'):
        if re.search(r'\b(?:curl|wget)\b', line) and '/webhook/github' in line:
            return True
        if re.search(r'\bgh\s+pr\s+edit\b', line) and re.search(
                r'--(?:add|remove)-reviewer\b', line):
            return True
    api_calls = list(re.finditer(r'\bgh\s+api\b', joined))
    for index, match in enumerate(api_calls):
        end = _segment_end(joined, match.end())
        if index + 1 < len(api_calls):
            end = min(end, api_calls[index + 1].start())
        segment = joined[match.start():end]
        if GRAPHQL.search(segment):
            if (MUTATION.search(segment) or MUTATION_OP.search(segment)
                    or INDIRECT_QUERY.search(segment) or INPUT_FLAG.search(segment)):
                return True
        if THREAD_PATH.search(segment) and (
                WRITE_FLAG.search(segment) or INPUT_FLAG.search(segment)
                or WRITE_METHOD.search(segment)):
            # Explicit GET sends -f/-F fields as query parameters, so they are
            # a read; --input still posts data and stays a write.
            if INPUT_FLAG.search(segment):
                return True
            if WRITE_METHOD.search(segment):
                return True
            if WRITE_FLAG.search(segment) and not READ_METHOD.search(segment):
                return True
    return False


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
    if is_pr_thread_write(inputs['command']):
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
