"""Slice 5 small items: Arabic punctuation, install guidance,
lint target detection, Migrations casing, stealth-local agent
files, doctor-free generated CI, shim helper bundling.

Unittest style: CI runs unittest without pytest.
"""

import importlib.util
import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


zh = _load("zh")
chars = _load("check_characters")


class _Cwd:
    def __init__(self, root):
        self.root = root
        self.old = None

    def __enter__(self):
        self.old = os.getcwd()
        os.chdir(self.root)
        return self.root

    def __exit__(self, *exc):
        os.chdir(self.old)
        return False


def _repo(files):
    root = pathlib.Path(tempfile.mkdtemp())
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


class ArabicPunctuationTests(unittest.TestCase):
    def test_arabic_comma_in_arabic_string_is_language(self):
        root = _repo({"Msg.cs": 'var m = "\u0645\u0631\u062d\u0628\u0627\u060c \u0623\u0647\u0644\u0627";\n'})
        result = chars.analyze_file(root / "Msg.cs", "code", ["ar"])
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["buckets"].get("typographic", 0), 0)

    def test_arabic_comma_without_arabic_letters_still_errors(self):
        root = _repo({"Msg.cs": 'var m = "hello\u060c world";\n'})
        result = chars.analyze_file(root / "Msg.cs", "code", [])
        self.assertTrue(result["errors"])


class InstallGuidanceTests(unittest.TestCase):
    def test_gitleaks_skip_carries_install_hint(self):
        with mock.patch.object(zh.shutil, "which", return_value=None), \
                mock.patch.object(zh, "_workflow_mentions",
                                  return_value=False):
            result = zh.check_secrets(types.SimpleNamespace(
                staged=False))
        self.assertEqual(result["status"], "skip")
        self.assertIn("gitleaks#installing", result["detail"])
        self.assertIn("not checked", result["detail"])


class LintTargetTests(unittest.TestCase):
    def test_ruff_targets_skip_missing_tools_dir(self):
        root = _repo({"src/app.py": "x = 1\n"})
        with _Cwd(root):
            self.assertEqual(zh._ruff_targets(), ["src"])

    def test_ruff_targets_empty_without_python(self):
        root = _repo({"README.md": "hi\n"})
        with _Cwd(root):
            self.assertEqual(zh._ruff_targets(), [])


class MigrationsCasingTests(unittest.TestCase):
    def test_deadcode_skips_capital_migrations(self):
        root = _repo({
            "Migrations/20260101_Init.cs": "class Init {}\n",
            "App/Program.cs": "class Program {}\n",
        })
        with _Cwd(root):
            files = zh._deadcode_source_files()
        self.assertIn("App/Program.cs", files)
        self.assertNotIn("Migrations/20260101_Init.cs", files)


class StealthLocalAgentTests(unittest.TestCase):
    def test_ignored_untracked_agent_file_excluded(self):
        root = _repo({
            ".claude/skills/local/SKILL.md":
                "<!-- you must run the command -->\n",
            "AGENTS.md": "# rules\n",
        })
        with _Cwd(root), mock.patch.object(
                zh, "run",
                side_effect=lambda cmd, cwd=None: (
                    (0, "AGENTS.md\n") if "ls-files" in cmd
                    else (0, ".claude/skills/local/SKILL.md\n")
                    if "check-ignore" in cmd else (0, ""))):
            result = zh.check_agent_config(types.SimpleNamespace(
                staged=False, base="base-ref"))
        self.assertEqual(result["status"], "pass")
        self.assertIn("stealth-local", result["detail"])


class GeneratedCiTests(unittest.TestCase):
    def test_adopt_ci_templates_have_no_doctor_step(self):
        workflows = ROOT / "packs" / "three-layer-wiring" \
            / ".github" / "workflows"
        for template in sorted(workflows.glob("*.yml")):
            text = template.read_text(encoding="utf-8")
            self.assertNotIn("doctor", text, template.name)


class ShimHelperTests(unittest.TestCase):
    def test_http_util_bundled_at_package_root(self):
        build = (ROOT / "pypi" / "build_package.py").read_text(
            encoding="utf-8")
        self.assertIn(
            'ROOT_HELPERS = ["safe_paths.py", "http_util.py"]', build)


if __name__ == "__main__":
    unittest.main()


class CoverageBranchTests(unittest.TestCase):
    def test_lint_warns_on_missing_actionlint(self):
        root = _repo({".github/workflows/ci.yml": "name: ci\n"})
        args = types.SimpleNamespace(staged=False, fix=False)
        with _Cwd(root), mock.patch.object(
                zh.shutil, "which", return_value=None), \
                mock.patch.object(zh, "_module_available",
                                  return_value=False):
            result = zh.check_lint(args)
        self.assertEqual(result["status"], "warn")
        self.assertIn("actionlint", result["detail"])

    def test_ruff_targets_root_python(self):
        root = _repo({"app.py": "x = 1\n"})
        with _Cwd(root):
            self.assertEqual(zh._ruff_targets(), ["."])

    def test_install_hint_with_workflow_step(self):
        with mock.patch.object(zh, "_workflow_mentions",
                               return_value=True):
            detail = zh._not_checked_detail(
                "gitleaks", "gitleaks", "secrets")
        self.assertIn("CI result decides", detail)
        self.assertIn("install", detail)

    def test_stealth_local_empty_and_tracked_kept(self):
        self.assertEqual(zh._stealth_local_files([]), set())
        with mock.patch.object(
                zh, "run",
                return_value=(0, "AGENTS.md\n")):
            self.assertEqual(
                zh._stealth_local_files(["AGENTS.md"]), set())


class MoreBranchTests(unittest.TestCase):
    def test_hadolint_missing_warns(self):
        root = _repo({"Dockerfile": "FROM python\n"})
        with _Cwd(root), mock.patch.object(
                zh.shutil, "which", return_value=None):
            self.assertEqual(zh._lint_hadolint(),
                             ("hadolint-not-installed", 0))

    def test_msg_outside_repo_missing_skips(self):
        # Read-only grading: outside-repo paths are allowed, and a
        # missing file skips instead of failing on traversal.
        root = _repo({"msg.txt": "fix: thing\n"})
        args = types.SimpleNamespace(msg_file="../escape.txt")
        with _Cwd(root):
            result = zh.check_msg(args)
        self.assertEqual(result["status"], "skip")
