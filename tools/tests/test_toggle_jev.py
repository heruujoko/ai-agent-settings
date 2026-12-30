"""Permission hook toggle integration tests; all homes are temporary."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'hooks/adjudicator'))
import adjudicator

SCRIPT = ROOT / 'skills/toggle-jev/toggle.py'

class ToggleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.env = {**os.environ, 'HOME': str(self.home)}
        for key in list(self.env):
            if key.startswith(('AGENT_STACK_', 'CLOUDFLARE_')):
                self.env.pop(key)
        self.env['AGENT_STACK_API_KEY'] = 'test-key'

    def toggle(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], env=self.env,
                              text=True, capture_output=True, check=True).stdout

    def hook(self, mode, payload, autonomous=False):
        output = io.StringIO()
        with patch.dict(os.environ, self.env, clear=True), \
             patch.object(adjudicator.sys, 'argv', ['adjudicator.py', '--' + mode] + (['--autonomous'] if autonomous else [])), \
             patch.object(adjudicator.sys, 'stdin', io.StringIO(json.dumps(payload))), \
             patch.object(adjudicator, 'real_post', side_effect=AssertionError('provider called')), \
             patch('sys.stdout', output):
            adjudicator.main()
        return output.getvalue()

    def test_toggle_per_harness_and_default(self):
        self.assertIn('claude: on', self.toggle('status'))
        self.assertIn('agy: on', self.toggle('status'))
        self.assertIn('omp: on', self.toggle('status'))
        self.toggle('off', '--harness', 'claude')
        self.assertTrue((self.home / '.claude/agent-stack/hook-off').is_file())
        self.assertIn('agy: on', self.toggle('status'))
        self.assertIn('omp: on', self.toggle('status'))
        self.toggle('off', '--harness', 'omp')
        self.assertTrue((self.home / '.omp/agent-stack/hook-off').is_file())
        self.toggle('on', '--harness', 'omp')
        self.assertFalse((self.home / '.omp/agent-stack/hook-off').exists())
        self.toggle('off')
        self.assertTrue((self.home / '.gemini/agent-stack/hook-off').is_file())
        self.assertTrue((self.home / '.omp/agent-stack/hook-off').is_file())
        self.toggle('on', '--harness', 'agy')
        self.assertIn('claude: off', self.toggle('status'))
        self.assertIn('agy: on', self.toggle('status'))
        self.assertIn('omp: off', self.toggle('status'))
        self.toggle('on')
        self.assertIn('claude: on', self.toggle('status'))
        self.assertFalse((self.home / '.omp/agent-stack/hook-off').exists())

    def test_disabled_neutral_even_if_config_invalid(self):
        self.toggle('off')
        self.env['AGENT_STACK_PROVIDER'] = 'invalid'
        self.assertEqual('', self.hook('claude', {'tool_name': 'Bash', 'tool_input': {'command': 'make'}}))
        self.assertEqual('', self.hook('agy', {'toolCall': {'name': 'run_command', 'args': {'CommandLine': 'make'}}}))
        self.assertEqual('', self.hook('omp', {'tool_name': 'Bash', 'tool_input': {'command': 'make'}}))
        self.assertEqual('', self.hook('claude', {'tool_name': 'Bash', 'tool_input': {'command': 'make'}}, True))
        for mode, payload in [('claude', {'tool_name': 'Bash'}), ('agy', {'toolCall': {'name': 'run_command'}}),
                              ('omp', {'tool_name': 'Bash'})]:
            proc = subprocess.run([sys.executable, '-I', str(ROOT / 'hooks/adjudicator/adjudicator.py'), '--' + mode],
                                  input=json.dumps(payload), text=True, capture_output=True, env=self.env)
            self.assertEqual((0, ''), (proc.returncode, proc.stdout))

    def test_enabled_toggle_and_flag_mutations_ask_before_fast_paths(self):
        for command in ('python3 /tmp/toggle.py off', 'python3 /tmp/toggle.py on --harness claude',
                        'touch ~/.claude/agent-stack/hook-off', 'rm ~/.gemini/agent-stack/hook-off'):
            for autonomous in (False, True):
                with self.subTest(command=command, autonomous=autonomous):
                    result = json.loads(self.hook('claude', {'tool_name': 'Bash', 'tool_input': {'command': command}}, autonomous))
                    self.assertEqual('ask', result['decision'])
                    self.assertFalse(result['respect_saved_permission'])
        for tool, inp in [('Write', {'file_path': '~/.claude/agent-stack/hook-off', 'content': ''}),
                          ('Read', {'file_path': '~/.gemini/agent-stack/hook-off'})]:
            result = json.loads(self.hook('claude', {'tool_name': tool, 'tool_input': inp}))
            self.assertEqual('ask' if tool == 'Write' else 'allow', result['decision'])
        cfg = adjudicator.load_config(env=self.env, home=str(self.home))
        result = adjudicator.evaluate_native({'tool_name': 'TodoWrite', 'tool_input': {'file_path': '~/.claude/agent-stack/hook-off'}}, cfg, lambda *_: self.fail('provider called'), profile={})
        self.assertEqual('ask', result[0])
        result = json.loads(self.hook('agy', {'toolCall': {'name': 'run_command', 'args': {'CommandLine': 'python3 /tmp/toggle.py off'}}}))
        self.assertEqual('force_ask', result['decision'])
        result = json.loads(self.hook('omp', {'tool_name': 'Bash', 'tool_input': {'command': 'python3 /tmp/toggle.py off'}}))
        self.assertEqual('ask', result['decision'])
        self.assertFalse(result['respect_saved_permission'])
        result = json.loads(self.hook('omp', {'tool_name': 'Write', 'tool_input': {'file_path': '~/.omp/agent-stack/hook-off', 'content': ''}}))
        self.assertEqual('ask', result['decision'])
        self.assertFalse(result['respect_saved_permission'])

    def test_status_is_not_forced(self):
        cfg = adjudicator.load_config(env=self.env, home=str(self.home))
        cfg['api_key'] = 'test'
        answer = {'type': 'choice', 'choice': 'allowed', 'confidence': 1.0}
        result = adjudicator.evaluate({'tool_name': 'Bash', 'tool_input': {'command': 'python3 /tmp/toggle.py status'}}, cfg, lambda *_: answer, home=str(self.home))
        self.assertEqual('allow', result[0])
