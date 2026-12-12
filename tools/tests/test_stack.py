import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import runpy
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
STACK_CLI = REPO_ROOT / "tools" / "stack"
STACK_FUNCTIONS = runpy.run_path(str(STACK_CLI))


class TestCodexUserHooks(unittest.TestCase):
    @staticmethod
    def inline_config(home, matcher="*", handler_extra=""):
        entries = STACK_FUNCTIONS["codex_user_hook_entries"](home)
        sections = []
        for event, groups in entries.items():
            command = groups[0]["hooks"][0]["command"]
            sections.append(
                f'[[hooks.{event}]]\nmatcher = {json.dumps(matcher)}\n'
                f'[[hooks.{event}.hooks]]\ntype = "command"\n'
                f'command = {json.dumps(command)}\ntimeout = 30\n{handler_extra}\n'
            )
        return "\n".join(sections)

    def test_inline_config_deduplicates_and_survives_reinstalls(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            config = home / ".codex" / "config.toml"
            config.parent.mkdir()
            original = self.inline_config(home)
            config.write_text(original)
            STACK_FUNCTIONS["install_codex_hooks"](home)
            STACK_FUNCTIONS["install_codex_hooks"](home)
            hooks = home / ".codex" / "hooks.json"
            self.assertFalse(any(json.loads(hooks.read_text())["hooks"].values()))
            self.assertEqual(config.read_text(), original)
            STACK_FUNCTIONS["uninstall_codex_hooks"](home)
            self.assertEqual(config.read_text(), original)

    def test_inline_config_added_after_install_removes_owned_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            STACK_FUNCTIONS["install_codex_hooks"](home)
            hooks = home / ".codex" / "hooks.json"
            config = home / ".codex" / "config.toml"
            original = self.inline_config(home)
            config.write_text(original)
            STACK_FUNCTIONS["install_codex_hooks"](home)
            self.assertFalse(any(json.loads(hooks.read_text())["hooks"].values()))
            self.assertEqual(config.read_text(), original)

    def test_bad_toml_is_preserved_without_installing_hooks(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            config = home / ".codex" / "config.toml"
            config.parent.mkdir()
            config.write_text("[bad")
            with self.assertRaisesRegex(RuntimeError, "config.toml"):
                STACK_FUNCTIONS["install_codex_hooks"](home)
            self.assertEqual(config.read_text(), "[bad")
            self.assertFalse((home / ".codex" / "hooks.json").exists())

    def test_trusted_hash_state_table_does_not_block_inline_hooks(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            config = home / ".codex" / "config.toml"
            config.parent.mkdir()
            original = (self.inline_config(home)
                        + f'\n[hooks.state."{home / ".codex" / "hooks.json"}:session_start:0:0"]\n'
                        + 'trusted_hash = "sha256:0000000000000000"\n')
            config.write_text(original)
            STACK_FUNCTIONS["install_codex_hooks"](home)
            hooks = home / ".codex" / "hooks.json"
            self.assertFalse(any(json.loads(hooks.read_text())["hooks"].values()))
            self.assertEqual(config.read_text(), original)
            STACK_FUNCTIONS["uninstall_codex_hooks"](home)
            self.assertEqual(config.read_text(), original)

    def test_scoped_inline_hook_does_not_suppress_wildcard(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            config = home / ".codex" / "config.toml"
            config.parent.mkdir()
            config.write_text(self.inline_config(home, matcher="^Bash$"))
            STACK_FUNCTIONS["install_codex_hooks"](home)
            hooks = json.loads((home / ".codex" / "hooks.json").read_text())
            self.assertEqual(hooks["hooks"]["PreToolUse"][0]["matcher"], "*")

    def test_async_inline_hook_does_not_suppress_synchronous_hook(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            config = home / ".codex" / "config.toml"
            config.parent.mkdir()
            config.write_text(self.inline_config(home, handler_extra="async = true"))
            STACK_FUNCTIONS["install_codex_hooks"](home)
            hooks = json.loads((home / ".codex" / "hooks.json").read_text())
            self.assertNotIn("async", hooks["hooks"]["PreToolUse"][0]["hooks"][0])

    def test_user_owned_duplicate_is_preserved_when_inline_hook_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            config = home / ".codex" / "config.toml"
            config.parent.mkdir()
            config.write_text(self.inline_config(home))
            hooks = home / ".codex" / "hooks.json"
            original = {"hooks": STACK_FUNCTIONS["codex_user_hook_entries"](home)}
            hooks.write_text(json.dumps(original))
            STACK_FUNCTIONS["install_codex_hooks"](home)
            STACK_FUNCTIONS["uninstall_codex_hooks"](home)
            self.assertEqual(json.loads(hooks.read_text()), original)

    def test_hook_command_quotes_shell_characters_in_home(self):
        home = Path('/tmp/codex "user" $name `literal`')
        entries = STACK_FUNCTIONS["codex_user_hook_entries"](home)
        command = entries["PreToolUse"][0]["hooks"][0]["command"]
        result = subprocess.run(["sh", "-c", 'set -- ' + command + '; printf "%s" "$3"'],
                                capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout, str(home / ".codex" / "agent-stack" / "marketplace" / "plugin" / "hooks" / "adjudicator" / "adjudicator.py"))

    def test_install_is_idempotent_and_preserves_user_hooks_on_uninstall(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            hooks = home / ".codex" / "hooks.json"
            hooks.parent.mkdir()
            original = {"description": "user", "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "user-hook"}]}]}}
            hooks.write_text(json.dumps(original))
            STACK_FUNCTIONS["install_codex_hooks"](home)
            installed = json.loads(hooks.read_text())
            STACK_FUNCTIONS["install_codex_hooks"](home)
            self.assertEqual(json.loads(hooks.read_text()), installed)
            self.assertEqual(len(installed["hooks"]["PreToolUse"]), 2)
            STACK_FUNCTIONS["uninstall_codex_hooks"](home)
            self.assertEqual(json.loads(hooks.read_text()), original)

    def test_existing_identical_user_hooks_are_not_owned(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            hooks = home / ".codex" / "hooks.json"
            hooks.parent.mkdir()
            original = {"hooks": STACK_FUNCTIONS["codex_user_hook_entries"](home)}
            hooks.write_text(json.dumps(original))
            STACK_FUNCTIONS["install_codex_hooks"](home)
            STACK_FUNCTIONS["uninstall_codex_hooks"](home)
            self.assertEqual(json.loads(hooks.read_text()), original)

    def test_invalid_user_hooks_are_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            hooks = home / ".codex" / "hooks.json"
            hooks.parent.mkdir()
            hooks.write_text("not json")
            with self.assertRaises(RuntimeError):
                STACK_FUNCTIONS["install_codex_hooks"](home)
            self.assertEqual(hooks.read_text(), "not json")

    def test_modified_or_grouped_user_hook_is_not_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            hooks = home / ".codex" / "hooks.json"
            hooks.parent.mkdir()
            existing = STACK_FUNCTIONS["codex_user_hook_entries"](home)
            existing["PreToolUse"][0]["hooks"].append({"type": "command", "command": "custom"})
            original = {"hooks": existing}
            hooks.write_text(json.dumps(original))
            STACK_FUNCTIONS["install_codex_hooks"](home)
            self.assertEqual(json.loads(hooks.read_text()), original)
            STACK_FUNCTIONS["uninstall_codex_hooks"](home)
            self.assertEqual(json.loads(hooks.read_text()), original)

    def test_restricted_matcher_does_not_suppress_wildcard_hook(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            hooks = home / ".codex" / "hooks.json"
            hooks.parent.mkdir()
            existing = STACK_FUNCTIONS["codex_user_hook_entries"](home)
            existing["PreToolUse"][0]["matcher"] = "^Bash$"
            original = {"hooks": existing}
            hooks.write_text(json.dumps(original))
            STACK_FUNCTIONS["install_codex_hooks"](home)
            installed = json.loads(hooks.read_text())
            self.assertEqual([group["matcher"] for group in installed["hooks"]["PreToolUse"]], ["^Bash$", "*"])
            STACK_FUNCTIONS["uninstall_codex_hooks"](home)
            self.assertEqual(json.loads(hooks.read_text()), original)

    def test_async_handler_does_not_suppress_synchronous_hook(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            hooks = home / ".codex" / "hooks.json"
            hooks.parent.mkdir()
            existing = STACK_FUNCTIONS["codex_user_hook_entries"](home)
            existing["PreToolUse"][0]["hooks"][0]["async"] = True
            original = {"hooks": existing}
            hooks.write_text(json.dumps(original))
            STACK_FUNCTIONS["install_codex_hooks"](home)
            installed = json.loads(hooks.read_text())
            self.assertEqual(len(installed["hooks"]["PreToolUse"]), 2)
            self.assertTrue(installed["hooks"]["PreToolUse"][0]["hooks"][0]["async"])
            self.assertNotIn("async", installed["hooks"]["PreToolUse"][1]["hooks"][0])
            STACK_FUNCTIONS["uninstall_codex_hooks"](home)
            self.assertEqual(json.loads(hooks.read_text()), original)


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
            self.assertEqual(json.loads((codex / "plugin.json").read_text())["name"], "agent-stack")
            self.assertTrue((codex / "skills" / "atomic-change" / "SKILL.md").is_file())
            self.assertTrue((codex / "agents" / "code-executor.md").is_file())
            self.assertTrue((codex / "AGENTS.md").is_file())
            self.assertFalse((codex / "hooks" / "hooks.json").exists())
            hook = json.loads((REPO_ROOT / "harnesses" / "codex" / "hooks.json").read_text())
            command = hook["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
            self.assertIn("--codex", command)
            self.assertIn("PLUGIN_ROOT", command)
            self.assertTrue((codex / "hooks" / "adjudicator" / "adjudicator.py").is_file())
            permission_command = hook["hooks"]["PermissionRequest"][0]["hooks"][0]["command"]
            self.assertIn("--codex-permission", permission_command)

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


class TestCodexPlugin(unittest.TestCase):
    @unittest.skipUnless(shutil.which("codex"), "Codex CLI not installed")
    def test_native_plugin_lifecycle_and_legacy_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home, dist = root / "home", root / "dist"
            home.mkdir()
            build = run_stack("build", "--harness", "codex", "--out", str(dist))
            self.assertEqual(build.returncode, 0, build.stderr)
            skills = home / ".codex" / "skills"
            skills.mkdir(parents=True)
            shutil.copytree(dist / "codex" / "skills" / "atomic-change", skills / "atomic-change")
            shutil.copytree(dist / "codex" / "skills" / "codework", skills / "codework")
            (skills / "codework" / "SKILL.md").write_text("user modified")
            (skills / ".agent-stack-manifest.json").write_text(json.dumps({"skills": ["atomic-change", "codework"]}))
            unrelated = skills / "my-skill" / "SKILL.md"
            unrelated.parent.mkdir()
            unrelated.write_text("user data")
            args = ("--harness", "codex", "--home", str(home))
            for _ in range(2):
                result = run_stack("install", *args, "--out", str(dist))
                self.assertEqual(result.returncode, 0, result.stderr)
            source = dist / "codex" / "skills" / "atomic-change" / "SKILL.md"
            source.write_text("stale bundle must be rebuilt")
            result = run_stack("install", *args, "--out", str(dist))
            self.assertEqual(result.returncode, 0, result.stderr)
            cached = home / ".codex" / "plugins" / "cache" / "agent-stack-local" / "agent-stack" / "1.0.0" / "skills" / "atomic-change" / "SKILL.md"
            self.assertEqual(cached.read_text(), (REPO_ROOT / "skills" / "atomic-change" / "SKILL.md").read_text())
            self.assertFalse((skills / "atomic-change").exists())
            self.assertEqual((skills / "codework" / "SKILL.md").read_text(), "user modified")
            self.assertEqual(unrelated.read_text(), "user data")
            env = dict(os.environ, CODEX_HOME=str(home / ".codex"))
            result = subprocess.run(["codex", "plugin", "list", "--json"], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("agent-stack@agent-stack-local", [p["pluginId"] for p in json.loads(result.stdout)["installed"]])
            # Exercise Codex's real same-version cache refresh independently of the
            # installer, which intentionally rebuilds the bundle from repo sources.
            staged = home / ".codex" / "agent-stack" / "marketplace" / "plugin" / "skills" / "atomic-change" / "SKILL.md"
            staged.write_text(staged.read_text() + "\ncache refresh evidence\n")
            refresh = subprocess.run(["codex", "plugin", "add", "agent-stack@agent-stack-local", "--json"], env=env, capture_output=True, text=True)
            self.assertEqual(refresh.returncode, 0, refresh.stderr)
            self.assertIn("cache refresh evidence", cached.read_text())
            self.assertEqual(run_stack("status", *args).returncode, 0)
            agent = home / ".codex" / "agents" / "code-executor.md"
            agent.write_text("user modified agent")
            binary = home / ".codex" / "agent-stack" / "bin" / "agent-stack-delegate"
            binary.write_text("user modified binary")
            result = run_stack("uninstall", *args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(agent.read_text(), "user modified agent")
            self.assertEqual(binary.read_text(), "user modified binary")
            self.assertEqual(unrelated.read_text(), "user data")
            self.assertEqual((skills / "codework" / "SKILL.md").read_text(), "user modified")
            result = subprocess.run(["codex", "plugin", "list", "--json"], env=env, capture_output=True, text=True)
            self.assertNotIn("agent-stack@agent-stack-local", [p["pluginId"] for p in json.loads(result.stdout)["installed"]])

    @unittest.skipUnless(shutil.which("codex"), "Codex CLI not installed")
    def test_modified_marketplace_bundle_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home, dist = root / "home", root / "dist"
            home.mkdir()
            args = ("--harness", "codex", "--home", str(home), "--out", str(dist))
            first = run_stack("install", *args)
            self.assertEqual(first.returncode, 0, first.stderr)
            skill = home / ".codex" / "agent-stack" / "marketplace" / "plugin" / "skills" / "codework" / "SKILL.md"
            skill.write_text("local edits")
            second = run_stack("install", *args)
            self.assertNotEqual(second.returncode, 0)
            self.assertIn("untracked or modified", second.stderr)
            self.assertEqual(skill.read_text(), "local edits")

    @unittest.skipUnless(shutil.which("codex"), "Codex CLI not installed")
    def test_legacy_agent_adopted_but_unowned_binary_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home, dist = root / "home", root / "dist"
            home.mkdir()
            build = run_stack("build", "--harness", "codex", "--out", str(dist))
            self.assertEqual(build.returncode, 0, build.stderr)
            agents = home / ".codex" / "agents"
            agents.mkdir(parents=True)
            shutil.copy2(dist / "codex" / "agents" / "code-executor.md", agents / "code-executor.md")
            (agents / ".agent-stack-manifest.json").write_text(json.dumps({"name": "agent-stack", "files": ["code-executor.md"]}))
            binary = home / ".codex" / "agent-stack" / "bin" / "agent-stack-delegate"
            binary.parent.mkdir(parents=True)
            shutil.copy2(dist / "codex" / "bin" / "agent-stack-delegate", binary)
            result = run_stack("install", "--harness", "codex", "--home", str(home), "--out", str(dist))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("code-executor.md", json.loads((agents / ".agent-stack-manifest.json").read_text())["hashes"])
            self.assertFalse(binary.with_name(binary.name + ".sha256").exists())
            self.assertEqual(run_stack("uninstall", "--harness", "codex", "--home", str(home)).returncode, 0)
            self.assertTrue(binary.exists())

    @unittest.skipUnless(shutil.which("codex"), "Codex CLI not installed")
    def test_identical_unowned_agent_and_binary_survive_uninstall(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home, dist = root / "home", root / "dist"
            home.mkdir()
            build = run_stack("build", "--harness", "codex", "--out", str(dist))
            self.assertEqual(build.returncode, 0, build.stderr)
            agent = home / ".codex" / "agents" / "code-executor.md"
            agent.parent.mkdir(parents=True)
            shutil.copy2(dist / "codex" / "agents" / "code-executor.md", agent)
            binary = home / ".codex" / "agent-stack" / "bin" / "agent-stack-delegate"
            binary.parent.mkdir(parents=True)
            shutil.copy2(dist / "codex" / "bin" / "agent-stack-delegate", binary)
            result = run_stack("install", "--harness", "codex", "--home", str(home), "--out", str(dist))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("code-executor.md", json.loads((agent.parent / ".agent-stack-manifest.json").read_text())["hashes"])
            result = run_stack("uninstall", "--harness", "codex", "--home", str(home))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(agent.exists())
            self.assertTrue(binary.exists())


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

            # Skipping plugin registration leaves the native Codex plugin missing.
            st_after = run_stack("status", "--home", str(home))
            self.assertNotEqual(st_after.returncode, 0)
            self.assertIn("codex: missing", st_after.stdout)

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


class TestTreeDigest(unittest.TestCase):
    def test_ignores_runtime_junk_but_tracks_file_content(self):
        tree_digest = STACK_FUNCTIONS["tree_digest"]
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "plugin"
            hook_dir = bundle / "hooks" / "adjudicator"
            hook_dir.mkdir(parents=True)
            (hook_dir / "adjudicate.py").write_text("print('ok')\n", encoding="utf-8")
            baseline = tree_digest(bundle)

            cache_dir = hook_dir / "__pycache__"
            cache_dir.mkdir()
            (cache_dir / "x.cpython-313.pyc").write_bytes(b"\x00compiled\x00")
            (bundle / ".DS_Store").write_bytes(b"\x00\x00\x00\x01junk")
            self.assertEqual(tree_digest(bundle), baseline)

            (hook_dir / "adjudicate.py").write_text("print('changed')\n", encoding="utf-8")
            self.assertNotEqual(tree_digest(bundle), baseline)


if __name__ == "__main__":
    unittest.main()
