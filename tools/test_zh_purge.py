"""Coverage for zh purge: plan, local machinery removal, tracked
staging, block surgery, dirty refusal and explicit --commit.
Unittest style (CI runs unittest)."""

import contextlib
import importlib.util
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


zh = _load("zh")


def _git(root, *args):
    subprocess.run([shutil.which("git"), *args], cwd=root, check=True,
                   capture_output=True, text=True)


def _args(**overrides):
    base = {"plan": False, "yes": False, "tracked": False,
            "commit": None}
    base.update(overrides)
    return types.SimpleNamespace(**base)


class PurgeRepoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = pathlib.Path(self.tmp)
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "t@example.com")
        _git(self.root, "config", "user.name", "Test")
        (self.root / "app.txt").write_text("mine\n", encoding="utf-8")
        _git(self.root, "add", "app.txt")
        _git(self.root, "commit", "-qm", "init")
        self._cwd = os.getcwd()
        os.chdir(self.root)

    def tearDown(self):
        os.chdir(self._cwd)

    def _write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def _prefs(self, template, smell):
        zh._record_adopt_prefs(self.root, zh._selection(
            template, smell, zh._template_decisions(template), "flags",
            decided_in="2.4.0"))

    def _purge(self, **overrides):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            code = zh.cmd_purge(_args(**overrides))
        return code, out.getvalue()

    def _status(self):
        proc = subprocess.run([shutil.which("git"), "status", "--porcelain"],
                              cwd=self.root, capture_output=True,
                              text=True)
        return proc.stdout.strip()

    def test_plan_prints_grouped_items_and_removes_nothing(self):
        self._prefs("stealth", "non-smelly")
        self._write(".venv-tools/pyvenv.cfg", "home = x\n")
        self._write("docs/STYLE_GUIDE.md", "# Guide\n")
        code, out = self._purge()
        self.assertEqual(code, 0)
        self.assertIn("zh purge plan (smell non-smelly)", out)
        self.assertIn("hooks-wiring:", out)
        self.assertIn("delete .venv-tools", out)
        self.assertIn("Plan only: nothing removed", out)
        self.assertTrue((self.root / ".venv-tools").is_dir())
        self.assertTrue((self.root / "zh.json").is_file())

    def test_non_smelly_purge_returns_repo_to_clean(self):
        self._prefs("stealth", "non-smelly")
        self._write(".venv-tools/pyvenv.cfg", "home = x\n")
        self._write(".slopthreshold/baseline.json", "{}\n")
        self._write("docs/STYLE_GUIDE.md", "# Guide\n")
        self._write(".editorconfig", "root = true\n")
        self._write("scripts/zh.sh", "#!/usr/bin/env bash\n")
        self._write(".claude/settings.json", json.dumps({"hooks": {
            "PostToolUse": [{"matcher": "Edit", "hooks": [
                {"type": "command",
                 "command": "bash scripts/zh.sh hook"}]}]}}))
        self._write(".git/info/exclude",
                    "# mine\n# zh adopt: local-only adoption state\n"
                    ".venv-tools/\nzh.json\n")
        code, out = self._purge(yes=True)
        self.assertEqual(code, 0)
        self.assertIn("verify: repo clean", out)
        self.assertEqual(self._status(), "")
        self.assertFalse((self.root / "zh.json").exists())
        self.assertFalse((self.root / ".venv-tools").exists())
        exclude = (self.root / ".git/info/exclude").read_text(
            encoding="utf-8")
        self.assertIn("# mine", exclude)
        self.assertNotIn("zh.json", exclude)
        self.assertEqual(
            (self.root / "app.txt").read_text(encoding="utf-8"),
            "mine\n")

    def test_purge_never_targets_preexisting_repo_files(self):
        # Adoption evidence: purge --tracked targeted the repo's own
        # tools/make_bridge_config.py via the tools/*.py glob.
        self._prefs("full", "smelly")
        self._write("tools/make_bridge_config.py", "mine = 1\n")
        self._write("tools/zh.py", "# vendored\n")
        self._write(".githooks/my-own-hook", "#!/bin/sh\n")
        self._write(".githooks/pre-commit", "#!/bin/sh\n")
        self._write(".agents/skills/my-skill/SKILL.md", "# mine\n")
        self._write(".slopthreshold/baseline.json", "{}\n")
        self._write(".slopthreshold/profiles/work/profile.json", "{}\n")
        self._write(".slopthreshold/type-exemptions.txt", "# none\n")
        self._write(".slopthreshold/my-notes.txt", "mine\n")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "adopted plus mine")
        code, out = self._purge(yes=True, tracked=True)
        self.assertEqual(code, 0)
        self.assertTrue(
            (self.root / "tools/make_bridge_config.py").is_file())
        self.assertTrue((self.root / ".githooks/my-own-hook").is_file())
        self.assertTrue(
            (self.root / ".agents/skills/my-skill/SKILL.md").is_file())
        self.assertFalse((self.root / "tools/zh.py").exists())
        self.assertFalse(
            (self.root / ".slopthreshold/baseline.json").exists())
        # No whole-directory delete: unrelated state beside the
        # baseline survives purge.
        self.assertTrue(
            (self.root / ".slopthreshold/my-notes.txt").is_file())
        self.assertNotIn("make_bridge_config", out)

    def test_semi_tracked_artifacts_held_then_staged(self):
        self._prefs("minimal", "semi-smelly")
        self._write(".editorconfig", "root = true\n")
        self._write("docs/STYLE_GUIDE.md", "# Guide\n")
        self._write("Directory.Build.props", "<Project />\n")
        _git(self.root, "add", "zh.json", ".editorconfig",
             "docs/STYLE_GUIDE.md")
        _git(self.root, "commit", "-qm", "adopt contract")
        code, out = self._purge(yes=True)
        self.assertEqual(code, 0)
        self.assertIn("tracked artifact(s) remain", out)
        self.assertFalse((self.root / "Directory.Build.props").exists())
        self.assertTrue((self.root / ".editorconfig").is_file())
        code, out = self._purge(yes=True, tracked=True)
        self.assertEqual(code, 0)
        self.assertIn("staged for your commit", out)
        self.assertFalse((self.root / ".editorconfig").exists())
        status = self._status()
        self.assertIn("D  .editorconfig", status)
        self.assertIn("D  docs/STYLE_GUIDE.md", status)
        # zh.json keeps non-adopt keys; here only adopt existed.
        self.assertIn("D  zh.json", status)

    def test_block_surgery_preserves_adopter_text(self):
        self._prefs("full", "smelly")
        self._write(".gitignore",
                    "my-own/\n# >>> zh adopt gitignore: dotnet "
                    "(SlopThreshold) >>>\nbin/\n"
                    "# <<< zh adopt gitignore: dotnet <<<\nkeep-me/\n")
        self._write("AGENTS.md",
                    "# Team rules\n\n<!-- zh-hooks:start -->\n"
                    "managed\n<!-- zh-hooks:end -->\n\nMore rules.\n")
        self._write("CLAUDE.md", "Notes.\n@AGENTS.md\n")
        _git(self.root, "add", ".gitignore", "AGENTS.md", "CLAUDE.md",
             "zh.json")
        _git(self.root, "commit", "-qm", "adopt")
        code, _out = self._purge(yes=True, tracked=True)
        self.assertEqual(code, 0)
        gitignore = (self.root / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("my-own/", gitignore)
        self.assertIn("keep-me/", gitignore)
        self.assertNotIn("bin/", gitignore)
        agents = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("# Team rules", agents)
        self.assertIn("More rules.", agents)
        self.assertNotIn("zh-hooks", agents)
        claude = (self.root / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("Notes.", claude)
        self.assertNotIn("@AGENTS.md", claude)

    def test_dirty_tracked_path_refuses(self):
        self._prefs("minimal", "semi-smelly")
        self._write(".editorconfig", "root = true\n")
        _git(self.root, "add", "zh.json", ".editorconfig")
        _git(self.root, "commit", "-qm", "adopt contract")
        self._write(".editorconfig", "root = true\n# my edit\n")
        code, out = self._purge(yes=True, tracked=True)
        self.assertEqual(code, 2)
        self.assertIn("refusing", out)
        self.assertIn(".editorconfig", out)
        self.assertTrue((self.root / ".editorconfig").is_file())

    def test_commit_flag_commits_staged_deletions_only(self):
        self._prefs("minimal", "semi-smelly")
        self._write(".editorconfig", "root = true\n")
        _git(self.root, "add", "zh.json", ".editorconfig")
        _git(self.root, "commit", "-qm", "adopt contract")
        self._write("other.txt", "unrelated staged\n")
        _git(self.root, "add", "other.txt")
        code, out = self._purge(commit="remove slopthreshold")
        self.assertEqual(code, 0)
        self.assertIn("committed purge deletions", out)
        log = subprocess.run([shutil.which("git"), "log", "-1", "--format=%s"],
                             cwd=self.root, capture_output=True,
                             text=True).stdout.strip()
        self.assertEqual(log, "remove slopthreshold")
        # Unrelated staged file was not swept into the purge commit.
        self.assertIn("A  other.txt", self._status())

    def test_outside_root_path_is_refused(self):
        outside = pathlib.Path(self.tmp).parent / "zh-purge-outside.txt"
        outside.write_text("not yours\n", encoding="utf-8")
        self.addCleanup(lambda: outside.unlink(missing_ok=True))
        item = {"path": "../zh-purge-outside.txt", "action": "delete",
                "tracked": False}
        with self.assertRaises(ValueError):
            zh._purge_apply_item(self.root, item)
        self.assertTrue(outside.is_file())
        self.assertEqual(outside.read_text(encoding="utf-8"),
                         "not yours\n")

    def test_json_wiring_keeps_adopter_hooks(self):
        self._prefs("stealth", "non-smelly")
        self._write(".claude/settings.json", json.dumps({
            "model": "opus",
            "hooks": {"PostToolUse": [{"matcher": "Edit", "hooks": [
                {"type": "command",
                 "command": "bash scripts/zh.sh hook"},
                {"type": "command", "command": "my-own-hook"}]}]}}))
        code, _out = self._purge(yes=True)
        self.assertEqual(code, 0)
        data = json.loads((self.root / ".claude/settings.json")
                          .read_text(encoding="utf-8"))
        self.assertEqual(data["model"], "opus")
        commands = [h["command"] for g in
                    data["hooks"]["PostToolUse"] for h in g["hooks"]]
        self.assertEqual(commands, ["my-own-hook"])

    def test_purge_removes_symlinked_venv_tools_link_only(self):
        self._prefs("stealth", "non-smelly")
        outside = pathlib.Path(self.tmp).parent / "zh-purge-venv"
        outside.mkdir(exist_ok=True)
        self.addCleanup(shutil.rmtree, outside, True)
        (outside / "keep.txt").write_text("mine\n", encoding="utf-8")
        (self.root / ".venv-tools").symlink_to(
            outside, target_is_directory=True)
        code, out = self._purge(yes=True)
        self.assertEqual(code, 0)
        self.assertFalse((self.root / ".venv-tools").is_symlink())
        self.assertTrue((outside / "keep.txt").is_file())
        self.assertIn("delete .venv-tools", out)

    def test_purge_removes_broken_symlink_venv_tools(self):
        self._prefs("stealth", "non-smelly")
        (self.root / ".venv-tools").symlink_to(
            self.root / "gone", target_is_directory=True)
        code, _out = self._purge(yes=True)
        self.assertEqual(code, 0)
        self.assertFalse((self.root / ".venv-tools").is_symlink())

    def test_purge_removes_readonly_venv_tools(self):
        self._prefs("stealth", "non-smelly")
        locked = self._write(".venv-tools/lib/locked.py", "x = 1\n")
        locked.chmod(0o444)
        locked.parent.chmod(0o555)
        self.addCleanup(
            lambda: locked.parent.exists()
            and locked.parent.chmod(0o755))
        code, _out = self._purge(yes=True)
        self.assertEqual(code, 0)
        self.assertFalse((self.root / ".venv-tools").exists())

    def test_tracked_venv_tools_contents_held_without_tracked(self):
        self._prefs("minimal", "semi-smelly")
        self._write(".venv-tools/pyvenv.cfg", "home = x\n")
        _git(self.root, "add", "-f", ".venv-tools/pyvenv.cfg",
             "zh.json")
        _git(self.root, "commit", "-qm", "tracked venv")
        code, out = self._purge(yes=True)
        self.assertEqual(code, 0)
        self.assertIn("held: needs --tracked", out)
        self.assertTrue((self.root / ".venv-tools").is_dir())

    def test_purge_pin_removes_companion_keeps_other_hashes(self):
        self._prefs("minimal", "semi-smelly")
        self._write("requirements-tools.txt",
                    "slopthreshold==2.9.0 \\\n"
                    "    --hash=sha256:aaaa\n"
                    "zheaisnsaabn==2.9.0 \\\n"
                    "    --hash=sha256:bbbb\n"
                    "other==1.0 \\\n"
                    "    --hash=sha256:eeee\n")
        code, _out = self._purge(yes=True)
        self.assertEqual(code, 0)
        text = (self.root / "requirements-tools.txt").read_text(
            encoding="utf-8")
        self.assertNotIn("slopthreshold", text)
        self.assertNotIn("zheaisnsaabn", text)
        self.assertIn("other==1.0", text)
        self.assertIn("--hash=sha256:eeee", text)

    def test_purge_leftovers_and_hooks_path(self):
        self._prefs("stealth", "non-smelly")
        self._write("Directory.Build.props", "<Project />\n")
        self._write("global.json", "{}\n")
        self._write(".slopthreshold/health-cache.json", "{}\n")
        _git(self.root, "config", "core.hooksPath", ".githooks")
        code, _out = self._purge(yes=True)
        self.assertEqual(code, 0)
        self.assertFalse((self.root / "Directory.Build.props").exists())
        self.assertFalse((self.root / "global.json").exists())
        self.assertFalse(
            (self.root / ".slopthreshold/health-cache.json").exists())
        config = (self.root / ".git" / "config").read_text(
            encoding="utf-8")
        self.assertNotIn("hooksPath", config)


if __name__ == "__main__":
    unittest.main()
