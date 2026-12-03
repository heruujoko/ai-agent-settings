"""Managed homes and credential-free environments for adjudicator tests."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[3]
ADJUDICATOR_DIR = REPO_ROOT / "hooks" / "adjudicator"
ADJUDICATOR_SCRIPT = str(ADJUDICATOR_DIR / "adjudicator.py")
PROFILES_SCRIPT = str(ADJUDICATOR_DIR / "profiles.py")
VALIDATOR_SCRIPT = str(ADJUDICATOR_DIR / "validator.py")

if str(ADJUDICATOR_DIR) not in sys.path:
    sys.path.insert(0, str(ADJUDICATOR_DIR))


def clean_env(home, extra=None):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("AGENT_STACK_", "TRIBUNAL_", "CCV_", "CLOUDFLARE_"))
           and k not in ("JEV_API_KEY", "CLAUDE_CONFIG_DIR",
                         "GEMINI_CONFIG_DIR", "CODEX_HOME", "PLUGIN_ROOT", "PLUGIN_DATA")}
    env["HOME"] = home
    env.update(extra or {})
    return env


class HomeTestCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="agent-stack-test-")
        self.addCleanup(directory.cleanup)
        self.home = directory.name
        env = patch.dict(os.environ, clean_env(self.home), clear=True)
        env.start()
        self.addCleanup(env.stop)
