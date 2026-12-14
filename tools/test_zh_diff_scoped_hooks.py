import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))

import zh


class Args:
    staged = False
    fix = False
    diff = True
    base = None
    full = False


class TempCwd(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self._tmp = tempfile.mkdtemp()
        os.chdir(self._tmp)

    def tearDown(self):
        os.chdir(self._cwd)


class TestPropertyResolution(unittest.TestCase):
    def test_resolves_indirected_version(self):
        props = zh._msbuild_properties(
            "<Project><PropertyGroup><SerilogVersion>3.0.0"
            "</SerilogVersion></PropertyGroup></Project>")
        resolved = zh._resolve_pin_versions(
            {"Serilog": "$(SerilogVersion)"}, props)
        self.assertEqual(resolved["Serilog"], "3.0.0")

    def test_unresolved_stays_literal(self):
        resolved = zh._resolve_pin_versions({"X": "$(Missing)"}, {})
        self.assertEqual(resolved["X"], "$(Missing)")


class TestChangedPinsVsBase(TempCwd):
    def _repo(self, props_version, pin_version):
        pathlib.Path("Directory.Build.props").write_text(
            "<Project><PropertyGroup><LibVersion>" + props_version
            + "</LibVersion></PropertyGroup></Project>",
            encoding="utf-8")
        pathlib.Path("Directory.Packages.props").write_text(
            '<Project><ItemGroup><PackageVersion Include="Lib" '
            'Version="' + pin_version + '" /></ItemGroup></Project>',
            encoding="utf-8")

    def test_legacy_indirected_pins_unchanged_not_graded(self):
        self._repo("1.0.0", "$(LibVersion)")
        with mock.patch.object(zh, "_health_base_ref",
                               return_value=("HEAD", True)), \
                mock.patch.object(zh, "run",
                                  return_value=(0, pathlib.Path(
                                      "Directory.Build.props").read_text(
                                          encoding="utf-8"))):
            _changed, _total, _b, _d, errors, drift = \
                zh._changed_pins_vs_base(None)
        # git show returns build props for every path in this stub;
        # the pin file parse of that text yields no pins at base, so
        # only assert no crash and drift empty for single version.
        self.assertEqual(errors, [])
        self.assertEqual(drift, "")

    def test_drift_only_when_introduced(self):
        old = [("Lib", "1.0.0")]
        new = [("Lib", "1.0.0"), ("Lib", "2.0.0")]
        self.assertEqual(zh._pin_drift(old), "")
        self.assertIn("lib", zh._pin_drift(new))


class TestLegacyWarn(unittest.TestCase):
    def test_stealth_decision_warns_health_and_format(self):
        config = {"adopt": {"features": {"legacy-warn": True}}}
        with mock.patch.object(zh, "ZH_CONFIG", config):
            self.assertTrue(zh._legacy_warn_only("health", Args()))
            self.assertTrue(zh._legacy_warn_only("format", Args()))
            self.assertFalse(zh._legacy_warn_only("lint", Args()))

    def test_no_decision_stays_strict(self):
        with mock.patch.object(zh, "ZH_CONFIG", {}):
            self.assertFalse(zh._legacy_warn_only("health", Args()))

    def test_warn_downgrade(self):
        config = {"adopt": {"features": {"legacy-warn": True}}}
        with mock.patch.object(zh, "ZH_CONFIG", config):
            res = zh._maybe_warn(zh.result("format", "fail", "x"), Args())
        self.assertEqual(res["status"], "warn")

    def test_stealth_template_defaults_legacy_warn_on(self):
        decisions = zh._template_decisions("stealth")
        self.assertTrue(decisions["legacy-warn"])
        self.assertFalse(zh._template_decisions("full")["legacy-warn"])
        self.assertFalse(zh._legacy_decisions()["legacy-warn"])


class TestFormatDiffScope(TempCwd):
    def test_dotnet_include_only_changed_cs(self):
        with mock.patch.object(zh, "_changed_lines",
                               return_value={"A.cs": {1}, "B.txt": {1}}):
            cmd = zh._dotnet_format_cmd(Args())
        self.assertIn("--include", cmd)
        self.assertIn("A.cs", cmd)
        self.assertNotIn("B.txt", cmd)

    def test_legacy_format_diagnostic_unchanged_line_not_blocking(self):
        out = "/repo/Legacy.cs(10,1): error WHITESPACE: fix"
        blocking, pre = zh._classify_format_diagnostics(
            out, {"Changed.cs": {1}})
        self.assertEqual(blocking, 0)
        self.assertEqual(pre, 1)

    def test_changed_line_diagnostic_blocks(self):
        out = "/repo/Changed.cs(1,1): error WHITESPACE: fix"
        blocking, _pre = zh._classify_format_diagnostics(
            out, {"Changed.cs": {1}})
        self.assertEqual(blocking, 1)


class TestBaseCandidates(unittest.TestCase):
    def test_integration_branch_tried_before_degrade(self):
        calls = []

        def fake_run(cmd, cwd=None):
            calls.append(cmd)
            if cmd[:2] == ["git", "rev-parse"] and "--abbrev-ref" in cmd:
                return 1, ""
            if cmd[:2] == ["git", "rev-parse"]:
                return 0, "abc123\n"
            if cmd[:2] == ["git", "merge-base"]:
                if cmd[2] == "origin/Environments/Dev/Dev":
                    return 0, "def456\n"
                return 1, ""
            return 1, ""

        with mock.patch.object(zh, "run", side_effect=fake_run):
            base, degraded = zh._health_base_ref(None)
        self.assertEqual(base, "def456")
        self.assertFalse(degraded)


if __name__ == "__main__":
    unittest.main()
