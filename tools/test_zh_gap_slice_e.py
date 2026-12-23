import json
import os
import pathlib
import sys
import tempfile
import types as _types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh


def _args():
    return _types.SimpleNamespace(staged=False, diff=False, base=None)


class _TmpRepo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.getcwd()
        os.chdir(self._tmp.name)

    def tearDown(self):
        os.chdir(self._old)
        self._tmp.cleanup()

    def write(self, name, text):
        path = pathlib.Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


class DotnetTypeAudit(_TmpRepo):
    def test_explicit_disables_fail(self):
        self.write("App/App.csproj", "<Project></Project>")
        self.write("Directory.Build.props",
                   "<Project><PropertyGroup>"
                   "<Nullable>disable</Nullable>"
                   "<AnalysisLevelSecurity>none</AnalysisLevelSecurity>"
                   "<EnableNETAnalyzers>false</EnableNETAnalyzers>"
                   "</PropertyGroup></Project>")
        row = zh.check_types(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("Nullable disabled", row["detail"])
        self.assertIn("ST-DEP-11", row["detail"])

    def test_missing_config_warns_not_fails(self):
        self.write("App/App.csproj", "<Project></Project>")
        row = zh.check_types(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("AnalysisLevelSecurity not set", row["detail"])

    def test_house_config_passes(self):
        self.write("App/App.csproj", "<Project></Project>")
        self.write("Directory.Build.props",
                   "<Project><PropertyGroup>"
                   "<Nullable>enable</Nullable>"
                   "<AnalysisLevelSecurity>latest-all"
                   "</AnalysisLevelSecurity>"
                   "</PropertyGroup></Project>")
        row = zh.check_types(_args())
        self.assertEqual(row["status"], "pass")


class TsTypeAudit(_TmpRepo):
    def test_strict_false_fails(self):
        self.write("tsconfig.json",
                   '{"compilerOptions": {"strict": false}}')
        row = zh.check_types(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("strict=false", row["detail"])

    def test_angular_without_strict_templates_warns(self):
        self.write("package.json", json.dumps(
            {"dependencies": {"@angular/core": "20.0.0"},
             "scripts": {"typecheck": "tsc --noEmit"}}))
        self.write("tsconfig.json",
                   '{"compilerOptions": {"strict": true}}')
        row = zh.check_types(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("strictTemplates", row["detail"])

    def test_strict_templates_false_fails(self):
        self.write("tsconfig.app.json",
                   '{"compilerOptions": {"strict": true},'
                   ' "angularCompilerOptions":'
                   ' {"strictTemplates": false}}')
        row = zh.check_types(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("ST-FE-NG-01", row["detail"])


class SastGate(_TmpRepo):
    def test_no_rules_skips_with_position(self):
        row = zh.check_sast(_args())
        self.assertEqual(row["status"], "skip")
        self.assertIn("docs/sast.md", row["detail"])

    def test_rules_without_semgrep_skips_named(self):
        self.write(".semgrep.yml", "rules: []\n")
        with mock.patch.object(zh.shutil, "which", return_value=None):
            row = zh.check_sast(_args())
        self.assertEqual(row["status"], "skip")
        self.assertIn("not run", row["detail"])

    def test_error_findings_fail(self):
        self.write(".semgrep.yml", "rules: []\n")
        payload = json.dumps({"results": [{
            "path": "app.py", "start": {"line": 3},
            "check_id": "house.sql", "extra": {"severity": "ERROR"}}]})
        with mock.patch.object(zh.shutil, "which",
                               return_value="/usr/bin/semgrep"), \
                mock.patch.object(zh, "run", return_value=(1, payload)):
            row = zh.check_sast(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("app.py:3", row["detail"])

    def test_clean_passes_and_wired_in_composites(self):
        self.write(".semgrep.yml", "rules: []\n")
        with mock.patch.object(zh.shutil, "which",
                               return_value="/usr/bin/semgrep"), \
                mock.patch.object(
                    zh, "run",
                    return_value=(0, json.dumps({"results": []}))):
            row = zh.check_sast(_args())
        self.assertEqual(row["status"], "pass")
        self.assertIn("sast", zh.GRANULAR)
        for composite in ("check", "pr", "release"):
            self.assertIn("sast", zh.COMPOSITES[composite])


if __name__ == "__main__":
    unittest.main()
