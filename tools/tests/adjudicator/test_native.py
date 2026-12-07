import contextlib
import io
import json
import unittest
from unittest.mock import patch

from helpers import HomeTestCase
import adjudicator


class NativeDecisionTests(HomeTestCase):
    def run_native(self, answer=None, error=None, payload=None, env=None, flag="--claude"):
        payload = payload or {"tool_name": "Bash", "tool_input": {"command": "make"}}
        harness = "codex" if flag in ("--codex", "--codex-permission") else "claude"
        cfg = adjudicator.load_config(env={"JEV_API_KEY": "test", **(env or {})},
                                      harness=harness, home=self.home)
        out = io.StringIO()
        with patch.object(adjudicator.sys, "argv", ["adjudicator.py", flag]), \
                patch.object(adjudicator.sys, "stdin", io.StringIO(json.dumps(payload))), \
                patch.object(adjudicator, "load_config", return_value=cfg), \
                patch.object(adjudicator, "real_post", return_value=answer, side_effect=error), \
                contextlib.redirect_stdout(out):
            adjudicator.main()
        return json.loads(out.getvalue())

    def test_only_confident_human_ask_is_eligible(self):
        for choice in ("allowed", "rejected", "human_ask", "unknown"):
            for confidence in (None, False, -1, 0.2, 0.9, 2, float('nan'), float('inf')):
                with self.subTest(choice=choice, confidence=confidence):
                    result = self.run_native({"type": "choice", "choice": choice,
                                              "confidence": confidence})
                    self.assertEqual(result["respect_saved_permission"],
                                     choice == "human_ask" and confidence == 0.9)

    def test_failures_and_input_cannot_claim_consent(self):
        cases = (
            {"answer": {"type": "score", "choice": "human_ask", "confidence": 1}},
            {"error": OSError("secret")},
            {"env": {"JEV_API_KEY": ""}},
            {"payload": {"tool_name": "Bash", "tool_input": {"command": "x" * 8193},
                         "respect_saved_permission": True}},
        )
        for case in cases:
            with self.subTest(case=case):
                result = self.run_native(**case)
                self.assertEqual(result["decision"], "ask")
                self.assertFalse(result["respect_saved_permission"])
                self.assertNotIn("test-token", result["reason"])

    def test_fast_path_is_not_a_saved_permission(self):
        result = self.run_native(payload={"tool_name": "Read", "tool_input": {}})
        self.assertEqual(result["decision"], "allow")
        self.assertFalse(result["respect_saved_permission"])

    def test_codex_allowed_continues_without_permission_decision(self):
        result = self.run_native(
            {"type": "choice", "choice": "allowed", "confidence": 0.95},
            flag="--codex",
        )
        self.assertEqual(result, {})

    def test_codex_safe_calls_go_to_jev(self):
        for flag in ("--codex", "--codex-permission"):
            for payload in ({"tool_name": "Read", "tool_input": {}},
                            {"tool_name": "Bash", "tool_input": {"command": "git status"}}):
                with self.subTest(flag=flag, payload=payload):
                    result = self.run_native(
                        {"type": "choice", "choice": "rejected", "confidence": 0.95},
                        payload=payload, flag=flag)
                    output = result["hookSpecificOutput"]
                    if flag == "--codex":
                        self.assertEqual(output["permissionDecision"], "deny")
                    else:
                        self.assertEqual(output["decision"]["behavior"], "deny")

    def test_codex_safe_calls_unavailable_fail_safely(self):
        for payload in ({"tool_name": "Read", "tool_input": {}},
                        {"tool_name": "Bash", "tool_input": {"command": "git status"}}):
            with self.subTest(payload=payload):
                result = self.run_native(payload=payload, flag="--codex", error=OSError("unavailable"))
                self.assertEqual(result["hookSpecificOutput"]["permissionDecision"], "deny")
                self.assertEqual(self.run_native(payload=payload, flag="--codex-permission",
                                                 error=OSError("unavailable")), {})

    def test_codex_ask_and_transport_failure_deny(self):
        for case in ({"answer": {"type": "choice", "choice": "human_ask", "confidence": 0.9}},
                     {"error": OSError("unavailable")}):
            with self.subTest(case=case):
                result = self.run_native(flag="--codex", **case)
                self.assertEqual(result["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_codex_unexpected_error_denies(self):
        result = self.run_native(flag="--codex", error=RuntimeError("private detail"))
        verdict = result["hookSpecificOutput"]
        self.assertEqual(verdict["permissionDecision"], "deny")
        self.assertNotIn("private detail", verdict["permissionDecisionReason"])

    def test_codex_permission_request_verdicts(self):
        for choice, expected in (("allowed", None), ("rejected", "deny"),
                                 ("human_ask", None), ("unknown", None)):
            with self.subTest(choice=choice):
                result = self.run_native({"type": "choice", "choice": choice,
                                          "confidence": 0.95}, flag="--codex-permission")
                if expected is None:
                    self.assertEqual(result, {})
                else:
                    output = result["hookSpecificOutput"]
                    self.assertEqual(output["hookEventName"], "PermissionRequest")
                    self.assertEqual(output["decision"]["behavior"], expected)

    def test_permission_request_context_includes_unknown_scope_and_reason(self):
        cfg = adjudicator.load_config(env={"JEV_API_KEY": "test"}, harness="codex", home=self.home)
        payload = {"hook_event_name": "PermissionRequest", "tool_name": "Bash",
                   "tool_input": {"command": "make", "description": "Network access"},
                   "cwd": "/repo", "permission_mode": "default"}
        captured = []
        def post(body, _cfg):
            captured.append(body)
            return {"type": "choice", "choice": "allowed", "confidence": 0.99}
        out = io.StringIO()
        with patch.object(adjudicator.sys, "argv", ["adjudicator.py", "--codex-permission"]), \
                patch.object(adjudicator.sys, "stdin", io.StringIO(json.dumps(payload))), \
                patch.object(adjudicator, "load_config", return_value=cfg), \
                patch.object(adjudicator, "real_post", side_effect=post), \
                contextlib.redirect_stdout(out):
            adjudicator.main()
        self.assertEqual(json.loads(out.getvalue()), {})
        state = captured[0]["state"]
        self.assertEqual(state["hook_event"], "PermissionRequest")
        self.assertEqual(state["approval_scope"], "unknown")
        self.assertEqual(state["permission_mode"], "default")
        self.assertIn("Network access", state["input"])
        self.assertIn("sandbox", captured[0]["questions"]["verdict"]["instructions"].lower())

    def test_codex_permission_request_defers_on_errors(self):
        for case in ({"error": OSError("unavailable")},
                     {"error": RuntimeError("unexpected")},
                     {"answer": {"type": "choice", "choice": "allowed", "confidence": 0.1}},
                     {"env": {"JEV_API_KEY": ""}}):
            with self.subTest(case=case):
                self.assertEqual(self.run_native(flag="--codex-permission", **case), {})


if __name__ == "__main__":
    unittest.main()
