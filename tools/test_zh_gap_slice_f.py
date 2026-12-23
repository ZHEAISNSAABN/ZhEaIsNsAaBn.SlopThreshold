import json
import os
import pathlib
import sys
import tempfile
import time
import types as _types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh


def _args(command="coverage"):
    return _types.SimpleNamespace(
        staged=False, diff=False, base=None, command=command)


class _TmpRepo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.getcwd()
        os.chdir(self._tmp.name)
        self._config = zh.ZH_CONFIG
        zh.ZH_CONFIG = {}

    def tearDown(self):
        zh.ZH_CONFIG = self._config
        os.chdir(self._old)
        self._tmp.cleanup()

    def write(self, name, text):
        path = pathlib.Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def changed(self, mapping):
        return mock.patch.object(
            zh, "_governance_changed",
            return_value=(mapping, "HEAD", False))


COBERTURA = """<?xml version="1.0"?>
<coverage><sources><source>/repo</source></sources>
<packages><package><classes>
<class filename="App/Service.cs"><lines>
<line number="1" hits="3"/><line number="2" hits="0"/>
<line number="3" hits="1"/>
</lines></class>
</classes></package></packages></coverage>
"""


class DiffCoverage(_TmpRepo):
    def test_cobertura_diff_percent_and_uncovered_lines(self):
        self.write("App/Service.cs", "a\nb\nc\n")
        self.write("coverage.cobertura.xml", COBERTURA)
        zh.ZH_CONFIG = {"coverage": {"min_diff_percent": 80}}
        with self.changed({"App/Service.cs": {1, 2, 3}}):
            row = zh.check_coverage(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("66.7%", row["detail"])
        self.assertIn("App/Service.cs: uncovered changed line(s) 2",
                      row["detail"])

    def test_lcov_and_shard_merge_union(self):
        self.write("src/app.ts", "a\nb\n")
        self.write("coverage/lcov.info",
                   "SF:src/app.ts\nDA:1,1\nDA:2,0\nend_of_record\n")
        self.write("other/lcov.info",
                   "SF:src/app.ts\nDA:1,0\nDA:2,5\nend_of_record\n")
        zh.ZH_CONFIG = {"coverage": {
            "min_diff_percent": 80,
            "reports": ["coverage/lcov.info", "other/lcov.info"]}}
        with self.changed({"src/app.ts": {1, 2}}):
            row = zh.check_coverage(_args())
        self.assertEqual(row["status"], "pass")
        self.assertIn("100.0%", row["detail"])

    def test_coverage_py_json(self):
        self.write("pkg/mod.py", "a\nb\n")
        self.write("coverage.json", json.dumps({"files": {
            "pkg/mod.py": {"executed_lines": [1],
                           "missing_lines": [2]}}}))
        with self.changed({"pkg/mod.py": {1, 2}}):
            row = zh.check_coverage(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("50.0%", row["detail"])

    def test_absent_file_counts_uncovered(self):
        self.write("App/New.cs", "a\nb\n")
        self.write("coverage.cobertura.xml", COBERTURA)
        zh.ZH_CONFIG = {"coverage": {"min_diff_percent": 80}}
        with self.changed({"App/New.cs": {1, 2}}):
            row = zh.check_coverage(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("absent from coverage report", row["detail"])

    def test_stale_report_fails_by_name(self):
        report = self.write("coverage.cobertura.xml", COBERTURA)
        old = time.time() - 3600
        os.utime(report, (old, old))
        self.write("App/Service.cs", "a\nb\nc\n")
        with self.changed({"App/Service.cs": {1}}):
            row = zh.check_coverage(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("stale coverage report", row["detail"])

    def test_no_report_skips_with_reason(self):
        row = zh.check_coverage(_args())
        self.assertEqual(row["status"], "skip")
        self.assertIn("no coverage report found", row["detail"])

    def test_not_opted_in_skips_in_composite(self):
        row = zh.check_coverage(_args(command="pr"))
        self.assertEqual(row["status"], "skip")
        self.assertIn("opt-in", row["detail"])

    def test_test_files_excluded(self):
        self.write("App/ServiceTests.cs", "a\n")
        self.write("coverage.cobertura.xml", COBERTURA)
        with self.changed({"App/ServiceTests.cs": {1}}):
            row = zh.check_coverage(_args())
        self.assertEqual(row["status"], "pass")
        self.assertIn("no executable changed lines", row["detail"])


class StrykerDeepening(_TmpRepo):
    def test_config_discovered_in_project_folder(self):
        self.assertFalse(zh._stryker_configured())
        self.write("projects/app/stryker.conf.mjs", "export default {}")
        self.assertTrue(zh._stryker_configured())
        self.assertEqual(zh._stryker_config_files(),
                         ["projects/app/stryker.conf.mjs"])

    def test_dotnet_run_scoped_and_fresh_report_only(self):
        stale = self.write(
            "StrykerOutput/old/mutation-report.json",
            json.dumps({"files": {"A.cs": {"mutants": [
                {"status": "Killed"}]}}}))
        old = time.time() - 3600
        os.utime(stale, (old, old))
        fresh = json.dumps({"files": {"App/Service.cs": {"mutants": [
            {"status": "Killed"}, {"status": "Survived"},
            {"status": "NoCoverage"}]}}})
        calls = []

        def fake_run(cmd):
            calls.append(cmd)
            self.write("StrykerOutput/new/mutation-report.json", fresh)
            return 0, "done"

        with mock.patch.object(zh, "run", side_effect=fake_run):
            score, _code, out = zh._run_stryker(["App/Service.cs"])
        self.assertEqual(
            calls[0],
            ["dotnet", "stryker", "--mutate", "**/Service.cs"])
        self.assertAlmostEqual(score, 33.3, places=1)
        self.assertIn("survived mutants most in: App/Service.cs (2)",
                      out)

    def test_js_run_mutate_list(self):
        calls = []

        def fake_run(cmd):
            calls.append(cmd)
            return 0, "mutation score: 90%"

        with mock.patch.object(zh, "run", side_effect=fake_run):
            score, _code, _out = zh._run_stryker(
                ["src/app.ts", "src/util.ts"])
        self.assertEqual(calls[0][:3], ["npx", "stryker", "run"])
        self.assertIn("src/app.ts,src/util.ts", calls[0])
        self.assertEqual(score, 90.0)

    def test_stale_report_never_grades(self):
        stale = self.write("mutation-report.json", json.dumps(
            {"files": {"A.cs": {"mutants": [{"status": "Killed"}]}}}))
        old = time.time() - 3600
        os.utime(stale, (old, old))
        self.assertIsNone(zh._stryker_report_score(time.time()))
        self.assertEqual(zh._stryker_report_score(), 100.0)


if __name__ == "__main__":
    unittest.main()
