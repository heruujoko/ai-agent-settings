"""Exercise the omp hook with a real Node process and stub adjudicator."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
NODE = shutil.which("node")


def has_native_ts(node):
    try:
        out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10).stdout
        major, minor = (int(p) for p in out.strip().lstrip("v").split(".")[:2])
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return (major, minor) >= (23, 6) or (major == 22 and minor >= 18)



@unittest.skipUnless(NODE and has_native_ts(NODE), "node with native TypeScript type stripping unavailable")
class OmpExtensionTests(unittest.TestCase):
    def test_verdicts_and_failures(self):
        with tempfile.TemporaryDirectory() as temp:
            tmp = Path(temp)
            stub = tmp / "stub.py"
            stub.write_text('''import json, os, sys, time\npayload = json.load(sys.stdin)\nopen(os.environ["CAPTURE"], "w").write(json.dumps(payload))\nmode = os.environ["MODE"]\nif mode == "timeout": time.sleep(2)\nif mode == "crash":\n print("stub error", file=sys.stderr); sys.exit(7)\nif mode == "garbage": print("oops")\nelif mode == "unknown": print(json.dumps({"decision":"maybe"}))\nelse: print(json.dumps({"decision": mode, "reason": "stub reason"}))\n''')
            driver = tmp / "driver.mjs"
            driver.write_text('''import register from process.argv[2];
let handler;
register({on: (name, fn) => { if (name === "tool_call") handler = fn; }});
const result = await handler({toolName:"read",input:{path:"a"},toolCallId:"id"}, {cwd:"/tmp",hasUI:process.env.UI === "yes",ui:{confirm:async () => process.env.CONFIRM === "yes"}});
console.log(JSON.stringify(result ?? null));
'''.replace('import register from process.argv[2];', 'const {default: register} = await import(process.argv[2]);'))
            cases = [("allow", "no", "no", None), ("deny", "yes", "yes", "stub reason"), ("ask", "yes", "yes", None), ("ask", "yes", "no", "stub reason"), ("ask", "no", "no", "stub reason"), ("crash", "no", "no", "7"), ("garbage", "no", "no", "parse"), ("unknown", "no", "no", "unknown"), ("timeout", "no", "no", "timeout")]
            for mode, ui, confirm, expected in cases:
                with self.subTest(mode=mode, ui=ui, confirm=confirm):
                    env = {**os.environ, "AGENT_STACK_OMP_ADJUDICATOR": str(stub), "AGENT_STACK_OMP_TIMEOUT_MS": "200" if mode == "timeout" else "5000", "CAPTURE": str(tmp / "capture"), "MODE": mode, "UI": ui, "CONFIRM": confirm}
                    result = subprocess.run([NODE, str(driver), (ROOT / "harnesses/omp/extensions/agent-stack.ts").as_uri()], env=env, capture_output=True, text=True, timeout=10, check=True)
                    value = json.loads(result.stdout)
                    if expected is None:
                        self.assertIsNone(value)
                    else:
                        self.assertTrue(value["block"])
                        self.assertTrue(value["reason"].startswith("agent-stack jev:"))
                        self.assertIn(expected, value["reason"])
                    self.assertEqual(json.loads((tmp / "capture").read_text()), {"tool_name": "read", "tool_input": {"path": "a"}, "cwd": "/tmp"})


if __name__ == "__main__":
    unittest.main()
