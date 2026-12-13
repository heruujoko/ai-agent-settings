import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from helpers import ADJUDICATOR_DIR, HomeTestCase
import adjudicator
import codex_ext


SCRIPT = ADJUDICATOR_DIR / "codex_ext.py"


class CodexIntentTests(unittest.TestCase):
    def run_hook(self, home, args, payload):
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), *args],
            input=payload, text=True, capture_output=True,
            env={"HOME": str(home), "PATH": os.environ.get("PATH", "")},
        )

    def test_user_prompt_is_bounded_private_and_atomic(self):
        with tempfile.TemporaryDirectory() as home:
            result = self.run_hook(home, ["--user-prompt"], json.dumps({
                "session_id": "session-1", "turn_id": "turn:2", "prompt": "x" * 2300,
            }))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "")
            target = Path(home) / ".codex/agent-stack/intent/session-1.json"
            self.assertEqual(json.loads(target.read_text()), {
                "turn_id": "turn:2", "prompt": "x" * 2000,
            })
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            self.assertEqual(target.parent.stat().st_mode & 0o777, 0o700)

    def test_user_prompt_rejects_invalid_ids_and_decodes_bad_utf8(self):
        with tempfile.TemporaryDirectory() as home:
            result = self.run_hook(home, ["--user-prompt"], json.dumps({
                "session_id": "../escape", "turn_id": "turn", "prompt": "prompt",
            }))
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((Path(home) / ".codex/agent-stack/intent/escape.json").exists())
            raw = b'{"session_id":"s","turn_id":"t","prompt":"a\xffb"}'
            result = self.run_hook(home, ["--user-prompt"], raw.decode("utf-8", "replace"))
            self.assertEqual(result.returncode, 0, result.stderr)
            saved = json.loads((Path(home) / ".codex/agent-stack/intent/s.json").read_text())
            self.assertEqual(saved["prompt"], "a\ufffdb")

    def test_dialog_button_and_failure_mapping(self):
        with patch.object(codex_ext.subprocess, "run", return_value=subprocess.CompletedProcess(
                ["osascript"], 0, "button returned:Allow\n", "")) as run:
            self.assertEqual(codex_ext.run_dialog("Title", ["line"]), "allow")
            self.assertEqual(run.call_args.args[0][0], "osascript")
            self.assertNotIn("Title", run.call_args.args[0][2])
        for result in (
            subprocess.CompletedProcess(["osascript"], 0, "button returned:Deny\n", ""),
            subprocess.CompletedProcess(["osascript"], 0, "gave up:true\n", ""),
            subprocess.CompletedProcess(["osascript"], 1, "", "error"),
        ):
            with patch.object(codex_ext.subprocess, "run", return_value=result):
                self.assertEqual(codex_ext.run_dialog("Title", ["line"]), "deny")
        with patch.object(codex_ext.subprocess, "run", side_effect=subprocess.TimeoutExpired("osascript", 125)):
            self.assertEqual(codex_ext.run_dialog("Title", ["line"]), "deny")


class CodexIntentResolutionTests(HomeTestCase):
    def _run(self, payload, answers, dialog_result="deny", env=None):
        cfg = adjudicator.load_config(
            env={"JEV_API_KEY": "test", **(env or {})}, harness="codex", home=self.home)
        captured = []

        def post(body, _cfg):
            captured.append(body)
            value = answers.pop(0)
            if isinstance(value, Exception):
                raise value
            return value

        output = io.StringIO()
        with patch.object(adjudicator.sys, "argv", ["adjudicator.py", "--codex"]), \
                patch.object(adjudicator.sys, "stdin", io.StringIO(json.dumps(payload))), \
                patch.object(adjudicator, "load_config", return_value=cfg), \
                patch.object(adjudicator, "real_post", side_effect=post), \
                patch.object(adjudicator, "codex_ask_dialog", return_value=dialog_result), \
                contextlib.redirect_stdout(output):
            adjudicator.main()
        return json.loads(output.getvalue()), captured

    def _write_intent(self, session="session-1", turn="turn-1", prompt="install MCP server"):
        path = Path(self.home) / ".codex/agent-stack/intent" / f"{session}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"turn_id": turn, "prompt": prompt}))
        return path

    def test_matching_intent_reasks_jev_and_allow_dialog_allows_once(self):
        self._write_intent()
        payload = {"session_id": "session-1", "turn_id": "turn-1",
                   "tool_name": "Bash", "tool_input": {"command": "install"}}
        ask = {"type": "choice", "choice": "human_ask", "confidence": 0.9}
        result, requests = self._run(payload, [ask, ask], dialog_result="allow")
        self.assertEqual(result, {})
        self.assertEqual(len(requests), 2)
        self.assertNotIn("user_request", requests[0]["state"])
        self.assertEqual(requests[1]["state"]["user_request"], "install MCP server")
        self.assertIn("state.user_request", requests[1]["questions"]["verdict"]["instructions"])

    def test_matching_intent_reask_under_cloudflare_envelope(self):
        """Regression: the codex re-ask must unwrap the Cloudflare envelope, not KeyError."""
        self._write_intent()
        payload = {"session_id": "session-1", "turn_id": "turn-1",
                   "tool_name": "Bash", "tool_input": {"command": "install"}}
        ask = {"type": "choice", "choice": "human_ask", "confidence": 0.9}
        result, requests = self._run(
            payload, [ask, ask], dialog_result="allow",
            env={"AGENT_STACK_PROVIDER": "cloudflare", "CLOUDFLARE_ACCOUNT_ID": "acc123",
                 "CLOUDFLARE_API_TOKEN": "cf-token"})
        self.assertEqual(result, {})
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0]["model"], "typesafe/jev")
        self.assertNotIn("state", requests[0])  # wrapped, not top-level
        self.assertEqual(requests[1]["input"]["state"]["user_request"], "install MCP server")
        self.assertIn("state.user_request",
                      requests[1]["input"]["questions"]["verdict"]["instructions"])

    def test_stale_intent_is_removed_and_dialog_failure_denies(self):
        path = self._write_intent(turn="old-turn")
        payload = {"session_id": "session-1", "turn_id": "new-turn",
                   "tool_name": "Bash", "tool_input": {"command": "install"}}
        ask = {"type": "choice", "choice": "human_ask", "confidence": 0.9}
        result, requests = self._run(payload, [ask], dialog_result="deny")
        self.assertEqual(len(requests), 1)
        self.assertFalse(path.exists())
        self.assertEqual(result["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("approval dialog", result["hookSpecificOutput"]["permissionDecisionReason"])

    def test_rejected_verdict_and_provider_error_never_show_dialog(self):
        payload = {"session_id": "session-1", "turn_id": "turn-1",
                   "tool_name": "Bash", "tool_input": {"command": "install"}}
        self._write_intent()
        rejected = {"type": "choice", "choice": "rejected", "confidence": 0.95}
        with patch.object(adjudicator, "codex_ask_dialog") as dialog:
            result, requests = self._run(payload, [rejected])
            self.assertEqual(len(requests), 1)
            dialog.assert_not_called()
        with patch.object(adjudicator, "codex_ask_dialog") as dialog:
            result, _ = self._run(payload, [OSError("provider unavailable")])
            self.assertEqual(result["hookSpecificOutput"]["permissionDecision"], "deny")
            dialog.assert_not_called()


if __name__ == "__main__":
    unittest.main()
