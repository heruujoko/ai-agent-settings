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
HARNESS_DIRS = {'agy': '.gemini', 'claude': '.claude', 'codex': '.codex', 'omp': '.omp'}
VERIFIER_AGENTS = {'visual-verifier', 'agent-stack:visual-verifier'}
SAFE_ID = re.compile(r'^[A-Za-z0-9_-]+$')


def model_matches(harness, actual, configured):
    if not isinstance(actual, str) or not actual or not isinstance(configured, str) or not configured:
        return False
    return actual == configured or (harness == 'claude' and ((configured == 'haiku' and actual.startswith('claude-haiku')) or actual.startswith(configured + '-')))


def load_verifier_candidates(home, orchestrator):
    directory = home / HARNESS_DIRS[orchestrator]
    stack = directory / 'agent-stack'
    config = stack / 'delegation.json'
    if any(path.is_symlink() for path in (directory, stack, config)):
        raise ValueError('symlink in verifier configuration path')
    with config.open() as f:
        candidates = json.load(f)['roles']['verifier']
    if not isinstance(candidates, list) or not candidates or not all(isinstance(c, dict) for c in candidates):
        raise ValueError('invalid verifier candidates')
    return candidates


def matches_verifier_config(harness, model, home, orchestrator):
    return any(c.get('harness') in (None, harness) and model_matches(harness, model, c.get('model')) for c in load_verifier_candidates(home, orchestrator))


def resolve_agy_subagent_type(payload):
    desc = payload.get('subagentDescriptor')
    if isinstance(desc, dict) and isinstance(desc.get('typeName'), str) and desc['typeName'].strip():
        return desc['typeName'].strip()
    for key in ('agentName', 'subagentType', 'agentType', 'agent_name', 'subagent_type', 'agent_type'):
        if isinstance(payload.get(key), str) and payload[key].strip():
            return payload[key].strip()
    conv_id, root_id = payload.get('conversationId'), payload.get('rootConversationId')
    if isinstance(conv_id, str) and conv_id and isinstance(root_id, str) and root_id:
        if conv_id == root_id:
            return '__main__'
        if not SAFE_ID.fullmatch(conv_id) or not SAFE_ID.fullmatch(root_id):
            return '__non_verifier__'
        brain_dir = None
        artifact = payload.get('artifactDirectoryPath')
        transcript = payload.get('transcriptPath')
        if isinstance(artifact, str) and Path(artifact).name == conv_id:
            brain_dir = Path(artifact).parent
        elif isinstance(transcript, str):
            brain_dir = next((parent.parent for parent in Path(transcript).parents if parent.name == conv_id), None)
        if brain_dir is not None:
            root = brain_dir / root_id
            system = root / '.system_generated'
            sub = system / 'subagents'
            meta = sub / f'{conv_id}.json'
            if any(path.is_symlink() for path in (root, system, sub, meta)):
                raise ValueError('symlink in subagent metadata path')
            if meta.is_file():
                with meta.open() as f:
                    data = json.load(f)
                if isinstance(data, dict) and data.get('conversationId') == conv_id and isinstance(data.get('subagentDescriptor'), dict):
                    name = data['subagentDescriptor'].get('typeName')
                    if isinstance(name, str) and name.strip():
                        return name.strip()
        return '__non_verifier__'
    return None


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
        subagent_type = resolve_agy_subagent_type(payload) if harness == 'agy' else None
        if subagent_type in VERIFIER_AGENTS:
            return 0
        if subagent_type is not None and subagent_type != '__main__':
            return deny(harness)
        delegate_role = os.environ.get('AGENT_STACK_DELEGATE_ROLE', '').strip().lower()
        if delegate_role:
            if delegate_role != 'verifier':
                return deny(harness)
            orch = os.environ.get('AGENT_STACK_DELEGATE_ORCHESTRATOR', '').strip().lower()
            if orch not in HARNESS_DIRS:
                return deny(harness)
            target = os.environ.get('AGENT_STACK_DELEGATE_TARGET', '').strip()
            if target:
                if ':' not in target:
                    return deny(harness)
                target_harness, target_model = target.split(':', 1)
                if target_harness != harness or not model_matches(harness, model, target_model):
                    return deny(harness)
            return 0 if matches_verifier_config(harness, model, Path.home(), orch) else deny(harness)
        if harness == 'agy' and subagent_type == '__main__':
            return deny(harness)
        if harness == 'claude':
            allowed = isinstance(model, str) and model.startswith('claude-haiku')
        else:
            allowed = matches_verifier_config(harness, model, Path.home(), harness)
        if not allowed:
            return deny(harness)
        return 0
    except (ValueError, TypeError, KeyError, IndexError, OSError):
        return deny(harness, 'Unable to determine screenshot authorization or parse the hook payload. ' + REASON)


if __name__ == '__main__':
    sys.exit(main())
