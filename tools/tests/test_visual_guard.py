import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

GUARD = Path(__file__).resolve().parents[2] / 'hooks' / 'visual-verify-guard.py'

class VisualGuardTest(unittest.TestCase):
    def call(self, harness, payload, home):
        if harness == 'agy' and isinstance(payload, dict):
            payload = dict(payload)
            payload['toolCall'] = {'name': payload.pop('tool_name'), 'args': payload.pop('tool_input')}
        return subprocess.run(['python3', '-I', str(GUARD), '--' + harness], input=payload if isinstance(payload, str) else json.dumps(payload), text=True, capture_output=True, env={**os.environ, 'HOME': str(home)})

    def test_all_harnesses(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for harness, directory, model in [('agy', '.gemini', 'gemini-4-hydrogen-low'), ('codex', '.codex', 'gpt-6-luna'), ('omp', '.omp', 'commandcode/z-ai/glm-5.3-flash'), ('claude', '.claude', 'claude-haiku-5-5')]:
                config = home / directory / 'agent-stack' / 'delegation.json'
                config.parent.mkdir(parents=True)
                config.write_text(json.dumps({'roles': {'verifier': [{'model': model}]}}))
                key = 'modelName' if harness == 'agy' else 'model'
                for candidate, denied in [(model, False), ('wrong', True), (None, True)]:
                    result = self.call(harness, {'tool_name': 'Bash', 'tool_input': {'command': 'adb exec-out screencap -p'}, key: candidate}, home)
                    self.assertEqual(result.returncode == 2 or 'deny' in result.stdout or 'block' in result.stdout, denied, (harness, result))
                    if denied: self.assertTrue(result.stderr or result.stdout)
                result = self.call(harness, {'tool_name': 'Bash', 'tool_input': {'command': 'rg screencap docs/'}, key: 'wrong'}, home)
                self.assertEqual(result.returncode, 0)
                self.assertNotIn('deny', result.stdout)
                result = self.call(harness, '{', home)
                self.assertTrue(result.returncode == 2 or 'deny' in result.stdout or 'block' in result.stdout)

    def test_missing_config_and_neutral_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for harness in ('agy', 'codex', 'omp'):
                key = 'modelName' if harness == 'agy' else 'model'
                result = self.call(harness, {'tool_name': 'view_image', 'tool_input': {'path': '.agi/verification/evidence/a.png'}, 'cwd': '/repo', key: 'model'}, home)
                self.assertTrue(result.returncode == 2 or 'deny' in result.stdout or 'block' in result.stdout)
            for tool, args in [('Bash', {'command': "git commit -m 'screenshot helper'"}), ('Read', {'file_path': '/repo/assets/logo.png'}), ('mcp__dart__flutter_driver_command', {'command': 'tap'})]:
                result = self.call('agy', {'tool_name': tool, 'tool_input': args}, home)
                self.assertEqual((result.returncode, result.stdout), (0, ''))

    def test_visual_variants_and_agent_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for tool, args in [('Read', {'file_path': '.agi/verification/evidence/x/a.PNG'}), ('call_mcp_tool', {'ToolName': 'take_screenshot', 'Arguments': {}}), ('code', {'code': 'await tab.screenshot()'}), ('mcp__dart__flutter_driver_command', {'command': 'screenshot'}), ('Bash', {'command': 'xcrun simctl io booted screenshot a.png'})]:
                result = self.call('claude', {'tool_name': tool, 'tool_input': args, 'cwd': '/repo', 'model': 'sonnet'}, home)
                self.assertIn('deny', result.stdout, (tool, result))
            for name in ('visual-verifier', 'agent-stack:visual-verifier'):
                result = self.call('claude', {'tool_name': 'Agent', 'tool_input': {'subagent_type': name, 'model': 'sonnet'}}, home)
                self.assertIn('deny', result.stdout)
                result = self.call('claude', {'tool_name': 'Agent', 'tool_input': {'subagent_type': name, 'model': 'haiku'}}, home)
                self.assertEqual((result.returncode, result.stdout), (0, ''))
                result = self.call('claude', {'tool_name': 'Agent', 'tool_input': {'subagent_type': name}}, home)
                self.assertEqual((result.returncode, result.stdout), (0, ''))

class PackagingTest(unittest.TestCase):
    def test_build_install_uninstall_preserves_user_hooks(self):
        import runpy
        stack = runpy.run_path(str(GUARD.parents[1] / 'tools' / 'stack'))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); home = root / 'home'; out = root / 'dist'; home.mkdir(); out.mkdir()
            binary = root / 'delegate'; binary.write_text('stub')
            for harness in ('claude', 'agy', 'codex', 'omp'):
                bundle = stack['BUILDERS'][harness](out, binary)
                self.assertTrue((bundle / 'hooks' / 'visual-verify-guard.py').is_file())
            claude_hooks = json.loads((out / 'claude' / 'hooks' / 'hooks.json').read_text())
            self.assertFalse((out / 'claude' / 'agents').exists())
            self.assertIn('--claude', json.dumps(claude_hooks))
            agy_hooks = json.loads((out / 'agy' / 'hooks.json').read_text())
            self.assertIn('--agy', json.dumps(agy_hooks))
            self.assertIn('visual-verify-guard.py', (out / 'omp' / 'extensions' / 'visual-verify-guard.ts').read_text())
            hooks = home / '.codex' / 'hooks.json'; hooks.parent.mkdir()
            user = {'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'my-hook'}]}
            hooks.write_text(json.dumps({'hooks': {'PreToolUse': [user]}}))
            stack['install_codex'](out, home, binary, skip_plugin_cli=True)
            stack['remove_codex_jev_hooks'](home)
            self.assertEqual(len(json.loads(hooks.read_text())['hooks']['PreToolUse']), 2)
            stack['uninstall_visual_codex'](home)
            self.assertEqual(json.loads(hooks.read_text())['hooks']['PreToolUse'], [user])
            stack['install_omp'](out, home, binary)
            extension = home / '.omp' / 'agent' / 'extensions' / 'visual-verify-guard.ts'
            self.assertTrue(extension.is_file())
            extension.write_text('user modification')
            stack['uninstall_visual_files'](extension.parent)
            self.assertEqual(extension.read_text(), 'user modification')
            with self.assertRaises(RuntimeError):
                stack['install_visual_files'](out / 'omp' / 'extensions', extension.parent)
            self.assertEqual(extension.read_text(), 'user modification')
            self.assertNotIn('model: haiku', (home / '.codex' / 'agents' / 'visual-verifier.md').read_text())
