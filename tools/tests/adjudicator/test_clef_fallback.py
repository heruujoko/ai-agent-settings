import io
import json
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

import helpers
import adjudicator


class FallbackTests(unittest.TestCase):
    def test_429_retries_jev_and_circuit_skips_clef(self):
        with tempfile.TemporaryDirectory() as home:
            cfg = adjudicator.load_config(env={'AGENT_STACK_PROVIDER': 'cloudflare',
                'AGENT_STACK_MODEL': '@cf/cloudflare/clef', 'CLOUDFLARE_ACCOUNT_ID': 'test',
                'CLOUDFLARE_API_TOKEN': 'token'}, home=home)
            calls = []
            def post(body, config):
                calls.append(json.loads(json.dumps(body)))
                if body['model'] != 'typesafe/jev':
                    raise urllib.error.HTTPError('https://example.invalid', 429, 'throttled', {'Retry-After': '60'}, io.BytesIO())
                return {'type': 'choice', 'choice': 'allowed', 'confidence': 0.9}
            payload = {'tool_name': 'Write', 'tool_input': {'x': 1}}
            first = adjudicator.evaluate(payload, cfg, post, home=home)
            second = adjudicator.evaluate(payload, cfg, post, home=home)
            self.assertEqual([c['model'] for c in calls], ['@cf/cloudflare/clef', 'typesafe/jev', 'typesafe/jev'])
            self.assertEqual(calls[0]['input'], calls[1]['input'])
            self.assertEqual(first[0], 'allow')
            self.assertIn('429', first[1])
            self.assertIn('circuit', second[1])

    def test_recovery_probe_and_isolation(self):
        import clef_circuit
        with tempfile.TemporaryDirectory() as home, patch('clef_circuit.time.time', return_value=100):
            cfg = {'endpoint': 'accounta', 'model': '@cf/cloudflare/clef'}
            one = clef_circuit.Circuit(cfg, home, 'claude')
            one.throttle(10)
            self.assertEqual(one.route(), 'open')
            other = clef_circuit.Circuit(dict(cfg, endpoint='accountb'), home, 'claude')
            self.assertEqual(other.route(), 'clef')
            with patch('clef_circuit.time.time', return_value=111):
                self.assertEqual(one.route(), 'clef')
                competing = clef_circuit.Circuit(cfg, home, 'claude')
                self.assertEqual(competing.route(), 'open')
                one.recovered()
                one.close()
                self.assertEqual(competing.route(), 'clef')
                competing.close()

    def test_retry_after_bounds(self):
        import clef_circuit
        for value, expected in [('0', 1), ('999999', 86400), ('bad', 60), ('30', 30)]:
            self.assertEqual(clef_circuit.retry_delay({'Retry-After': value}), expected)

    def test_non_429_and_valid_deny_do_not_retry(self):
        with tempfile.TemporaryDirectory() as home:
            cfg = adjudicator.load_config(env={'AGENT_STACK_PROVIDER': 'cloudflare',
                'AGENT_STACK_MODEL': '@cf/cloudflare/clef', 'CLOUDFLARE_ACCOUNT_ID': 'test',
                'CLOUDFLARE_API_TOKEN': 'token'}, home=home)
            payload = {'tool_name': 'Write', 'tool_input': {}}
            calls = []
            def deny(body, config):
                calls.append(body)
                return {'type': 'choice', 'choice': 'rejected', 'confidence': 0.9}
            self.assertEqual(adjudicator.evaluate(payload, cfg, deny, home=home)[0], 'deny')
            self.assertEqual(len(calls), 1)
            def fail(body, config):
                raise urllib.error.HTTPError('', 500, 'error', {}, None)
            with self.assertRaises(urllib.error.HTTPError) as caught:
                adjudicator.evaluate(payload, cfg, fail, home=home)
            caught.exception.close()


class MainFallbackTests(helpers.HomeTestCase):
    def setUp(self):
        super().setUp()
        import os
        os.environ.update({'AGENT_STACK_PROVIDER': 'cloudflare',
                           'AGENT_STACK_MODEL': '@cf/cloudflare/clef',
                           'CLOUDFLARE_ACCOUNT_ID': 'accounta',
                           'CLOUDFLARE_API_TOKEN': 'dummy-token'})
        self.calls = []

    def run_main(self, replies, mode='--omp'):
        replies = iter(replies)
        def urlopen(req, timeout=None):
            self.calls.append((req.full_url, dict(req.header_items()), json.loads(req.data)))
            reply = next(replies)
            if isinstance(reply, Exception):
                raise reply
            return io.BytesIO(json.dumps(reply).encode())
        output = io.StringIO()
        with patch('sys.argv', ['adjudicator.py', mode]), \
             patch('sys.stdin', io.StringIO(json.dumps({'tool_name': 'Write', 'tool_input': {'path': 'a'}}))), \
             patch('sys.stdout', output), patch('adjudicator.urllib.request.urlopen', urlopen):
            adjudicator.main()
        return json.loads(output.getvalue())

    @staticmethod
    def answer(choice='allowed', confidence=0.9):
        return {'success': True, 'errors': [], 'result': {'answers': {'verdict':
                {'type': 'choice', 'choice': choice, 'confidence': confidence}}}}

    @staticmethod
    def error(code=429, headers=None):
        return urllib.error.HTTPError('https://example.invalid', code, 'secret provider payload', headers or {}, None)

    def test_same_request_and_codex_augmentation_once(self):
        for mode in ('--omp', '--codex-permission'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as home, \
                 patch.dict('os.environ', {'HOME': home}):
                self.calls = []
                self.run_main([self.error(), self.answer()], mode)
                first, second = self.calls
                self.assertEqual(first[:2], second[:2])
                self.assertEqual(first[2]['input'], second[2]['input'])
                self.assertEqual([first[2]['model'], second[2]['model']],
                                 ['@cf/cloudflare/clef', 'typesafe/jev'])
                if mode == '--codex-permission':
                    instructions = first[2]['input']['questions']['verdict']['instructions']
                    self.assertEqual(instructions.count('This is a permission approval request'), 1)

    def test_clef_valid_and_non_429(self):
        for reply, decision in [(self.answer('human_ask'), 'ask'),
                                (self.answer('rejected'), 'deny'), (self.error(500), 'ask')]:
            self.calls = []
            result = self.run_main([reply])
            self.assertEqual(result['decision'], decision)
            self.assertEqual(len(self.calls), 1)
            self.assertNotIn('secret provider payload', result['reason'])

    def test_failed_unusable_or_uncertain_fallback_asks(self):
        for reply in (self.error(503), {'success': False}, self.answer(confidence=0.1)):
            with self.subTest(reply=reply), tempfile.TemporaryDirectory() as home, \
                 patch.dict('os.environ', {'HOME': home}):
                self.calls = []
                result = self.run_main([self.error(), reply])
                self.assertEqual(result['decision'], 'ask')
                self.assertIn('429', result['reason'])
                self.assertNotIn('secret provider payload', result['reason'])
                self.assertEqual(len(self.calls), 2)

    def test_hosted_and_jev_429_not_retried(self):
        for env in ({'AGENT_STACK_PROVIDER': 'cloudflare', 'AGENT_STACK_MODEL': 'typesafe/jev'},
                    {'AGENT_STACK_PROVIDER': 'hosted', 'AGENT_STACK_MODEL': 'typesafe/jev', 'JEV_API_KEY': 'dummy'}):
            with self.subTest(env=env), patch.dict('os.environ', env):
                self.calls = []
                self.assertEqual(self.run_main([self.error()])['decision'], 'ask')
                self.assertEqual(len(self.calls), 1)

    def test_probe_429_extends_then_recovers(self):
        with patch('clef_circuit.time.time', return_value=100) as clock:
            self.run_main([self.error(headers={'Retry-After': '10'}), self.answer()])
            clock.return_value = 111
            self.run_main([self.error(headers={'Retry-After': '20'}), self.answer()])
            clock.return_value = 120
            self.run_main([self.answer()])
            clock.return_value = 132
            self.run_main([self.answer()])
            self.run_main([self.answer()])
            self.assertEqual([c[2]['model'] for c in self.calls],
                ['@cf/cloudflare/clef', 'typesafe/jev', '@cf/cloudflare/clef',
                 'typesafe/jev', 'typesafe/jev', '@cf/cloudflare/clef', '@cf/cloudflare/clef'])

    def test_unavailable_state_still_falls_back(self):
        with patch('clef_circuit.Circuit', side_effect=OSError('unavailable')):
            result = self.run_main([self.error(), self.answer()])
        self.assertEqual(result['decision'], 'allow')
        self.assertIn('429', result['reason'])

    def test_non_429_probe_clears_expired_state_without_fallback(self):
        import clef_circuit
        import os
        with patch('clef_circuit.time.time', return_value=100) as clock:
            self.run_main([self.error(headers={'Retry-After': '10'}), self.answer()])
            clock.return_value = 111
            self.calls = []
            result = self.run_main([self.error(500)])
            self.assertEqual(result['decision'], 'ask')
            self.assertEqual([c[2]['model'] for c in self.calls], ['@cf/cloudflare/clef'])
            cfg = adjudicator.load_config(env=os.environ, home=self.home)
            circuit = clef_circuit.Circuit(cfg, self.home, 'omp')
            with open(os.path.join(circuit.directory, 'clef-circuit.json')) as state:
                self.assertNotIn(circuit.key, json.load(state))

    def test_model_and_account_isolation(self):
        import os
        with patch('clef_circuit.time.time', return_value=100):
            self.run_main([self.error(), self.answer()])
            os.environ['AGENT_STACK_MODEL'] = '@cf/cloudflare/clef-2'
            self.run_main([self.answer()])
            os.environ['AGENT_STACK_MODEL'] = '@cf/cloudflare/clef'
            os.environ['CLOUDFLARE_ACCOUNT_ID'] = 'accountb'
            self.run_main([self.answer()])
        self.assertEqual([c[2]['model'] for c in self.calls],
                         ['@cf/cloudflare/clef', 'typesafe/jev', '@cf/cloudflare/clef-2', '@cf/cloudflare/clef'])

    def test_http_date_and_read_does_not_rewrite(self):
        import clef_circuit
        import os
        with patch('clef_circuit.time.time', return_value=784111767):
            self.assertEqual(clef_circuit.retry_delay({'Retry-After': 'Sun, 06 Nov 1994 08:49:37 GMT'}), 10)
            circuit = clef_circuit.Circuit({'endpoint': 'x', 'model': 'y'}, self.home, 'omp')
            circuit.throttle(10)
            path = os.path.join(circuit.directory, 'clef-circuit.json')
            before = os.stat(path).st_ino
            self.assertEqual(circuit.route(), 'open')
            self.assertEqual(os.stat(path).st_ino, before)
