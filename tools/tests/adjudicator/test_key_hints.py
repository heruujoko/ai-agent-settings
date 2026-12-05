from helpers import HomeTestCase
from adjudicator import evaluate_native, load_config


class KeyHintTests(HomeTestCase):
    def test_cloudflare_missing_token_hint(self):
        cfg = load_config(env={"AGENT_STACK_PROVIDER": "cloudflare",
                               "CLOUDFLARE_ACCOUNT_ID": "abc123"}, home=self.home)
        result = evaluate_native({"tool_name": "Write", "tool_input": {}}, cfg, None)
        self.assertEqual(result[0], "ask")
        self.assertIn("CLOUDFLARE_API_TOKEN not set", result[1])

    def test_hosted_missing_key_with_cloudflare_credentials_hints_drift(self):
        cfg = load_config(env={"CLOUDFLARE_ACCOUNT_ID": "abc123",
                               "CLOUDFLARE_API_TOKEN": "test-token"}, home=self.home)
        result = evaluate_native({"tool_name": "Write", "tool_input": {}}, cfg, None)
        self.assertEqual(result[0], "ask")
        self.assertIn("AGENT_STACK_PROVIDER=cloudflare", result[1])
        self.assertNotIn("test-token", result[1])

    def test_hosted_missing_key_without_cloudflare_credentials(self):
        cfg = load_config(env={}, home=self.home)
        result = evaluate_native({"tool_name": "Write", "tool_input": {}}, cfg, None)
        self.assertEqual(result[0], "ask")
        self.assertIn("AGENT_STACK_API_KEY not set", result[1])

    def test_key_present_has_empty_hint_and_uses_post(self):
        cfg = load_config(env={"AGENT_STACK_API_KEY": "test-token"}, home=self.home)
        self.assertEqual(cfg["key_hint"], "")
        called = []

        def post(body, config):
            called.append(True)
            return {"type": "choice", "choice": "allowed", "confidence": 1}

        result = evaluate_native({"tool_name": "Write", "tool_input": {}}, cfg, post)
        self.assertEqual(result[0], "allow")
        self.assertEqual(called, [True])
