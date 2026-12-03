#!/usr/bin/env python3
"""Tests for hooks/agent-stack-wiring-hook.py."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / "hooks" / "agent-stack-wiring-hook.py"


class WiringHookTests(unittest.TestCase):
    def run_hook(self, *args, payload=None):
        text = None
        if payload is not None:
            text = payload if isinstance(payload, str) else json.dumps(payload)
        return subprocess.run(
            [sys.executable, "-I", str(HOOK), *args],
            input=text,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_claude_payload_emits_phase_reminders(self):
        expectations = {
            "codework": ("educate-me", "feature-maze", "observability-by-design", "atomic-change"),
            "brainstorming": ("educate-me", "feature-maze", "observability-by-design"),
            "tdd": ("atomic-change", "build-the-lever"),
            "systematic-debugging": ("educate-me", "build-the-lever"),
        }
        for skill, expected_terms in expectations.items():
            with self.subTest(skill=skill):
                proc = self.run_hook(
                    payload={"tool_name": "Skill", "tool_input": {"skill": skill}}
                )
                self.assertEqual(proc.returncode, 0)
                self.assertEqual(proc.stdout, "")
                for term in expected_terms:
                    self.assertIn(term, proc.stderr)
                self.assertNotIn("mindset-", proc.stderr)
                self.assertNotIn("mindset", proc.stderr.lower())

    def test_agy_payload_with_skill_arg_and_name_arg(self):
        proc = self.run_hook(
            payload={
                "hookEventName": "PreToolUse",
                "toolCall": {"name": "Skill", "args": {"skill": "brainstorming"}},
            }
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("educate-me", proc.stderr)
        self.assertNotIn("mindset-", proc.stderr)

        proc_name = self.run_hook(
            payload={
                "hookEventName": "PreToolUse",
                "toolCall": {"name": "Skill", "args": {"name": "tdd"}},
            }
        )
        self.assertEqual(proc_name.returncode, 0)
        self.assertIn("build-the-lever", proc_name.stderr)
        self.assertNotIn("mindset-", proc_name.stderr)

    def test_cli_skill_flag(self):
        proc = self.run_hook("--skill", "codework")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, "")
        self.assertIn("atomic-change", proc.stderr)
        self.assertIn("observability-by-design", proc.stderr)
        self.assertNotIn("mindset-", proc.stderr)

        proc_unknown = self.run_hook("--skill", "nonexistent-skill")
        self.assertEqual(proc_unknown.returncode, 0)
        self.assertEqual(proc_unknown.stderr, "")

    def test_plugin_namespaced_skill_names(self):
        for payload in (
            {"tool_name": "Skill", "tool_input": {"skill": "agent-stack:codework"}},
            {"toolCall": {"name": "Skill", "args": {"skill": "agent-stack:codework"}}},
        ):
            with self.subTest(payload=payload):
                proc = self.run_hook(payload=payload)
                self.assertEqual(proc.returncode, 0)
                self.assertIn("educate-me", proc.stderr)
                self.assertNotIn("mindset-", proc.stderr)

        proc_cli = self.run_hook("--skill", "agent-stack:systematic-debugging")
        self.assertEqual(proc_cli.returncode, 0)
        self.assertIn("build-the-lever", proc_cli.stderr)
        self.assertNotIn("mindset-", proc_cli.stderr)

    def test_unrelated_tools_are_silent_and_exit_0(self):
        unrelated = (
            {"tool_name": "Read", "tool_input": {"file_path": "/tmp/a"}},
            {"tool_name": "Bash", "tool_input": {"command": "git status"}},
            {"toolCall": {"name": "read_file", "args": {"Path": "/tmp/a"}}},
            {"toolCall": {"name": "run_command", "args": {"name": "codework"}}},
        )
        for payload in unrelated:
            with self.subTest(payload=payload):
                proc = self.run_hook(payload=payload)
                self.assertEqual(proc.returncode, 0)
                self.assertEqual(proc.stdout, "")
                self.assertEqual(proc.stderr, "")

    def test_malformed_json_never_blocks(self):
        for bad in ("{not json", "", "[]", "null", "42"):
            with self.subTest(bad=bad):
                proc = self.run_hook(payload=bad)
                self.assertEqual(proc.returncode, 0)
                self.assertEqual(proc.stdout, "")


if __name__ == "__main__":
    unittest.main()
