import json
import os
import tempfile
import unittest

from helpers import HomeTestCase
from adjudicator import DEFAULT_SAFE_COMMANDS, DEFAULT_SAFE_TOOLS, load_config


def write_cfg(rules):
    fd, path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(rules, f)
    return path


class LoadConfigTests(HomeTestCase):
    def test_defaults(self):
        cfg = load_config(env={}, home=self.home)
        self.assertEqual(cfg["jev_url"], "https://jevtypesafeai.com/api/v1/decide")
        self.assertEqual(cfg["model"], "jev-latest")
        self.assertEqual(cfg["timeout"], 10)
        self.assertEqual(cfg["min_confidence"], 0.5)
        self.assertEqual(cfg["safe_tools"], DEFAULT_SAFE_TOOLS)
        self.assertEqual(cfg["safe_commands"], DEFAULT_SAFE_COMMANDS)

    def test_agent_stack_env_overrides(self):
        cfg = load_config(env={
            "AGENT_STACK_PROVIDER": "hosted",
            "AGENT_STACK_ENDPOINT": "https://api.example.com/v1/decide",
            "AGENT_STACK_API_KEY": "as_live_key",
            "AGENT_STACK_MODEL": "slm-judge-v1",
            "AGENT_STACK_TIMEOUT": "8",
            "AGENT_STACK_MIN_CONFIDENCE": "0.85",
        }, home=self.home)
        self.assertEqual(cfg["endpoint"], "https://api.example.com/v1/decide")
        self.assertEqual(cfg["jev_url"], "https://api.example.com/v1/decide")
        self.assertEqual(cfg["api_key"], "as_live_key")
        self.assertEqual(cfg["model"], "slm-judge-v1")
        self.assertEqual(cfg["timeout"], 8)
        self.assertEqual(cfg["min_confidence"], 0.85)

    def test_jev_url_and_api_key_fallbacks(self):
        cfg = load_config(env={
            "AGENT_STACK_JEV_URL": "https://console.typesafe.ai/v1/systemone",
            "JEV_API_KEY": "jv_live_x",
            "AGENT_STACK_MODEL": "jev-1.13.0",
            "AGENT_STACK_TIMEOUT": "5",
            "AGENT_STACK_MIN_CONFIDENCE": "0.7",
        }, home=self.home)
        self.assertEqual(cfg["jev_url"], "https://console.typesafe.ai/v1/systemone")
        self.assertEqual(cfg["api_key"], "jv_live_x")
        self.assertEqual(cfg["model"], "jev-1.13.0")
        self.assertEqual(cfg["timeout"], 5)
        self.assertEqual(cfg["min_confidence"], 0.7)

    def test_endpoint_precedence(self):
        cfg = load_config(env={
            "AGENT_STACK_ENDPOINT": "https://endpoint.example.com",
            "AGENT_STACK_API_URL": "https://api-url.example.com",
            "AGENT_STACK_JEV_URL": "https://jev.example.com",
        }, home=self.home)
        self.assertEqual(cfg["endpoint"], "https://endpoint.example.com")

        cfg2 = load_config(env={
            "AGENT_STACK_API_URL": "https://api-url.example.com",
            "AGENT_STACK_JEV_URL": "https://jev.example.com",
        }, home=self.home)
        self.assertEqual(cfg2["endpoint"], "https://api-url.example.com")

    def test_legacy_prefixes_ignored(self):
        cfg = load_config(env={
            "TRIBUNAL_TIMEOUT": "99",
            "CCV_TIMEOUT": "88",
            "TRIBUNAL_MODEL": "old-model",
            "CCV_MODEL": "older-model",
            "TRIBUNAL_API_KEY": "old-key",
        }, home=self.home)
        self.assertEqual(cfg["timeout"], 10)
        self.assertEqual(cfg["model"], "jev-latest")
        self.assertEqual(cfg["api_key"], "")

    def test_cloudflare_provider(self):
        cfg = load_config(env={"AGENT_STACK_PROVIDER": "cloudflare",
                               "CLOUDFLARE_ACCOUNT_ID": "acc123",
                               "CLOUDFLARE_API_TOKEN": "cf-token"}, home=self.home)
        self.assertEqual(cfg["provider"], "cloudflare")
        self.assertEqual(cfg["jev_url"],
                         "https://api.cloudflare.com/client/v4/accounts/acc123/ai/run")
        self.assertEqual(cfg["api_key"], "cf-token")
        self.assertEqual(cfg["model"], "typesafe/jev")

    def test_invalid_provider_and_missing_account(self):
        for env in ({"AGENT_STACK_PROVIDER": "typo"}, {"AGENT_STACK_PROVIDER": "cloudflare"}):
            with self.subTest(env=env), self.assertRaises(ValueError):
                load_config(env=env, home=self.home)

    def test_invalid_numbers(self):
        for key, value in (("AGENT_STACK_TIMEOUT", "0"), ("AGENT_STACK_TIMEOUT", "oops"),
                           ("AGENT_STACK_MIN_CONFIDENCE", "nan"),
                           ("AGENT_STACK_MIN_CONFIDENCE", "1.5")):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                load_config(env={key: value}, home=self.home)

    def test_config_file_replaces_rules(self):
        path = write_cfg({"safe_tools": ["Read"], "safe_commands": ["pwd"]})
        try:
            cfg = load_config(env={"AGENT_STACK_CONFIG": path}, home=self.home)
            self.assertEqual(cfg["safe_tools"], ["Read"])
            self.assertEqual(cfg["safe_commands"], ["pwd"])
        finally:
            os.unlink(path)

    def test_rules_file_cannot_override_provider_or_credentials(self):
        path = write_cfg({"api_key": "from-file"})
        try:
            with self.assertRaises(ValueError):
                load_config(env={"AGENT_STACK_CONFIG": path}, home=self.home)
        finally:
            os.unlink(path)

    def test_invalid_rule_types(self):
        for rules in ({"safe_tools": "Read"}, {"safe_commands": [23]},
                      {"safe_tools": ["Bash"]},
                      {"safe_commands": ["git status; rm -rf /"]}):
            path = write_cfg(rules)
            try:
                with self.subTest(rules=rules), self.assertRaises(ValueError):
                    load_config(env={"AGENT_STACK_CONFIG": path}, home=self.home)
            finally:
                os.unlink(path)


    def test_config_file_provider_used_when_env_absent(self):
        path = write_cfg({"provider": "cloudflare"})
        try:
            cfg = load_config(env={"AGENT_STACK_CONFIG": path,
                                   "CLOUDFLARE_ACCOUNT_ID": "acc123",
                                   "CLOUDFLARE_API_TOKEN": "cf-token"}, home=self.home)
            self.assertEqual(cfg["provider"], "cloudflare")
            self.assertIn("acc123", cfg["endpoint"])
            self.assertEqual(cfg["key_hint"], "")
        finally:
            os.unlink(path)

    def test_env_provider_wins_over_config_file(self):
        path = write_cfg({"provider": "cloudflare"})
        try:
            cfg = load_config(env={"AGENT_STACK_CONFIG": path,
                                   "AGENT_STACK_PROVIDER": "hosted"}, home=self.home)
            self.assertEqual(cfg["provider"], "hosted")
        finally:
            os.unlink(path)

    def test_config_file_invalid_provider(self):
        path = write_cfg({"provider": "aws"})
        try:
            with self.assertRaises(ValueError):
                load_config(env={"AGENT_STACK_CONFIG": path}, home=self.home)
        finally:
            os.unlink(path)

    def test_missing_config_file_ignored(self):
        cfg = load_config(env={"AGENT_STACK_CONFIG": "/nonexistent.json"}, home=self.home)
        self.assertEqual(cfg["safe_tools"], DEFAULT_SAFE_TOOLS)


if __name__ == "__main__":
    unittest.main()
