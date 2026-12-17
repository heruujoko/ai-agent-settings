import json
import importlib.util
import os
import stat
import subprocess
import sys
from pathlib import Path

from helpers import HomeTestCase, REPO_ROOT, clean_env
from adjudicator import MODEL_ALIASES, evaluate, extract_answer, load_config


class ClefTests(HomeTestCase):
    def config(self, rules, extra=None):
        path = Path(self.home) / 'rules.json'
        path.write_text(json.dumps(rules))
        return load_config(env={'AGENT_STACK_CONFIG': str(path), **(extra or {})}, home=self.home)

    def test_model_aliases_and_precedence(self):
        aliases = ('jev', 'clef', 'clef-2', 'clef-flash', 'clef-omni')
        env = {'AGENT_STACK_PROVIDER': 'cloudflare', 'CLOUDFLARE_ACCOUNT_ID': 'test'}
        for alias in aliases:
            with self.subTest(alias=alias):
                expected = 'typesafe/jev' if alias == 'jev' else '@cf/cloudflare/' + alias
                self.assertEqual(self.config({'model': alias}, env)['model'], expected)
        self.assertEqual(self.config({'model': 'jev'})['model'], 'jev-latest')
        self.assertEqual(self.config({'model': 'clef'}, {'AGENT_STACK_MODEL': 'custom'})['model'], 'custom')
        with self.assertRaisesRegex(ValueError, 'clef models require the cloudflare provider'):
            self.config({'model': 'clef'})
        for invalid in ('unknown', None, [], 1):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, 'model'):
                self.config({'model': invalid})

    def test_envelopes_and_failures(self):
        answer = {'type': 'choice', 'choice': 'allowed', 'confidence': 0.9}
        flat = {'success': True, 'errors': [], 'messages': [], 'result':
                {'model': 'clef', 'answers': {'verdict': answer}, 'usage': {}}}
        nested = {'success': True, 'errors': [], 'messages': [], 'result':
                  {'state': 'Completed', 'result': {'model': 'jev', 'answers': {'verdict': answer}, 'usage': {}}}}
        for envelope in (flat, nested):
            self.assertEqual(extract_answer(envelope, 'cloudflare'), answer)
        for envelope in ({**flat, 'success': False}, {**flat, 'errors': ['error']},
                         {**flat, 'result': {**flat['result'], 'state': 'Pending'}},
                         {**flat, 'result': {**flat['result'], 'state': None}},
                         {**nested, 'result': {'result': nested['result']['result']}},
                         {**nested, 'result': {**nested['result'], 'state': 'Pending'}}):
            with self.subTest(envelope=envelope), self.assertRaises(ValueError):
                extract_answer(envelope, 'cloudflare')

    def test_empty_model_override_uses_saved_model_and_provider(self):
        with self.assertRaisesRegex(ValueError, 'clef models require the cloudflare provider'):
            self.config({'model': 'clef'}, {'AGENT_STACK_MODEL': ''})
        cfg = self.config({'model': 'clef', 'provider': 'cloudflare'},
                          {'AGENT_STACK_MODEL': '', 'CLOUDFLARE_ACCOUNT_ID': 'test'})
        self.assertEqual(cfg['model'], '@cf/cloudflare/clef')

    def test_reason_identifies_model_family(self):
        cfg = self.config({'model': 'clef-2'}, {'AGENT_STACK_PROVIDER': 'cloudflare',
                          'CLOUDFLARE_ACCOUNT_ID': 'test', 'CLOUDFLARE_API_TOKEN': 'token'})
        answer = {'type': 'choice', 'choice': 'allowed', 'confidence': 0.9}
        decision, reason = evaluate({'tool_name': 'Write', 'tool_input': {}}, cfg,
                                    lambda *_: answer, home=self.home)
        self.assertEqual((decision, reason), ('allow', 'clef: allowed (confidence 0.9)'))

    def test_model_family_uses_clef_prefix(self):
        cfg = self.config({'model': 'clef'}, {'AGENT_STACK_PROVIDER': 'cloudflare',
                          'CLOUDFLARE_ACCOUNT_ID': 'test', 'CLOUDFLARE_API_TOKEN': 'token'})
        answer = {'type': 'choice', 'choice': 'allowed', 'confidence': 0.9}
        for model in ('clef', 'clef-omni', '@cf/cloudflare/clef-2', '@cf/cloudflare/clef-3'):
            with self.subTest(model=model):
                cfg['model'] = model
                _, reason = evaluate({'tool_name': 'Write', 'tool_input': {}}, cfg,
                                     lambda *_: answer, home=self.home)
                self.assertTrue(reason.startswith('clef:'), reason)


class SwitchModelTests(HomeTestCase):
    script = REPO_ROOT / 'skills/switch-adjudicator-model/switch_model.py'

    def run_switch(self, *args, extra=None):
        return subprocess.run([sys.executable, str(self.script), *args],
                              env=clean_env(self.home, extra), text=True, capture_output=True)

    def test_aliases_match_adjudicator(self):
        spec = importlib.util.spec_from_file_location('switch_model', self.script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(set(module.ALIASES), set(MODEL_ALIASES))

    def test_config_override_warning_hides_value(self):
        (Path(self.home) / '.claude').mkdir()
        result = self.run_switch('--status', extra={'AGENT_STACK_CONFIG': 'private-path'})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('AGENT_STACK_CONFIG', result.stderr)
        self.assertNotIn('private-path', result.stdout + result.stderr)

    def test_clef_requires_saved_provider(self):
        store = Path(self.home) / '.claude/agent-stack'
        store.mkdir(parents=True)
        config = store / 'config.json'
        config.write_text('{}')
        original = config.read_text()
        result = self.run_switch('clef', extra={'AGENT_STACK_PROVIDER': 'cloudflare'})
        self.assertEqual(result.returncode, 1)
        self.assertIn('claude: refused (clef needs "provider": "cloudflare" saved in its '
                      'config.json)', result.stderr)
        self.assertNotIn('Warning:', result.stderr)
        self.assertEqual(config.read_text(), original)
        config.write_text(json.dumps({'provider': 'cloudflare'}))
        result = self.run_switch('clef')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(config.read_text()), {'provider': 'cloudflare', 'model': 'clef'})
        config.unlink()
        result = self.run_switch('clef')
        self.assertEqual(result.returncode, 1)
        self.assertIn('claude: refused', result.stderr)
        self.assertFalse(config.exists())
        result = self.run_switch('jev')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(config.read_text()), {'model': 'jev'})

    def test_config_fifo_fails_isolated_and_others_continue(self):
        claude = Path(self.home) / '.claude/agent-stack'
        claude.mkdir(parents=True)
        os.mkfifo(claude / 'config.json')
        omp = Path(self.home) / '.omp/agent-stack'
        omp.mkdir(parents=True)
        (omp / 'config.json').write_text(json.dumps({'provider': 'cloudflare', 'safe_tools': ['Read']}))
        result = subprocess.run([sys.executable, str(self.script), 'clef'],
                                env=clean_env(self.home), text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 1)
        self.assertIn('claude: failed', result.stderr)
        self.assertIn('ValueError', result.stderr)
        self.assertIn('regular', result.stderr)
        self.assertIn('omp: clef', result.stdout)
        self.assertEqual(json.loads((omp / 'config.json').read_text()),
                         {'provider': 'cloudflare', 'safe_tools': ['Read'], 'model': 'clef'})

    def test_lock_created_and_keys_preserved(self):
        store = Path(self.home) / '.claude/agent-stack'
        store.mkdir(parents=True)
        config = store / 'config.json'
        config.write_text(json.dumps({'provider': 'cloudflare', 'safe_commands': ['pwd']}))
        result = self.run_switch('jev')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((store / '.lock').is_file())
        self.assertEqual(json.loads(config.read_text()),
                         {'provider': 'cloudflare', 'safe_commands': ['pwd'], 'model': 'jev'})

    def test_existing_config_mode_is_preserved(self):
        store = Path(self.home) / '.claude/agent-stack'
        store.mkdir(parents=True)
        config = store / 'config.json'
        config.write_text('{}')
        os.chmod(config, 0o640)
        result = self.run_switch('jev')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(stat.S_IMODE(config.stat().st_mode), 0o640)

    def test_switch_status_preserves_config_and_skips_missing(self):
        claude = Path(self.home) / '.claude/agent-stack'
        claude.mkdir(parents=True)
        (claude / 'config.json').write_text(json.dumps({'provider': 'cloudflare', 'safe_tools': ['Read']}))
        omp = Path(self.home) / '.omp/agent-stack'
        omp.mkdir(parents=True)
        (omp / 'config.json').write_text(json.dumps({'provider': 'cloudflare'}))
        (Path(self.home) / '.codex').mkdir()
        result = self.run_switch('clef')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads((claude / 'config.json').read_text()),
                         {'provider': 'cloudflare', 'safe_tools': ['Read'], 'model': 'clef'})
        self.assertEqual(json.loads((omp / 'config.json').read_text()),
                         {'provider': 'cloudflare', 'model': 'clef'})
        self.assertFalse((Path(self.home) / '.codex/agent-stack').exists())
        status = self.run_switch('--status')
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn('clef', status.stdout)
        self.assertNotIn('gemini', status.stdout)

    def test_default_status_invalid_alias_and_env_warning(self):
        (Path(self.home) / '.claude').mkdir()
        self.assertIn('default (jev)', self.run_switch('--status').stdout)
        self.assertNotEqual(self.run_switch('unknown').returncode, 0)
        result = self.run_switch('jev', extra={'AGENT_STACK_MODEL': 'private-value'})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('AGENT_STACK_MODEL', result.stderr)
        self.assertNotIn('private-value', result.stdout + result.stderr)

    def test_symlinks_refused(self):
        for level in ('harness', 'store', 'config'):
            with self.subTest(level=level):
                import tempfile
                with tempfile.TemporaryDirectory() as tmp:
                    home = Path(tmp)
                    target = home / 'target'
                    target.mkdir()
                    harness = home / '.claude'
                    store = harness / 'agent-stack'
                    if level == 'harness':
                        harness.symlink_to(target, target_is_directory=True)
                    else:
                        harness.mkdir()
                        if level == 'store':
                            store.symlink_to(target, target_is_directory=True)
                        else:
                            store.mkdir()
                            (store / 'config.json').symlink_to(target / 'missing')
                    result = subprocess.run([sys.executable, str(self.script), 'jev'],
                                            env=clean_env(str(home)), capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn('symlink', result.stderr.lower())
