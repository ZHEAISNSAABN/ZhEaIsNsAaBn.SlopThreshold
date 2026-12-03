"""Coverage for zh.json config loading, Ruff lint/hook paths, and the
linear-regex fixes (licence split, PKG_RE). Unittest style: the CI tool
unit-test step runs unittest without pytest."""

import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


zh = _load("zh")
health = _load("check_package_health")
tags = _load("validate_guide_tags")


class LoadZhConfigTests(unittest.TestCase):
    def _with_config(self, content):
        tmp = tempfile.mkdtemp()
        tools_dir = pathlib.Path(tmp) / "tools"
        tools_dir.mkdir()
        fake_zh = tools_dir / "zh.py"
        fake_zh.write_text("# placeholder\n", encoding="utf-8")
        if content is not None:
            (pathlib.Path(tmp) / "zh.json").write_text(content, encoding="utf-8")
        with mock.patch.object(zh, "__file__", str(fake_zh)):
            return zh._load_zh_config()

    def test_valid_config_loads(self):
        cfg = self._with_config(json.dumps({"chars_allow": ["docs/**"], "drift_args": ["--x"]}))
        self.assertEqual(cfg["chars_allow"], ["docs/**"])
        self.assertEqual(cfg["drift_args"], ["--x"])

    def test_invalid_json_returns_empty(self):
        self.assertEqual(self._with_config("{not json"), {})

    def test_missing_config_returns_empty(self):
        self.assertEqual(self._with_config(None), {})

    def test_cwd_fallback_for_pip_layout(self):
        # Pip layout: zh.py inside site-packages, no zh.json beside it;
        # the repo-root zh.json is found via the working directory.
        tmp = tempfile.mkdtemp()
        pkg_dir = pathlib.Path(tmp) / "site-packages" / "slopthreshold"
        pkg_dir.mkdir(parents=True)
        fake_zh = pkg_dir / "zh.py"
        fake_zh.write_text("# placeholder\n", encoding="utf-8")
        repo = pathlib.Path(tmp) / "repo"
        repo.mkdir()
        (repo / "zh.json").write_text(json.dumps({"chars_allow": ["src/**"]}), encoding="utf-8")
        old_cwd = os.getcwd()
        os.chdir(repo)
        self.addCleanup(os.chdir, old_cwd)
        with mock.patch.object(zh, "__file__", str(fake_zh)):
            cfg = zh._load_zh_config()
        self.assertEqual(cfg["chars_allow"], ["src/**"])


class PassFailResultTests(unittest.TestCase):
    def test_all_pass(self):
        self.assertEqual(zh._pass_fail_result("x", [("a", 0)])["status"], "pass")

    def test_failure_named(self):
        out = zh._pass_fail_result("x", [("a", 0), ("b", 1)])
        self.assertEqual(out["status"], "fail")
        self.assertIn("b", out["detail"])


class LintRuffTests(unittest.TestCase):
    def _args(self):
        return types.SimpleNamespace(staged=False, fix=False)

    def test_no_files_skips(self):
        with mock.patch.object(zh, "_lint_files", return_value=[]):
            self.assertIsNone(zh._lint_ruff(self._args(), []))

    def test_ruff_missing_skips(self):
        with mock.patch.object(zh, "_lint_files", return_value=["tools/x.py"]), \
             mock.patch.object(zh.shutil, "which", return_value=None), \
             mock.patch.object(zh, "_module_available", return_value=False):
            self.assertIsNone(zh._lint_ruff(self._args(), []))

    def test_clean_passes(self):
        with mock.patch.object(zh, "_lint_files", return_value=["tools/x.py"]), \
             mock.patch.object(zh, "_module_available", return_value=True), \
             mock.patch.object(zh, "run", return_value=(0, "")):
            self.assertEqual(zh._lint_ruff(self._args(), []), ("ruff", 0))

    def test_findings_fail(self):
        with mock.patch.object(zh, "_lint_files", return_value=["tools/x.py"]), \
             mock.patch.object(zh, "_module_available", return_value=True), \
             mock.patch.object(zh, "run", return_value=(1, "x.py:1:1 F401")):
            self.assertEqual(zh._lint_ruff(self._args(), []), ("ruff", 1))


class HookRuffTests(unittest.TestCase):
    def test_non_python_files_skip(self):
        self.assertEqual(zh._hook_ruff_findings(["README.md"]), [])

    def test_ruff_unavailable_skips(self):
        with mock.patch.object(zh, "_module_available", return_value=False):
            self.assertEqual(zh._hook_ruff_findings(["tools/x.py"]), [])

    def test_clean_file_no_findings(self):
        with mock.patch.object(zh, "_module_available", return_value=True), \
             mock.patch.object(zh, "run", return_value=(0, "")):
            self.assertEqual(zh._hook_ruff_findings(["tools/x.py"]), [])

    def test_findings_returned(self):
        with mock.patch.object(zh, "_module_available", return_value=True), \
             mock.patch.object(zh, "run", return_value=(1, "x.py:1:1 F401\n\n")):
            self.assertEqual(zh._hook_ruff_findings(["tools/x.py"]), ["x.py:1:1 F401"])


class LicenceSplitTests(unittest.TestCase):
    def test_permissive_and(self):
        self.assertTrue(health._licence_is_permissive("MIT AND Apache-2.0"))

    def test_permissive_or_parens(self):
        self.assertTrue(health._licence_is_permissive("(MIT OR BSD-3-Clause)"))

    def test_copyleft_rejected(self):
        self.assertFalse(health._licence_is_permissive("MIT AND GPL-3.0"))

    def test_extra_whitespace_normalized(self):
        self.assertTrue(health._licence_is_permissive("MIT   AND\t Apache-2.0"))


class FindPackagesTests(unittest.TestCase):
    def test_dotnet_package(self):
        self.assertEqual(tags.find_packages("`ZhEaIsNsAaBn.LayerResponse`"), ["ZhEaIsNsAaBn.LayerResponse"])

    def test_npm_package(self):
        self.assertEqual(tags.find_packages("`@zheaisnsaabn/page-model`"), ["@zheaisnsaabn/page-model"])

    def test_trailing_dot_rejected(self):
        self.assertEqual(tags.find_packages("`ZhEaIsNsAaBn.`"), [])

    def test_double_dot_and_unquoted_rejected(self):
        self.assertEqual(tags.find_packages("`ZhEaIsNsAaBn..LayerResponse` and ZhEaIsNsAaBn.Sql"), [])

    def test_mixed_text_order(self):
        text = "use `ZhEaIsNsAaBn.Sql` with `@zheaisnsaabn/page-builder`, not `Other.Package`"
        self.assertEqual(tags.find_packages(text), ["ZhEaIsNsAaBn.Sql", "@zheaisnsaabn/page-builder"])


if __name__ == "__main__":
    unittest.main()
