import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
INSTALL_SH = REPO_ROOT / "install.sh"


def current_branch() -> str:
    res = subprocess.run(
        ["git", "branch", "--show-current"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    branch = res.stdout.strip()
    if not branch:
        raise RuntimeError("cannot determine current git branch")
    return branch


def find_symlinks(root: Path) -> list[Path]:
    found: list[Path] = []
    if root.is_symlink():
        found.append(root)
    if not root.exists():
        return found
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        for name in dirnames + filenames:
            p = base / name
            if p.is_symlink():
                found.append(p)
    return found


def run_install(
    *args: str,
    stdin_text: str | None = None,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["bash", str(INSTALL_SH), *args],
        cwd=str(REPO_ROOT),
        input=stdin_text,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


class TestInstallSh(unittest.TestCase):
    def test_help_flag(self):
        res = run_install("--help")
        self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
        self.assertIn("Usage: install.sh", res.stdout)
        self.assertIn("--harness", res.stdout)
        self.assertIn("--with-config", res.stdout)

    def test_invalid_harness_rejected(self):
        res = run_install("--harness", "bogus", "--yes")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("invalid harness", res.stderr.lower())

    def test_noninteractive_single_harness_with_config_and_no_overwrite(self):
        branch = current_branch()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_home = Path(tmp) / "home"
            cfg_dir = tmp_home / ".omp" / "agent-stack"
            cfg_dir.mkdir(parents=True)

            sentinel = '{"custom": true}'
            delegation_path = cfg_dir / "delegation.json"
            delegation_path.write_text(sentinel, encoding="utf-8")

            res = run_install(
                "--repo",
                str(REPO_ROOT),
                "--ref",
                branch,
                "--home",
                str(tmp_home),
                "--harness",
                "omp",
                "--yes",
                "--with-config",
                "--skip-plugin-cli",
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)

            # omp skills and delegate binary installed
            skills_dir = tmp_home / ".omp" / "agent" / "skills"
            self.assertTrue(skills_dir.is_dir(), f"missing {skills_dir}")
            self.assertTrue((skills_dir / ".agent-stack-manifest.json").is_file())

            bin_path = cfg_dir / "bin" / "agent-stack-delegate"
            self.assertTrue(bin_path.is_file(), f"missing {bin_path}")
            self.assertTrue(os.access(bin_path, os.X_OK), f"not executable: {bin_path}")

            # config.json copied from example
            config_path = cfg_dir / "config.json"
            self.assertTrue(config_path.is_file(), f"missing {config_path}")
            self.assertIsInstance(json.loads(config_path.read_text(encoding="utf-8")), dict)

            # pre-existing delegation.json NOT overwritten
            self.assertEqual(delegation_path.read_text(encoding="utf-8"), sentinel)

            # Zero symlinks in tmp_home
            self.assertEqual(find_symlinks(tmp_home), [])

    def test_interactive_prompt_selection(self):
        branch = current_branch()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_home = Path(tmp) / "home"
            tmp_home.mkdir(parents=True)

            res = run_install(
                "--repo",
                str(REPO_ROOT),
                "--ref",
                branch,
                "--home",
                str(tmp_home),
                "--skip-plugin-cli",
                stdin_text="4\ny\n",
                extra_env={"INSTALL_SH_USE_STDIN": "1"},
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)

            # omp installed with both starter configs
            self.assertTrue((tmp_home / ".omp" / "agent" / "skills" / ".agent-stack-manifest.json").is_file())
            self.assertTrue((tmp_home / ".omp" / "agent-stack" / "bin" / "agent-stack-delegate").is_file())
            self.assertTrue((tmp_home / ".omp" / "agent-stack" / "delegation.json").is_file())
            self.assertTrue((tmp_home / ".omp" / "agent-stack" / "config.json").is_file())

            # agy, claude, codex NOT installed
            self.assertFalse((tmp_home / ".gemini").exists())
            self.assertFalse((tmp_home / ".claude").exists())
            self.assertFalse((tmp_home / ".codex").exists())

            # Zero symlinks in tmp_home
            self.assertEqual(find_symlinks(tmp_home), [])


if __name__ == "__main__":
    unittest.main()
