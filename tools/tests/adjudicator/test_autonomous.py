"""--claude --autonomous: extra guidance only; every failure path stays strict."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch

from helpers import HomeTestCase
import adjudicator
import profiles

CUSTOM = {"purpose": "Data work", "routine_tasks": ["run notebooks"], "ask_before": ["uploads"]}
ALLOWED = {"type": "choice", "choice": "allowed", "confidence": 0.9}
AUTONOMOUS_ARGV = ["--claude", "--autonomous"]


class AutonomousTests(HomeTestCase):
    def cfg(self, provider="hosted", key="test"):
        env = {"JEV_API_KEY": key}
        if provider == "cloudflare":
            env = {"AGENT_STACK_PROVIDER": "cloudflare", "CLOUDFLARE_ACCOUNT_ID": "acc123",
                   "CLOUDFLARE_API_TOKEN": key}
        return adjudicator.load_config(env=env, home=self.home)

    def run_main(self, argv, answer=ALLOWED, payload=None, key="test", error=None, env=None):
        """Run main() with the provider mocked; return (verdict, posted bodies)."""
        payload = payload or {"tool_name": "Bash", "tool_input": {"command": "make"}, "cwd": "/repo"}
        bodies = []

        def post(body, _cfg):
            bodies.append(body)
            if error:
                raise error
            return answer

        out = io.StringIO()
        with patch.object(adjudicator.sys, "argv", ["adjudicator.py", *argv]), \
                patch.object(adjudicator.sys, "stdin", io.StringIO(json.dumps(payload))), \
                patch.dict(adjudicator.os.environ, env or {}), \
                patch.object(adjudicator, "load_config", return_value=self.cfg(key=key)), \
                patch.object(adjudicator, "real_post", side_effect=post), \
                contextlib.redirect_stdout(out):
            adjudicator.main()
        return json.loads(out.getvalue()), bodies

    def instructions(self, body):
        return body.get("input", body)["questions"]["verdict"]["instructions"]

    def test_guidance_is_appended_for_builtin_and_custom_profiles(self):
        profiles.create({"name": "data", **CUSTOM}, home=self.home)
        payload = {"tool_name": "Bash", "tool_input": {"command": "make"}, "cwd": "/repo"}
        for name in ("developer", "browsing", "data"):
            profiles.switch(name, home=self.home)
            profile = profiles.load(home=self.home)
            for provider in ("hosted", "cloudflare"):
                with self.subTest(profile=name, provider=provider):
                    cfg = self.cfg(provider)
                    strict = adjudicator.build_request(payload, cfg, profile=profile)
                    relaxed = adjudicator.build_request(payload, cfg, profile=profile,
                                                        autonomous=True)
                    base = profiles.SECURITY + " " + profile["guidance"]
                    self.assertEqual(self.instructions(strict), base)
                    self.assertEqual(self.instructions(relaxed),
                                     base + " " + profiles.AUTONOMOUS)
                    # Nothing but the instructions may differ.
                    relaxed.get("input", relaxed)["questions"]["verdict"]["instructions"] = base
                    self.assertEqual(relaxed, strict)

    def test_only_the_exact_claude_combination_is_accepted(self):
        self.assertEqual(adjudicator.parse_mode(AUTONOMOUS_ARGV), "claude")
        for bad in (["--autonomous"], ["--autonomous", "--claude"],
                    ["--claude", "--autonomous", "--autonomous"],
                    ["--claude", "--autonomous", "x"], ["--claude", "--autonomous=1"],
                    ["--agy", "--autonomous"], ["--omp", "--autonomous"],
                    ["--codex", "--autonomous"], ["--codex-permission", "--autonomous"]):
            with self.subTest(argv=bad), self.assertRaises(ValueError):
                adjudicator.parse_mode(bad)

    def test_flag_reaches_provider_and_marks_verdict(self):
        verdict, bodies = self.run_main(AUTONOMOUS_ARGV)
        self.assertTrue(self.instructions(bodies[0]).endswith(profiles.AUTONOMOUS))
        self.assertEqual(verdict, {"decision": "allow",
                                   "reason": "[l3] jev: allowed (confidence 0.9)",
                                   "respect_saved_permission": False})

    def test_payload_and_environment_cannot_enable_it(self):
        payload = {"tool_name": "Bash", "cwd": "/repo", "autonomous": True,
                   "argv": AUTONOMOUS_ARGV,
                   "tool_input": {"command": "make --autonomous", "autonomous": True}}
        verdict, bodies = self.run_main(["--claude"], payload=payload,
                                        env={"AGENT_STACK_AUTONOMOUS": "1"})
        self.assertNotIn(profiles.AUTONOMOUS, self.instructions(bodies[0]))
        self.assertEqual(verdict["reason"], "jev: allowed (confidence 0.9)")

    def test_verdict_mapping_is_unchanged(self):
        for choice, confidence, decision, eligible in (
                ("allowed", 0.49, "ask", False), ("rejected", 0.9, "deny", False),
                ("human_ask", 0.9, "ask", True), ("human_ask", 0.2, "ask", False)):
            with self.subTest(choice=choice, confidence=confidence):
                verdict, _ = self.run_main(AUTONOMOUS_ARGV, answer={
                    "type": "choice", "choice": choice, "confidence": confidence})
                self.assertEqual(verdict["decision"], decision)
                self.assertEqual(verdict["respect_saved_permission"], eligible)
                self.assertTrue(verdict["reason"].startswith("[l3] jev: "))

    def test_failures_still_ask_without_marker(self):
        big = {"tool_name": "Bash", "tool_input": {"command": "x" * 8193}}
        for case in ({"key": ""}, {"error": OSError("down")}, {"answer": {"type": "score"}},
                     {"payload": big}):
            with self.subTest(case=list(case)):
                verdict, _ = self.run_main(AUTONOMOUS_ARGV, **case)
                self.assertEqual(verdict["decision"], "ask")
                self.assertFalse(verdict["respect_saved_permission"])
                self.assertNotIn("[l3]", verdict["reason"])

    def test_fast_path_reason_is_unchanged(self):
        verdict, bodies = self.run_main(AUTONOMOUS_ARGV,
                                        payload={"tool_name": "Read", "tool_input": {}})
        self.assertEqual((verdict["decision"], verdict["reason"]),
                         ("allow", "fast path: safe tool"))
        self.assertEqual(bodies, [])


if __name__ == "__main__":
    unittest.main()
