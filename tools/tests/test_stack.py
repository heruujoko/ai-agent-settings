import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
STACK_CLI = REPO_ROOT / "tools" / "stack"


def find_symlinks(root: Path) -> list[Path]:
    """Return every symlink found anywhere under root (including root itself)."""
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


def run_stack(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    if env is not None:
        clean = {k: v for k, v in os.environ.items()
                 if not k.startswith(("AGENT_STACK_", "CLOUDFLARE_")) and k != "JEV_API_KEY"}
        clean.update(env)
        env = clean
    return subprocess.run(
        [sys.executable, str(STACK_CLI), *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


class TestStackDoctor(unittest.TestCase):
    def prepare_home(self, home: Path, harnesses=("agy", "claude", "codex", "omp")) -> None:
        for harness, config_dir in (("agy", ".gemini"), ("claude", ".claude"),
                                    ("codex", ".codex"), ("omp", ".omp")):
            if harness not in harnesses:
                continue
            binary = home / config_dir / "agent-stack" / "bin" / "agent-stack-delegate"
            binary.parent.mkdir(parents=True, exist_ok=True)
            binary.write_text("stub", encoding="utf-8")
            binary.chmod(0o755)

    def test_healthy_cloudflare(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.prepare_home(home)
            res = run_stack("doctor", "--home", str(home), env={
                "AGENT_STACK_PROVIDER": "cloudflare", "CLOUDFLARE_ACCOUNT_ID": "abc123def456",
                "CLOUDFLARE_API_TOKEN": "test-token"})
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertNotIn("[fail]", res.stdout)
            self.assertNotIn("test-token", res.stdout + res.stderr)

    def test_drift_and_no_secret_leak(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.prepare_home(home)
            res = run_stack("doctor", "--home", str(home), "--harness", "claude", env={
                "CLOUDFLARE_ACCOUNT_ID": "abc123def456", "CLOUDFLARE_API_TOKEN": "test-token"})
            self.assertEqual(res.returncode, 1)
            self.assertIn("AGENT_STACK_PROVIDER=cloudflare", res.stdout)
            self.assertNotIn("test-token", res.stdout + res.stderr)

    def test_cloudflare_missing_token_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.prepare_home(home)
            res = run_stack("doctor", "--home", str(home), "--harness", "claude", env={
                "AGENT_STACK_PROVIDER": "cloudflare", "CLOUDFLARE_ACCOUNT_ID": "abc123def456"})
            self.assertEqual(res.returncode, 1)
            self.assertIn("[fail] credentials", res.stdout)

    def test_invalid_provider_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.prepare_home(home)
            res = run_stack("doctor", "--home", str(home), "--harness", "claude", env={
                "AGENT_STACK_PROVIDER": "typo", "AGENT_STACK_API_KEY": "test-token"})
            self.assertEqual(res.returncode, 1)
            self.assertIn("[fail] provider", res.stdout)
            self.assertNotIn("test-token", res.stdout + res.stderr)

    def test_json_shape_and_secret_redaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.prepare_home(home, ("claude",))
            res = run_stack("doctor", "--home", str(home), "--harness", "claude", "--json", env={
                "AGENT_STACK_PROVIDER": "cloudflare", "CLOUDFLARE_ACCOUNT_ID": "abc123def456",
                "CLOUDFLARE_API_TOKEN": "test-token"})
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
            data = json.loads(res.stdout)
            self.assertEqual(set(data), {"provider_checks", "harnesses"})
            self.assertIn("claude", data["harnesses"])
            self.assertNotIn("test-token", res.stdout + res.stderr)


class TestStackBuild(unittest.TestCase):
    def test_build_creates_all_bundles_with_zero_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp) / "dist"
            res = run_stack("build", "--out", str(dist))
            self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)

            # Zero symlinks anywhere in dist
            self.assertEqual(find_symlinks(dist), [])

            # agy bundle
            agy = dist / "agy"
            self.assertTrue((agy / "plugin.json").is_file())
            self.assertTrue((agy / "hooks.json").is_file())
            self.assertTrue((agy / "hooks" / "adjudicator" / "adjudicator.py").is_file())
            for skill in ("atomic-change", "create-profile", "pr-description"):
                self.assertTrue((agy / "skills" / skill / "SKILL.md").is_file(), f"missing agy skill {skill}")
            self.assertFalse((agy / ".claude-plugin").exists())
            self.assertFalse((agy / "hooks" / "hooks.json").exists())

            # claude bundle
            claude = dist / "claude"
            self.assertTrue((claude / ".claude-plugin" / "plugin.json").is_file())
            self.assertTrue((claude / ".claude-plugin" / "marketplace.json").is_file())
            self.assertTrue((claude / "hooks" / "hooks.json").is_file())
            self.assertTrue((claude / "hooks" / "register.ts").is_file())
            self.assertTrue((claude / "hooks" / "agent-launch-guard.py").is_file())
            self.assertTrue((claude / "hooks" / "agent-stack-wiring-hook.py").is_file())
            self.assertTrue((claude / "hooks" / "adjudicator" / "adjudicator.py").is_file())
            self.assertTrue((claude / "skills" / "atomic-change" / "SKILL.md").is_file())
            self.assertFalse((claude / "plugin.json").exists())

            # codex bundle
            codex = dist / "codex"
            self.assertTrue((codex / "manifest.json").is_file())
            self.assertTrue((codex / "skills" / "atomic-change" / "SKILL.md").is_file())
            self.assertTrue((codex / "agents" / "code-executor.md").is_file())
            self.assertTrue((codex / "AGENTS.md").is_file())

            # omp bundle
            omp = dist / "omp"
            self.assertTrue((omp / "manifest.json").is_file())
            self.assertTrue((omp / "skills" / "atomic-change" / "SKILL.md").is_file())
            self.assertTrue((omp / "agents" / "code-executor.md").is_file())
            self.assertTrue((omp / "AGENTS.md").is_file())

            # Executable compiled agent-stack-delegate binary in all 4 bundles
            for bundle_name in ("agy", "claude", "codex", "omp"):
                bin_path = dist / bundle_name / "bin" / "agent-stack-delegate"
                self.assertTrue(bin_path.is_file(), f"missing binary in {bundle_name}")
                self.assertFalse(bin_path.is_symlink(), f"binary must not be symlink in {bundle_name}")
                self.assertTrue(os.access(bin_path, os.X_OK), f"binary not executable in {bundle_name}")


class TestStackInstallStatusUninstall(unittest.TestCase):
    def test_install_status_idempotency_and_uninstall(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            dist = tmp_path / "dist"
            home = tmp_path / "home"
            home.mkdir()

            # Status before install should be non-zero
            st_before = run_stack("status", "--home", str(home))
            self.assertNotEqual(st_before.returncode, 0)

            # Pre-seed .codex/skills/.system/marker
            system_marker = home / ".codex" / "skills" / ".system" / "marker"
            system_marker.parent.mkdir(parents=True)
            system_marker.write_text("do-not-touch\n", encoding="utf-8")

            # Pre-seed user config.json and delegation.json in all 4 harness config dirs
            harness_cfg_dirs = (".gemini", ".claude", ".codex", ".omp")
            for hdir in harness_cfg_dirs:
                cfg_dir = home / hdir / "agent-stack"
                cfg_dir.mkdir(parents=True, exist_ok=True)
                (cfg_dir / "config.json").write_text('{"safe_tools":[]}\n', encoding="utf-8")
                (cfg_dir / "delegation.json").write_text('{"roles":{}}\n', encoding="utf-8")

            # Build and install
            res_build = run_stack("build", "--out", str(dist))
            self.assertEqual(res_build.returncode, 0, msg=res_build.stderr)

            res_inst = run_stack(
                "install", "--home", str(home), "--out", str(dist), "--skip-plugin-cli"
            )
            self.assertEqual(res_inst.returncode, 0, msg=res_inst.stderr + res_inst.stdout)
            combined_out = res_inst.stdout + res_inst.stderr
            self.assertIn("claude plugin", combined_out.lower())

            # Zero symlinks anywhere under home
            self.assertEqual(find_symlinks(home), [])

            # agy installed
            self.assertTrue((home / ".gemini" / "config" / "plugins" / "agent-stack" / "plugin.json").is_file())
            self.assertTrue((home / ".gemini" / "config" / "plugins" / "agent-stack" / "hooks.json").is_file())
            self.assertTrue(
                (home / ".gemini" / "config" / "plugins" / "agent-stack" / "bin" / "agent-stack-delegate").is_file()
            )
            self.assertTrue((home / ".gemini" / "config" / "agents" / "code-executor.md").is_file())
            self.assertTrue((home / ".gemini" / "GEMINI.md").is_file())

            # claude installed without creating ~/.claude/skills or ~/.claude/settings.json
            self.assertTrue((home / ".claude" / "agents" / "code-executor.md").is_file())
            self.assertTrue((home / ".claude" / "CLAUDE.md").is_file())
            self.assertFalse((home / ".claude" / "skills").exists())
            self.assertFalse((home / ".claude" / "settings.json").exists())

            # codex installed with manifest and .system/marker untouched
            self.assertTrue((home / ".codex" / "skills" / "atomic-change" / "SKILL.md").is_file())
            manifest_path = home / ".codex" / "skills" / ".agent-stack-manifest.json"
            self.assertTrue(manifest_path.is_file())
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertIn("atomic-change", manifest.get("skills", []))
            self.assertEqual(system_marker.read_text(encoding="utf-8"), "do-not-touch\n")
            self.assertTrue((home / ".codex" / "agents" / "code-executor.md").is_file())
            self.assertTrue((home / ".codex" / "AGENTS.md").is_file())

            # omp installed with manifest, agents, and AGENTS.md
            self.assertTrue((home / ".omp" / "agent" / "skills" / "atomic-change" / "SKILL.md").is_file())
            omp_manifest_path = home / ".omp" / "agent" / "skills" / ".agent-stack-manifest.json"
            self.assertTrue(omp_manifest_path.is_file())
            omp_manifest = json.loads(omp_manifest_path.read_text(encoding="utf-8"))
            self.assertIn("atomic-change", omp_manifest.get("skills", []))
            self.assertTrue((home / ".omp" / "agent" / "agents" / "code-executor.md").is_file())
            self.assertTrue((home / ".omp" / "agent" / "AGENTS.md").is_file())

            # Executable agent-stack-delegate binary installed uniformly for all 4 harnesses
            for hdir in harness_cfg_dirs:
                bin_path = home / hdir / "agent-stack" / "bin" / "agent-stack-delegate"
                self.assertTrue(bin_path.is_file(), f"missing installed binary in {hdir}")
                self.assertFalse(bin_path.is_symlink(), f"installed binary must not be symlink in {hdir}")
                self.assertTrue(os.access(bin_path, os.X_OK), f"installed binary not executable in {hdir}")

            # Idempotent second install
            res_inst2 = run_stack(
                "install", "--home", str(home), "--out", str(dist), "--skip-plugin-cli"
            )
            self.assertEqual(res_inst2.returncode, 0, msg=res_inst2.stderr + res_inst2.stdout)
            self.assertEqual(find_symlinks(home), [])
            self.assertEqual(system_marker.read_text(encoding="utf-8"), "do-not-touch\n")

            # Status after install should be 0
            st_after = run_stack("status", "--home", str(home))
            self.assertEqual(st_after.returncode, 0, msg=st_after.stderr + st_after.stdout)

            # Uninstall removes managed artifacts while preserving master files and .system/marker
            res_uninst = run_stack("uninstall", "--home", str(home), "--skip-plugin-cli")
            self.assertEqual(res_uninst.returncode, 0, msg=res_uninst.stderr + res_uninst.stdout)

            self.assertFalse((home / ".gemini" / "config" / "plugins" / "agent-stack").exists())
            self.assertFalse((home / ".gemini" / "config" / "agents" / "code-executor.md").exists())
            self.assertFalse((home / ".claude" / "agents" / "code-executor.md").exists())
            self.assertFalse((home / ".codex" / "skills" / "atomic-change").exists())
            self.assertFalse((home / ".codex" / "skills" / ".agent-stack-manifest.json").exists())
            self.assertFalse((home / ".codex" / "agents" / "code-executor.md").exists())
            self.assertFalse((home / ".omp" / "agent" / "skills" / "atomic-change").exists())
            self.assertFalse((home / ".omp" / "agent" / "skills" / ".agent-stack-manifest.json").exists())
            self.assertFalse((home / ".omp" / "agent" / "agents" / "code-executor.md").exists())

            # Installed delegate binaries removed while user config.json and delegation.json preserved
            for hdir in harness_cfg_dirs:
                self.assertFalse((home / hdir / "agent-stack" / "bin" / "agent-stack-delegate").exists())
                self.assertEqual(
                    (home / hdir / "agent-stack" / "config.json").read_text(encoding="utf-8"),
                    '{"safe_tools":[]}\n',
                )
                self.assertEqual(
                    (home / hdir / "agent-stack" / "delegation.json").read_text(encoding="utf-8"),
                    '{"roles":{}}\n',
                )

            # Preserved user master files & .system/marker
            self.assertTrue((home / ".gemini" / "GEMINI.md").is_file())
            self.assertTrue((home / ".claude" / "CLAUDE.md").is_file())
            self.assertTrue((home / ".codex" / "AGENTS.md").is_file())
            self.assertTrue((home / ".omp" / "agent" / "AGENTS.md").is_file())
            self.assertEqual(system_marker.read_text(encoding="utf-8"), "do-not-touch\n")

            # Status after uninstall should be non-zero
            st_final = run_stack("status", "--home", str(home))
            self.assertNotEqual(st_final.returncode, 0)

    def test_preserves_preexisting_user_master_files_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            dist = tmp_path / "dist"
            home = tmp_path / "home"
            (home / ".gemini").mkdir(parents=True)
            (home / ".claude").mkdir(parents=True)
            (home / ".codex").mkdir(parents=True)
            (home / ".omp" / "agent").mkdir(parents=True)

            gemini_bytes = b"# Custom GEMINI.md\n\x00custom-bytes\n"
            claude_bytes = b"# Custom CLAUDE.md\nkeep me exact\n"
            agents_bytes = b"# Custom AGENTS.md\nuser owned\n"
            omp_agents_bytes = b"# Custom OMP AGENTS.md\nuser owned omp\n"
            (home / ".gemini" / "GEMINI.md").write_bytes(gemini_bytes)
            (home / ".claude" / "CLAUDE.md").write_bytes(claude_bytes)
            (home / ".codex" / "AGENTS.md").write_bytes(agents_bytes)
            (home / ".omp" / "agent" / "AGENTS.md").write_bytes(omp_agents_bytes)

            res = run_stack(
                "install", "--home", str(home), "--out", str(dist), "--skip-plugin-cli"
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)

            self.assertEqual((home / ".gemini" / "GEMINI.md").read_bytes(), gemini_bytes)
            self.assertEqual((home / ".claude" / "CLAUDE.md").read_bytes(), claude_bytes)
            self.assertEqual((home / ".codex" / "AGENTS.md").read_bytes(), agents_bytes)
            self.assertEqual((home / ".omp" / "agent" / "AGENTS.md").read_bytes(), omp_agents_bytes)

    def test_warns_without_deleting_legacy_tribunal_and_codex_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            dist = tmp_path / "dist"
            home = tmp_path / "home"

            # Legacy tribunal plugin dir
            tribunal_dir = home / ".gemini" / "config" / "plugins" / "tribunal"
            tribunal_dir.mkdir(parents=True)
            (tribunal_dir / "plugin.json").write_text('{"name":"tribunal"}\n', encoding="utf-8")

            # Legacy codex skills symlink
            legacy_target = tmp_path / "legacy-skills-target"
            legacy_target.mkdir()
            (home / ".codex").mkdir(parents=True)
            codex_skills = home / ".codex" / "skills"
            os.symlink(legacy_target, codex_skills)

            res = run_stack(
                "install", "--home", str(home), "--out", str(dist), "--skip-plugin-cli"
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
            combined = (res.stdout + res.stderr).lower()

            self.assertIn("warning", combined)
            self.assertIn("tribunal", combined)
            self.assertIn("symlink", combined)

            # Neither legacy artifact was deleted
            self.assertTrue((tribunal_dir / "plugin.json").is_file())
            self.assertTrue(codex_skills.is_symlink())


if __name__ == "__main__":
    unittest.main()
