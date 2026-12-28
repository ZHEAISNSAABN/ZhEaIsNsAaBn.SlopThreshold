"""Slice 2 (2.9.1): composite lint findings capped, ruff baseline,
loud local lint skip, ~/.dotnet discovery, agent-config
doctor/check consistency.

Unittest style: the CI tool unit-test step runs unittest without
pytest.
"""

import importlib.util
import io
import json
import os
import pathlib
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


zh = _load("zh")


def _args(**overrides):
    base = {"staged": False, "fix": False, "base": "base-ref"}
    base.update(overrides)
    return types.SimpleNamespace(**base)


class _TempCwd(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self._old = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self._old)

    def write(self, rel, text="x\n"):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


def _ruff_out(count, file="tools/x.py", rule="F401"):
    return "\n".join(
        f"{file}:{i}:1: {rule} unused import"
        for i in range(1, count + 1))


class CompositeLintFindingsTests(_TempCwd):
    def _check_lint(self, out, composite):
        with mock.patch.object(zh, "_lint_eslint", return_value=[]), \
                mock.patch.object(zh, "_lint_stylelint",
                                  return_value=[]), \
                mock.patch.object(zh, "_lint_actionlint",
                                  return_value=None), \
                mock.patch.object(zh, "_lint_hadolint",
                                  return_value=None), \
                mock.patch.object(zh, "_lint_files",
                                  return_value=["tools/x.py"]), \
                mock.patch.object(zh, "_ruff_available",
                                  return_value=True), \
                mock.patch.object(zh, "run", return_value=(1, out)):
            return zh.check_lint(_args(composite=composite))

    def test_composite_surfaces_capped_findings_in_detail(self):
        result = self._check_lint(_ruff_out(30), composite=True)
        self.assertEqual(result["status"], "fail")
        self.assertIn("ruff: tools/x.py:1:1: F401", result["detail"])
        self.assertIn("ruff: tools/x.py:20:1: F401", result["detail"])
        self.assertNotIn("tools/x.py:21:1", result["detail"])
        self.assertIn("and 11 more lint finding(s)",
                      result["detail"])

    def test_granular_shows_full_list(self):
        result = self._check_lint(_ruff_out(30), composite=False)
        self.assertIn("tools/x.py:30:1: F401", result["detail"])
        self.assertNotIn("more lint finding", result["detail"])

    def test_findings_not_printed_as_side_effect(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self._check_lint(_ruff_out(3), composite=True)
        self.assertEqual(buf.getvalue(), "")

    def test_eslint_findings_surface_too(self):
        entry = zh._LintEntry("eslint", 1, ["src/a.ts:1:1 error x"])
        with mock.patch.object(zh, "_lint_eslint",
                               return_value=[entry]), \
                mock.patch.object(zh, "_lint_stylelint",
                                  return_value=[]), \
                mock.patch.object(zh, "_lint_actionlint",
                                  return_value=None), \
                mock.patch.object(zh, "_lint_hadolint",
                                  return_value=None), \
                mock.patch.object(zh, "_lint_ruff",
                                  return_value=None):
            result = zh.check_lint(_args(composite=True))
        self.assertEqual(result["status"], "fail")
        self.assertIn("eslint: src/a.ts:1:1 error x",
                      result["detail"])


class RuffBaselineTests(_TempCwd):
    def _lint_ruff(self, out, staged=False):
        with mock.patch.object(zh, "_lint_files",
                               return_value=["tools/x.py"]), \
                mock.patch.object(zh, "_ruff_available",
                                  return_value=True), \
                mock.patch.object(zh, "run", return_value=(1, out)):
            return zh._lint_ruff(_args(staged=staged), [])

    def _baseline(self, data):
        self.write(zh.BASELINE_REL, json.dumps(data))

    def test_counts_baseline_grandfathers_preexisting(self):
        self._baseline({"version": 1, "counts": {"ruff": 3}})
        entry = self._lint_ruff(_ruff_out(3))
        self.assertEqual(entry, ("ruff", 0))
        self.assertIn("at/under the baseline", entry.findings[0])

    def test_growth_past_baseline_fails_and_names_it(self):
        self._baseline({"version": 1, "counts": {"ruff": 2}})
        entry = self._lint_ruff(_ruff_out(3))
        self.assertEqual(entry, ("ruff", 1))
        self.assertIn("ruff baseline exceeded: 3 finding(s) "
                      "vs baseline 2", entry.findings[0])

    def test_per_file_rule_entries_grandfather(self):
        self._baseline({"version": 1, "entries": [{
            "check": "ruff", "file": "tools/x.py", "rule": "F401",
            "count": 2, "reason": "pre-existing"}]})
        self.assertEqual(self._lint_ruff(_ruff_out(2)),
                         ("ruff", 0))
        moved = _ruff_out(1, file="tools/y.py")
        self.assertEqual(self._lint_ruff(moved), ("ruff", 1))

    def test_no_baseline_names_the_grandfather_path(self):
        entry = self._lint_ruff(_ruff_out(1))
        self.assertEqual(entry, ("ruff", 1))
        self.assertIn("zh baseline add ruff <file> <rule> <count>",
                      entry.findings[-1])

    def test_staged_subset_not_excused_by_whole_baseline(self):
        self._baseline({"version": 1, "counts": {"ruff": 99}})
        entry = self._lint_ruff(_ruff_out(1), staged=True)
        self.assertEqual(entry, ("ruff", 1))

    def test_adopt_baseline_records_ruff_count(self):
        self.write("tools/x.py", "import os\n")
        with mock.patch.object(zh, "find_tool", return_value=None), \
                mock.patch.object(zh, "_ruff_available",
                                  return_value=True), \
                mock.patch.object(zh, "run",
                                  return_value=(1, _ruff_out(4))), \
                redirect_stdout(io.StringIO()):
            zh._adopt_baseline_step(pathlib.Path(), False)
        self.assertEqual(zh._load_baseline(), {"ruff": 4})

    def test_adopt_baseline_warns_without_ruff(self):
        self.write("tools/x.py", "import os\n")
        buf = io.StringIO()
        with mock.patch.object(zh, "find_tool", return_value=None), \
                mock.patch.object(zh, "_ruff_available",
                                  return_value=False), \
                redirect_stdout(buf):
            zh._adopt_baseline_step(pathlib.Path(), False)
        self.assertIn("no ruff baseline was recorded",
                      buf.getvalue())


class LoudLocalLintSkipTests(_TempCwd):
    def test_ruff_missing_warns_loudly_not_skip(self):
        self.write("tools/x.py", "x = 1\n")
        with mock.patch.object(zh.shutil, "which",
                               return_value=None), \
                mock.patch.object(zh, "_module_available",
                                  return_value=False):
            result = zh.check_lint(_args())
        self.assertEqual(result["status"], "warn")
        self.assertIn("WARNING: lint did not run locally for ruff",
                      result["detail"])
        self.assertIn("pip install ruff", result["detail"])

    def test_configured_eslint_without_node_modules_warns(self):
        self.write("package.json", "{}\n")
        self.write("eslint.config.mjs", "export default []\n")
        with mock.patch.object(zh.shutil, "which",
                               return_value="/usr/bin/npx"):
            result = zh.check_lint(_args())
        self.assertEqual(result["status"], "warn")
        self.assertIn("eslint is configured but did not run "
                      "locally", result["detail"])
        self.assertIn("npm ci", result["detail"])

    def test_no_linters_apply_still_skips(self):
        self.write("README.md", "hi\n")
        with mock.patch.object(zh.shutil, "which",
                               return_value=None), \
                mock.patch.object(zh, "_module_available",
                                  return_value=False):
            result = zh.check_lint(_args())
        self.assertEqual(result["status"], "skip")
        self.assertEqual(result["detail"], "no linters apply")

    def test_node_root_without_install_warns_instead_of_skip(self):
        self.write("package.json", "{}\n")
        with mock.patch.object(zh, "_lint_eslint", return_value=[]), \
                mock.patch.object(zh, "_lint_stylelint",
                                  return_value=[]), \
                mock.patch.object(zh, "_lint_actionlint",
                                  return_value=None), \
                mock.patch.object(zh, "_lint_hadolint",
                                  return_value=None), \
                mock.patch.object(zh, "_lint_ruff",
                                  return_value=None):
            result = zh.check_lint(_args())
        self.assertEqual(result["status"], "warn")
        self.assertIn("WARNING: lint did NOT run locally",
                      result["detail"])


class DotnetDiscoveryTests(_TempCwd):
    def _fake_home_dotnet(self):
        exe = self.root / ".dotnet" / "dotnet"
        exe.parent.mkdir(parents=True)
        exe.write_text("#!/bin/sh\n", encoding="utf-8")
        exe.chmod(0o755)
        return exe

    def test_home_dotnet_found_off_path(self):
        exe = self._fake_home_dotnet()
        with mock.patch.object(zh.shutil, "which",
                               return_value=None), \
                mock.patch.object(zh.pathlib.Path, "home",
                                  return_value=self.root):
            self.assertEqual(zh._dotnet_exe(), str(exe))
            self.assertEqual(zh._resolve_cmd(["dotnet", "build"]),
                             [str(exe), "build"])

    def test_path_dotnet_wins(self):
        self._fake_home_dotnet()
        with mock.patch.object(zh.shutil, "which",
                               return_value="/usr/bin/dotnet"), \
                mock.patch.object(zh.pathlib.Path, "home",
                                  return_value=self.root):
            self.assertEqual(zh._dotnet_exe(), "dotnet")

    def test_no_dotnet_anywhere_is_none(self):
        with mock.patch.object(zh.shutil, "which",
                               return_value=None), \
                mock.patch.object(zh.pathlib.Path, "home",
                                  return_value=self.root):
            self.assertIsNone(zh._dotnet_exe())
            self.assertEqual(zh._installed_dotnet_majors(), [])

    def test_build_uses_home_dotnet_off_path(self):
        self._fake_home_dotnet()
        self.write("App.csproj", "<Project />\n")
        with mock.patch.object(zh.shutil, "which",
                               return_value=None), \
                mock.patch.object(zh.pathlib.Path, "home",
                                  return_value=self.root), \
                mock.patch.object(zh, "run",
                                  return_value=(0, "")) as run_mock:
            result = zh.check_build()
        self.assertEqual(result["status"], "pass")
        run_mock.assert_called_once_with(["dotnet", "build"])


class AgentConfigConsistencyTests(_TempCwd):
    def _fake_run(self, cmd, cwd=None):
        return 0, ""

    def _both(self):
        with mock.patch.object(zh, "run", self._fake_run), \
                mock.patch.object(zh, "ZH_CONFIG", {}):
            check = zh.check_agent_config(_args())
            doctor = zh._doctor_agent_config_row()
        return check, doctor

    def test_hidden_instruction_fails_both(self):
        self.write("AGENTS.md", "# Rules\nBe kind\u200b now.\n")
        check, doctor = self._both()
        self.assertEqual(check["status"], "fail")
        self.assertEqual(doctor["status"], "fail")
        self.assertIn("invisible U+200B", doctor["detail"])

    def test_standing_warning_warns_both(self):
        self.write(".mcp.json", json.dumps({"mcpServers": {
            "a": {"command": "npx", "args": ["some-pkg"]}}}))
        self.write("AGENTS.md", "# R\n")
        check, doctor = self._both()
        self.assertEqual(check["status"], "warn")
        self.assertEqual(doctor["status"], "warn")
        self.assertIn("unpinned", doctor["detail"])

    def test_clean_and_covered_passes_both(self):
        self.write("AGENTS.md", "# R\n")
        self.write(".github/CODEOWNERS", "\n".join(
            zh._codeowners_block("octo")) + "\n")
        check, doctor = self._both()
        self.assertEqual(check["status"], "pass")
        self.assertEqual(doctor["status"], "pass")
        self.assertIn("covers all agent paths", doctor["detail"])

    def test_clean_but_uncovered_doctor_warns_check_passes(self):
        self.write("AGENTS.md", "# R\n")
        check, doctor = self._both()
        self.assertEqual(check["status"], "pass")
        self.assertEqual(doctor["status"], "warn")
        self.assertIn("no CODEOWNERS", doctor["detail"])

    def test_no_agent_config_skips_both_same_reason(self):
        self.write("README.md", "hi\n")
        check, doctor = self._both()
        self.assertEqual(check["status"], "skip")
        self.assertEqual(doctor["status"], "skip")
        self.assertEqual(check["detail"], doctor["detail"])


if __name__ == "__main__":
    unittest.main()
