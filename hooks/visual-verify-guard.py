#!/usr/bin/env python3
"""Restrict known screenshot actions to the configured visual verifier."""
import json
import os
from pathlib import Path
import re
import sys

REASON = 'Screenshot work runs only on the visual verifier. Dispatch it (agent "visual-verifier" or agent-stack-delegate --role verifier). Do not retry unchanged or disable this guard.'
CAPTURE = re.compile(r'(?:^|[;&|(]\s*|\n\s*)(?:\S*/)?(?:adb\b[^;&|\n]*\bscreencap\b|screencapture\b|android-emulator\.sh\s+screenshot\b|xcrun\s+simctl\s+io\s+\S+\s+screenshot\b)', re.I)
EVIDENCE = re.compile(r'(?:^|/)\.agi/verification/evidence/.*\.(?:png|jpe?g|webp|gif)$', re.I)


def is_visual(tool, args, cwd=''):
    if tool == 'call_mcp_tool':
        return is_visual(str(args.get('ToolName', '')), args.get('Arguments') if isinstance(args.get('Arguments'), dict) else {}, cwd)
    if tool in {'Bash', 'run_command', 'bash', 'shell'}:
        return bool(CAPTURE.search(str(args.get('command') or args.get('CommandLine') or '')))
    if tool in {'Read', 'read_file', 'read', 'view_image'}:
        path = str(args.get('file_path') or args.get('path') or args.get('Path') or '')
        return bool(path and EVIDENCE.search(os.path.normpath(os.path.join(cwd, path))))
    if 'screenshot' in tool.lower():
        return True
    if tool in {'code', 'fn', 'chain', 'eval', 'computer', 'browser'}:
        return bool(re.search(r'\bscreenshot\b', json.dumps(args), re.I))
    return any(str(args.get(k, '')).lower() == 'screenshot' for k in ('command', 'action'))


def deny(harness, reason=REASON):
    if harness == 'claude':
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny', 'permissionDecisionReason': reason}}))
    elif harness == 'agy':
        print(json.dumps({'decision': 'deny', 'reason': reason}))
    elif harness == 'omp':
        print(json.dumps({'block': True, 'reason': reason}))
    else:
        print(reason, file=sys.stderr)
        return 2
    return 0


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ('--claude', '--agy', '--omp', '--codex'):
        print('Expected a harness flag', file=sys.stderr)
        return 2
    harness = sys.argv[1][2:]
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError('payload must be an object')
        if harness == 'agy':
            tool_call = payload.get('toolCall')
            if not isinstance(tool_call, dict):
                raise ValueError('missing toolCall')
            tool = tool_call.get('name')
            args = tool_call.get('args')
            if args is None:
                args = {}
        else:
            tool = payload.get('tool_name', payload.get('toolName'))
            args = payload.get('tool_input', payload.get('input'))
        if not isinstance(tool, str) or not isinstance(args, dict):
            raise ValueError('missing tool or input')
        if harness == 'claude' and tool in ('Agent', 'Task') and args.get('subagent_type') in ('visual-verifier', 'agent-stack:visual-verifier') and 'model' in args and args['model'] != 'haiku':
            return deny(harness, 'The visual-verifier agent must use model haiku. ' + REASON)
        if not is_visual(tool, args, payload.get('cwd') or ''):
            return 0
        model = payload.get('modelName' if harness == 'agy' else 'model')
        if harness == 'claude':
            allowed = isinstance(model, str) and model.startswith('claude-haiku')
        else:
            directory = {'agy': '.gemini', 'codex': '.codex', 'omp': '.omp'}[harness]
            with (Path.home() / directory / 'agent-stack' / 'delegation.json').open() as f:
                configured = json.load(f)['roles']['verifier'][0]['model']
            allowed = isinstance(model, str) and bool(model) and model == configured
        if not allowed:
            return deny(harness)
        return 0
    except (ValueError, TypeError, KeyError, IndexError, OSError):
        return deny(harness, 'Unable to determine screenshot authorization or parse the hook payload. ' + REASON)


if __name__ == '__main__':
    sys.exit(main())
