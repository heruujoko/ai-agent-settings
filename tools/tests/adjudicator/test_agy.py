"""Tests for Antigravity (agy) support across profiles and adjudicator."""
import contextlib
import io
import json
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from helpers import ADJUDICATOR_SCRIPT, HomeTestCase, PROFILES_SCRIPT, clean_env
import adjudicator
import profiles


def agy_payload(name, args=None, cwd="/tmp/work"):
    tool_call = {"name": name, "id": "call_1"}
    if args is not None:
        tool_call["args"] = args
    return {
        "hookEventName": "PreToolUse",
        "cwd": cwd,
        "toolCall": tool_call,
    }


class AgyProfilesTests(HomeTestCase):
    def run_profiles_cli(self, argv, stdin_text="", home=None):
        target_home = self.home if home is None else home
        return subprocess.run(
            [sys.executable, "-I", PROFILES_SCRIPT, *argv],
            input=stdin_text, capture_output=True, text=True,
            env=clean_env(target_home), timeout=10,
        )

    def test_store_paths_isolated_per_harness(self):
        self.assertEqual(
            profiles.store_dir(self.home, harness="claude"),
            os.path.join(self.home, ".claude", "agent-stack"),
        )
        self.assertEqual(
            profiles.store_dir(self.home, harness="agy"),
            os.path.join(self.home, ".gemini", "agent-stack"),
        )
        self.assertEqual(
            profiles.store_dir(self.home, harness="codex"),
            os.path.join(self.home, ".codex", "agent-stack"),
        )
        self.assertEqual(
            profiles.store_path(self.home, harness="agy"),
            os.path.join(self.home, ".gemini", "agent-stack", "profiles.json"),
        )

    def test_unknown_harness_raises(self):
        with self.assertRaises(ValueError):
            profiles.store_dir(self.home, harness="unknown")
        with self.assertRaises(ValueError):
            profiles.load(self.home, harness="unknown")

    def test_agy_and_claude_stores_are_independent(self):
        profiles.switch("browsing", self.home, harness="agy")
        self.assertEqual(profiles.load(self.home, harness="agy")["name"], "browsing")
        self.assertEqual(profiles.load(self.home, harness="claude")["name"], "developer")
        self.assertTrue(os.path.exists(profiles.store_path(self.home, harness="agy")))
        self.assertFalse(os.path.exists(profiles.store_path(self.home, harness="claude")))

    def test_symlink_dot_gemini_parent_refused_without_mkdir(self):
        target = os.path.join(self.home, "real_gemini")
        os.makedirs(target, exist_ok=True)
        os.symlink(target, os.path.join(self.home, ".gemini"))

        with self.assertRaises(ValueError) as ctx:
            profiles.read_store(self.home, harness="agy")
        self.assertIn(".gemini", str(ctx.exception))
        self.assertFalse(os.path.exists(os.path.join(target, "agent-stack")))

        with self.assertRaises(ValueError) as ctx:
            profiles.switch("browsing", self.home, harness="agy")
        self.assertIn(".gemini", str(ctx.exception))
        self.assertFalse(os.path.exists(os.path.join(target, "agent-stack")))

    def test_symlink_dot_gemini_agent_stack_dir_refused(self):
        gemini_dir = os.path.join(self.home, ".gemini")
        os.makedirs(gemini_dir, exist_ok=True)
        target = os.path.join(self.home, "real_agent_stack")
        os.makedirs(target, exist_ok=True)
        os.symlink(target, os.path.join(gemini_dir, "agent-stack"))

        with self.assertRaises(ValueError) as ctx:
            profiles.read_store(self.home, harness="agy")
        self.assertIn(".gemini/agent-stack", str(ctx.exception))

    def test_cli_agy_list_show_switch_create(self):
        proc = self.run_profiles_cli(["--agy", "list"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out["active"], "developer")
        self.assertEqual(set(out["builtin"]), {"developer", "office-design", "browsing"})
        self.assertEqual(out["custom"], {})

        proc = self.run_profiles_cli(["--agy", "switch", "office-design"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["active"], "office-design")

        proc = self.run_profiles_cli(["--agy", "show"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["active"], "office-design")

        # Claude store remains untouched
        proc_claude = self.run_profiles_cli(["show"])
        self.assertEqual(proc_claude.returncode, 0, proc_claude.stderr)
        self.assertEqual(json.loads(proc_claude.stdout)["active"], "developer")

        spec = {
            "name": "agy-custom",
            "purpose": "Antigravity custom workflow",
            "routine_tasks": ["Read files"],
            "ask_before": ["Delete files"],
        }
        proc = self.run_profiles_cli(["--agy", "create"], json.dumps(spec))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        created = json.loads(proc.stdout)
        self.assertEqual(created["created"], "agy-custom")
        self.assertEqual(created["active"], "office-design")
        self.assertIn("agy-custom", profiles.read_store(self.home, harness="agy")["custom"])
        self.assertEqual(profiles.read_store(self.home, harness="claude")["custom"], {})


class AgyAdapterTests(HomeTestCase):
    def run_agy_hook(self, payload, extra=None, argv=None):
        text = payload if isinstance(payload, str) else json.dumps(payload)
        args = ["--agy"] if argv is None else argv
        return subprocess.run(
            [sys.executable, "-I", ADJUDICATOR_SCRIPT, *args],
            input=text, capture_output=True, text=True, timeout=10,
            env=clean_env(self.home, extra),
        )

    def test_parse_mode(self):
        self.assertEqual(adjudicator.parse_mode([]), "classic")
        self.assertEqual(adjudicator.parse_mode(["--claude"]), "claude")
        self.assertEqual(adjudicator.parse_mode(["--agy"]), "agy")
        self.assertEqual(adjudicator.parse_mode(["--codex"]), "codex")
        for bad in (["--unknown"], ["--native"], ["--agy", "--claude"], ["agy"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                adjudicator.parse_mode(bad)

    def test_normalize_payload_agy_valid_and_omitted_args(self):
        p = adjudicator.normalize_payload(
            agy_payload("read_file", {"Path": "/tmp/a.txt"}, cwd="/tmp/proj"),
            harness="agy",
        )
        self.assertEqual(p, {
            "tool_name": "read_file",
            "tool_input": {"Path": "/tmp/a.txt"},
            "cwd": "/tmp/proj",
        })

        p_no_args = adjudicator.normalize_payload(agy_payload("list_dir", args=None), harness="agy")
        self.assertEqual(p_no_args["tool_name"], "list_dir")
        self.assertEqual(p_no_args["tool_input"], {})

        p_none_args = adjudicator.normalize_payload(
            {"toolCall": {"name": "list_dir", "args": None}}, harness="agy"
        )
        self.assertEqual(p_none_args, {"tool_name": "list_dir", "tool_input": {}, "cwd": ""})

    def test_normalize_payload_agy_malformed_raises(self):
        bad_payloads = (
            None,
            [],
            {},
            {"toolCall": "not-a-dict"},
            {"toolCall": {}},
            {"toolCall": {"name": ""}},
            {"toolCall": {"name": 123}},
            {"toolCall": {"name": "read_file", "args": ["list"]}},
            {"toolCall": {"name": "read_file", "args": {}}, "cwd": 123},
        )
        for bad in bad_payloads:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                adjudicator.normalize_payload(bad, harness="agy")

    def test_load_config_agy_defaults_and_restrictive_rules(self):
        cfg = adjudicator.load_config(env=clean_env(self.home), harness="agy", home=self.home)
        self.assertEqual(cfg["safe_tools"], adjudicator.AGY_SAFE_TOOLS)
        self.assertEqual(cfg["safe_commands"], adjudicator.DEFAULT_SAFE_COMMANDS)

        # Subset of AGY_SAFE_TOOLS is allowed
        cfg_path = os.path.join(self.home, "config.json")
        with open(cfg_path, "w") as f:
            json.dump({"safe_tools": ["read_file", "grep_search"]}, f)
        cfg2 = adjudicator.load_config(
            env=clean_env(self.home, {"AGENT_STACK_CONFIG": cfg_path}),
            harness="agy", home=self.home,
        )
        self.assertEqual(cfg2["safe_tools"], ["read_file", "grep_search"])

        # run_command and Bash must be rejected
        for forbidden in (["run_command"], ["Bash"], ["Read"]):
            with open(cfg_path, "w") as f:
                json.dump({"safe_tools": forbidden}, f)
            with self.subTest(forbidden=forbidden), self.assertRaises(ValueError):
                adjudicator.load_config(
                    env=clean_env(self.home, {"AGENT_STACK_CONFIG": cfg_path}),
                    harness="agy", home=self.home,
                )

    def test_agy_safe_tools_fast_path(self):
        cfg = adjudicator.load_config(env=clean_env(self.home), harness="agy", home=self.home)
        called = False

        def fake_post(body, c):
            nonlocal called
            called = True
            return {}

        for tool in adjudicator.AGY_SAFE_TOOLS:
            with self.subTest(tool=tool):
                payload = adjudicator.normalize_payload(agy_payload(tool, {"Path": "/tmp/x"}), harness="agy")
                decision, reason, eligible = adjudicator.evaluate_native(payload, cfg, fake_post, harness="agy")
                self.assertEqual(decision, "allow")
                self.assertIn("fast path", reason)
                self.assertFalse(eligible)
                self.assertFalse(called)

    def test_agy_run_command_fast_path_and_guards(self):
        cfg = adjudicator.load_config(
            env=clean_env(self.home, {"AGENT_STACK_API_KEY": "test-key"}),
            harness="agy", home=self.home,
        )

        def fake_post(body, c):
            return {"type": "choice", "choice": "human_ask", "confidence": 0.9}

        # Safe exact sandboxed non-daemon command -> fast path allow
        for cmd in ("git status", "pwd"):
            payload = adjudicator.normalize_payload(
                agy_payload("run_command", {"CommandLine": cmd, "WaitMsBeforeAsync": 5000}),
                harness="agy",
            )
            decision, reason, _ = adjudicator.evaluate_native(payload, cfg, fake_post, harness="agy")
            self.assertEqual(decision, "allow")
            self.assertIn("fast path", reason)

        # BypassSandbox, IsDaemon, or compound commands must NOT fast-path
        guarded = (
            {"CommandLine": "git status", "BypassSandbox": True},
            {"CommandLine": "pwd", "IsDaemon": True},
            {"CommandLine": "git status && rm -rf /"},
            {"CommandLine": "pwd; id"},
        )
        for args in guarded:
            with self.subTest(args=args):
                posted = []

                def record_post(body, c):
                    posted.append(body)
                    return {"type": "choice", "choice": "human_ask", "confidence": 0.9}

                payload = adjudicator.normalize_payload(agy_payload("run_command", args), harness="agy")
                decision, _, eligible = adjudicator.evaluate_native(payload, cfg, record_post, harness="agy")
                self.assertEqual(len(posted), 1)
                self.assertEqual(decision, "ask")
                self.assertTrue(eligible)

    def test_agy_verdict_mapping_allow_deny_ask_force_ask(self):
        cfg = adjudicator.load_config(
            env=clean_env(self.home, {"AGENT_STACK_API_KEY": "test-key"}),
            harness="agy", home=self.home,
        )
        payload_json = json.dumps(agy_payload("write_file", {"Path": "/tmp/a", "Content": "hi"}))

        cases = [
            ({"type": "choice", "choice": "allowed", "confidence": 0.9}, "allow"),
            ({"type": "choice", "choice": "rejected", "confidence": 0.9}, "deny"),
            ({"type": "choice", "choice": "human_ask", "confidence": 0.9}, "ask"),
            ({"type": "choice", "choice": "human_ask", "confidence": 0.2}, "force_ask"),
            ({"type": "choice", "choice": "allowed", "confidence": 0.2}, "force_ask"),
        ]
        for answer, expected_decision in cases:
            with self.subTest(answer=answer):
                out, err = io.StringIO(), io.StringIO()
                with patch.object(adjudicator, "load_config", return_value=cfg), \
                        patch.object(adjudicator, "real_post", return_value=answer), \
                        patch.object(adjudicator.sys, "argv", ["adjudicator.py", "--agy"]), \
                        patch.object(adjudicator.sys, "stdin", io.StringIO(payload_json)), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    adjudicator.main()
                self.assertEqual(err.getvalue(), "")
                result = json.loads(out.getvalue())
                self.assertEqual(set(result), {"decision", "reason"})
                self.assertEqual(result["decision"], expected_decision)

    def test_agy_corrupt_gemini_profile_force_asks_even_on_fast_path(self):
        os.makedirs(profiles.store_dir(self.home, harness="agy"), exist_ok=True)
        with open(profiles.store_path(self.home, harness="agy"), "wb") as f:
            f.write(b"not valid json")
        proc = self.run_agy_hook(agy_payload("read_file", {"Path": "/tmp/a"}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["decision"], "force_ask")
        self.assertIn("agent-stack unavailable", result["reason"])

    def test_agy_missing_key_oversized_malformed_and_transport_error_force_ask(self):
        # Missing API key
        proc = self.run_agy_hook(agy_payload("write_file", {"Path": "/tmp/a"}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["decision"], "force_ask")

        # Oversized input
        proc = self.run_agy_hook(
            agy_payload("write_file", {"Content": "x" * 9000}),
            extra={"AGENT_STACK_API_KEY": "test-key"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["decision"], "force_ask")

        # Malformed agy payload (valid JSON, missing toolCall)
        proc = self.run_agy_hook({"notToolCall": True})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["decision"], "force_ask")

        # Transport error
        proc = self.run_agy_hook(
            agy_payload("write_file", {"Path": "/tmp/a"}),
            extra={"AGENT_STACK_API_KEY": "secret-token", "AGENT_STACK_ENDPOINT": "http://127.0.0.1:1/decide",
                   "AGENT_STACK_TIMEOUT": "1"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["decision"], "force_ask")
        self.assertNotIn("secret-token", proc.stdout)
        self.assertNotIn("secret-token", proc.stderr)

    def test_agy_bad_stdin_and_unknown_flag_exit_1(self):
        proc = self.run_agy_hook("not json")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout, "")
        self.assertIn("agent-stack:", proc.stderr)

        proc_flag = self.run_agy_hook(agy_payload("read_file", {}), argv=["--bogus"])
        self.assertEqual(proc_flag.returncode, 1)
        self.assertEqual(proc_flag.stdout, "")
        self.assertIn("agent-stack: ValueError", proc_flag.stderr)


if __name__ == "__main__":
    unittest.main()
