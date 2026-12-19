"""Strict per-harness config and profile isolation tests."""
import json
import os
import unittest

from helpers import HomeTestCase, clean_env
import adjudicator
import profiles


class HarnessIsolationTests(HomeTestCase):
    def _write_harness_config(self, harness, data):
        d = profiles.store_dir(self.home, harness=harness)
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "config.json")
        with open(path, "w") as f:
            json.dump(data, f)
        return path

    def test_claude_reads_only_claude_store_when_present_and_absent(self):
        # Populate agy and codex with custom configs and profiles; claude absent
        self._write_harness_config("agy", {"safe_tools": ["read_file"], "safe_commands": ["pwd"]})
        self._write_harness_config("codex", {"safe_tools": ["Glob"], "safe_commands": ["pwd"]})
        profiles.switch("browsing", self.home, harness="agy")
        profiles.switch("office-design", self.home, harness="codex")

        # Claude absent -> gets claude defaults, never agy/codex
        cfg_absent = adjudicator.load_config(env=clean_env(self.home), harness="claude", home=self.home)
        self.assertEqual(cfg_absent["safe_tools"], adjudicator.DEFAULT_SAFE_TOOLS)
        self.assertEqual(cfg_absent["safe_commands"], adjudicator.DEFAULT_SAFE_COMMANDS)
        self.assertEqual(profiles.load(self.home, harness="claude")["name"], "developer")

        # Claude present -> reads only claude config and profile
        self._write_harness_config("claude", {"safe_tools": ["Read"], "safe_commands": ["git status"]})
        profiles.switch("office-design", self.home, harness="claude")
        cfg_present = adjudicator.load_config(env=clean_env(self.home), harness="claude", home=self.home)
        self.assertEqual(cfg_present["safe_tools"], ["Read"])
        self.assertEqual(cfg_present["safe_commands"], ["git status"])
        self.assertEqual(profiles.load(self.home, harness="claude")["name"], "office-design")

    def test_agy_reads_only_gemini_store_when_present_and_absent(self):
        # Populate claude and codex; agy absent
        self._write_harness_config("claude", {"safe_tools": ["Read"], "safe_commands": ["pwd"]})
        self._write_harness_config("codex", {"safe_tools": ["Glob"], "safe_commands": ["pwd"]})
        profiles.switch("browsing", self.home, harness="claude")
        profiles.switch("office-design", self.home, harness="codex")

        # Agy absent -> gets agy defaults, never claude/codex
        cfg_absent = adjudicator.load_config(env=clean_env(self.home), harness="agy", home=self.home)
        self.assertEqual(cfg_absent["safe_tools"], adjudicator.AGY_SAFE_TOOLS)
        self.assertEqual(cfg_absent["safe_commands"], adjudicator.DEFAULT_SAFE_COMMANDS)
        self.assertEqual(profiles.load(self.home, harness="agy")["name"], "developer")

        # Agy present -> reads only ~/.gemini/agent-stack/*
        self._write_harness_config("agy", {"safe_tools": ["read_file"], "safe_commands": ["git status"]})
        profiles.switch("browsing", self.home, harness="agy")
        cfg_present = adjudicator.load_config(env=clean_env(self.home), harness="agy", home=self.home)
        self.assertEqual(cfg_present["safe_tools"], ["read_file"])
        self.assertEqual(cfg_present["safe_commands"], ["git status"])
        self.assertEqual(profiles.load(self.home, harness="agy")["name"], "browsing")

    def test_codex_reads_only_codex_store_when_present_and_absent(self):
        # Populate claude and agy; codex absent
        self._write_harness_config("claude", {"safe_tools": ["Read"], "safe_commands": ["pwd"]})
        self._write_harness_config("agy", {"safe_tools": ["read_file"], "safe_commands": ["pwd"]})
        profiles.switch("browsing", self.home, harness="claude")
        profiles.switch("office-design", self.home, harness="agy")

        # Codex absent -> gets codex defaults, never claude/agy
        cfg_absent = adjudicator.load_config(env=clean_env(self.home), harness="codex", home=self.home)
        self.assertEqual(cfg_absent["safe_tools"], adjudicator.DEFAULT_SAFE_TOOLS)
        self.assertEqual(cfg_absent["safe_commands"], adjudicator.DEFAULT_SAFE_COMMANDS)
        self.assertEqual(profiles.load(self.home, harness="codex")["name"], "developer")

        # Codex present -> reads only ~/.codex/agent-stack/*
        self._write_harness_config("codex", {"safe_tools": ["Grep"], "safe_commands": ["git status"]})
        profiles.switch("office-design", self.home, harness="codex")
        cfg_present = adjudicator.load_config(env=clean_env(self.home), harness="codex", home=self.home)
        self.assertEqual(cfg_present["safe_tools"], ["Grep"])
        self.assertEqual(cfg_present["safe_commands"], ["git status"])
        self.assertEqual(profiles.load(self.home, harness="codex")["name"], "office-design")

    def test_omp_reads_only_omp_store_when_present_and_absent(self):
        # Populate claude, agy, and codex; omp absent
        self._write_harness_config("claude", {"safe_tools": ["Read"], "safe_commands": ["pwd"]})
        self._write_harness_config("agy", {"safe_tools": ["read_file"], "safe_commands": ["pwd"]})
        self._write_harness_config("codex", {"safe_tools": ["Glob"], "safe_commands": ["pwd"]})
        profiles.switch("browsing", self.home, harness="claude")
        profiles.switch("office-design", self.home, harness="agy")
        profiles.switch("browsing", self.home, harness="codex")

        # OMP mode & payload support
        self.assertEqual(adjudicator.parse_mode(["--omp"]), "omp")
        payload = {"tool_name": "Bash", "tool_input": {"command": "pwd"}, "cwd": "/tmp"}
        self.assertEqual(adjudicator.normalize_payload(payload, harness="omp"), payload)

        # OMP absent -> gets omp defaults, never claude/agy/codex
        cfg_absent = adjudicator.load_config(env=clean_env(self.home), harness="omp", home=self.home)
        self.assertEqual(cfg_absent["safe_tools"], adjudicator.DEFAULT_SAFE_TOOLS)
        self.assertEqual(cfg_absent["safe_commands"], adjudicator.DEFAULT_SAFE_COMMANDS)
        self.assertEqual(profiles.load(self.home, harness="omp")["name"], "developer")
        self.assertEqual(
            profiles.store_path(self.home, harness="omp"),
            os.path.join(self.home, ".omp", "agent-stack", "profiles.json"),
        )

        # OMP present -> reads only ~/.omp/agent-stack/{config.json,profiles.json}
        self._write_harness_config("omp", {"safe_tools": ["Read"], "safe_commands": ["git status"]})
        profiles.switch("office-design", self.home, harness="omp")
        cfg_present = adjudicator.load_config(env=clean_env(self.home), harness="omp", home=self.home)
        self.assertEqual(cfg_present["safe_tools"], ["Read"])
        self.assertEqual(cfg_present["safe_commands"], ["git status"])
        self.assertEqual(profiles.load(self.home, harness="omp")["name"], "office-design")

        # Other harnesses remain unaffected by omp store
        self.assertEqual(profiles.load(self.home, harness="claude")["name"], "browsing")
        self.assertEqual(profiles.load(self.home, harness="codex")["name"], "browsing")

    def test_omp_normalizes_names_and_uses_fast_paths(self):
        cfg = adjudicator.load_config(env=clean_env(self.home), harness="omp", home=self.home)
        for name in ("bash", "read", "grep", "glob", "write", "edit"):
            payload = {"tool_name": name, "tool_input": {}, "cwd": "/tmp"}
            normalized = adjudicator.normalize_payload(payload, harness="omp")
            self.assertEqual(normalized, {**payload, "tool_name": name.capitalize()})
            self.assertEqual(payload["tool_name"], name)
        self.assertEqual(adjudicator.normalize_payload({"tool_name": "custom"}, harness="omp")["tool_name"], "custom")
        self.assertEqual(adjudicator.normalize_payload({"tool_name": "find"}, harness="omp")["tool_name"], "Grep")
        for name, args, reason in (("read", {}, "safe tool"), ("find", {}, "safe tool"), ("bash", {"command": "git status"}, "safe command")):
            payload = adjudicator.normalize_payload({"tool_name": name, "tool_input": args}, harness="omp")
            decision = adjudicator.evaluate_native(payload, cfg, lambda *_: self.fail("provider called"), harness="omp", home=self.home)
            self.assertEqual(decision[:2], ("allow", "fast path: " + reason))

    def test_explicit_agent_stack_config_overrides_harness_default(self):
        self._write_harness_config("claude", {"safe_tools": ["Read"], "safe_commands": ["pwd"]})
        override_path = os.path.join(self.home, "override.json")
        with open(override_path, "w") as f:
            json.dump({"safe_tools": ["Glob"], "safe_commands": ["git status"]}, f)

        cfg = adjudicator.load_config(
            env=clean_env(self.home, {"AGENT_STACK_CONFIG": override_path}),
            harness="claude",
            home=self.home,
        )
        self.assertEqual(cfg["safe_tools"], ["Glob"])
        self.assertEqual(cfg["safe_commands"], ["git status"])


if __name__ == "__main__":
    unittest.main()
