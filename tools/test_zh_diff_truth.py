import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh


def _args(**kw):
    base = {"diff": True, "staged": False, "kind": None,
            "msg_file": None, "hook_files": [], "reason": None}
    base.update(kw)
    return types.SimpleNamespace(**base)


class DiffDowngradeTests(unittest.TestCase):
    def test_untouched_ci_failure_warns_not_fails(self):
        results = [zh.result("ci", "fail", "azure-pipelines.yml bad"),
                   zh.result("chars", "pass", "clean")]
        out = zh._diff_downgrade(results, _args())
        # changed set is the real repo diff; ci relevance depends on
        # it, so assert through the relevance helper instead below
        self.assertEqual(out[1]["status"], "pass")

    def test_relevance(self):
        self.assertFalse(zh._diff_relevant("ci", {"src/a.cs"}))
        self.assertTrue(zh._diff_relevant(
            "ci", {".github/workflows/ci.yml"}))
        self.assertFalse(zh._diff_relevant(
            "agent-config", {"src/a.cs"}))
        self.assertTrue(zh._diff_relevant(
            "health", {"Directory.Packages.props"}))
        self.assertFalse(zh._diff_relevant("health", {"src/a.cs"}))

    def test_downgrade_with_mocked_changed(self):
        old = zh._changed_file_set
        zh._changed_file_set = lambda args: {"src/a.cs"}
        try:
            out = zh._diff_downgrade(
                [zh.result("ci", "fail", "old pipeline"),
                 zh.result("health", "fail", "old pins")], _args())
        finally:
            zh._changed_file_set = old
        self.assertEqual([r["status"] for r in out], ["warn", "warn"])
        self.assertIn("pre-existing", out[0]["detail"])

    def test_relevant_failure_stays_fail(self):
        old = zh._changed_file_set
        zh._changed_file_set = lambda args: {
            ".github/workflows/ci.yml"}
        try:
            out = zh._diff_downgrade(
                [zh.result("ci", "fail", "bad workflow")], _args())
        finally:
            zh._changed_file_set = old
        self.assertEqual(out[0]["status"], "fail")

    def test_whole_repo_mode_unchanged(self):
        out = zh._diff_downgrade(
            [zh.result("ci", "fail", "bad")],
            _args(diff=False, staged=False))
        self.assertEqual(out[0]["status"], "fail")


class TrackedArtifactTests(unittest.TestCase):
    def test_artifact_shapes(self):
        self.assertTrue(zh._is_tracked_artifact("TestResult.xml"))
        self.assertTrue(zh._is_tracked_artifact(
            "tests/TestResults/run.trx"))
        self.assertTrue(zh._is_tracked_artifact("src/bin/a.dll"))
        self.assertFalse(zh._is_tracked_artifact("src/Program.cs"))
        self.assertFalse(zh._is_tracked_artifact(
            "Directory.Packages.props"))

    def test_baseline_add_refuses_artifact(self):
        res = zh.check_baseline(_args(
            kind="add", msg_file="chars",
            hook_files=["TestResult.xml", "ST-FMT-14", "1"],
            reason="legacy artifact grandfathered"))
        self.assertEqual(res["status"], "fail")
        self.assertIn("never", res["detail"])


class HealthBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.getcwd()
        os.chdir(self.tmp.name)
        subprocess.run([shutil.which("git"), "init", "-q"], check=True)
        pathlib.Path("Directory.Packages.props").write_text(
            '<Project><ItemGroup>'
            '<PackageVersion Include="A" Version="1.0.0" />'
            "</ItemGroup></Project>", encoding="utf-8")
        backup = pathlib.Path(".slopthreshold/backup")
        backup.mkdir(parents=True)
        (backup / "Directory.Packages.props").write_text(
            '<Project><ItemGroup>'
            '<PackageVersion Include="A" Version="0.9.0" />'
            "</ItemGroup></Project>", encoding="utf-8")

    def tearDown(self):
        os.chdir(self.old)
        self.tmp.cleanup()

    def test_backup_ignored_and_bootstrap(self):
        self.assertEqual(zh._all_nuget_pins(), {"A": "1.0.0"})
        res = zh.check_baseline(_args(
            kind="bootstrap-health",
            reason="legacy pins grandfathered at adoption"))
        self.assertEqual(res["status"], "pass")
        data = json.loads(pathlib.Path(zh.BASELINE_REL).read_text(
            encoding="utf-8"))
        self.assertEqual(data["health_pins"], {"A": "1.0.0"})
        out = zh._health_bootstrapped("unused")
        self.assertEqual(out["status"], "skip")
        self.assertIn("bootstrapped", out["detail"])

    def test_bootstrap_needs_reason(self):
        res = zh.check_baseline(_args(kind="bootstrap-health"))
        self.assertEqual(res["status"], "fail")


class CoverageTests(unittest.TestCase):
    def test_relevance_more(self):
        self.assertTrue(zh._diff_relevant("docs-drift", {"a.md"}))
        self.assertTrue(zh._diff_relevant("types", {"a.py"}))
        self.assertTrue(zh._diff_relevant("drift", {".editorconfig"}))
        self.assertTrue(zh._diff_relevant("tags", {"STYLE_GUIDE.md"}))
        self.assertTrue(zh._diff_relevant(
            "agent-config", {"AGENTS.md"}))
        self.assertTrue(zh._diff_relevant("git", {"anything"}))
        self.assertFalse(zh._diff_relevant("git", set()))

    def test_tracked_artifacts_and_baseline_fail(self):
        tmp = tempfile.TemporaryDirectory()
        old = os.getcwd()
        os.chdir(tmp.name)
        try:
            subprocess.run([shutil.which("git"), "init", "-q"],
                           check=True)
            pathlib.Path("TestResult.xml").write_text(
                "x", encoding="utf-8")
            subprocess.run([shutil.which("git"), "add",
                            "TestResult.xml"], check=True)
            self.assertEqual(zh._tracked_artifacts(),
                             ["TestResult.xml"])
            res = zh.check_baseline(_args())
            self.assertEqual(res["status"], "fail")
            self.assertIn("TestResult.xml", res["detail"])
            pathlib.Path(".slopthreshold").mkdir()
            pathlib.Path(zh.BASELINE_REL).write_text(
                json.dumps({"version": 1,
                            "counts": {"chars": 9},
                            "health_pins": {"A": "1.0.0"}}),
                encoding="utf-8")
            res = zh.check_baseline(_args())
            self.assertEqual(res["status"], "fail")
            verdict = zh._chars_verdict(
                _args(diff=False), 1,
                "ERROR ST-FMT-14: 1 in file\nchecked 1 file(s)")
            self.assertEqual(verdict["status"], "fail")
            self.assertIn("never", verdict["detail"])
        finally:
            os.chdir(old)
            tmp.cleanup()

    def test_health_bootstrapped_changed(self):
        tmp = tempfile.TemporaryDirectory()
        old = os.getcwd()
        os.chdir(tmp.name)
        try:
            pathlib.Path("Directory.Packages.props").write_text(
                '<Project><ItemGroup>'
                '<PackageVersion Include="B" Version="2.0.0" />'
                "</ItemGroup></Project>", encoding="utf-8")
            pathlib.Path(".slopthreshold").mkdir()
            pathlib.Path(zh.BASELINE_REL).write_text(
                json.dumps({"health_pins": {"A": "1.0.0"}}),
                encoding="utf-8")
            old_results = zh._health_results
            zh._health_results = lambda script, targets: (
                "pass", ["graded"])
            try:
                out = zh._health_bootstrapped("unused")
            finally:
                zh._health_results = old_results
            self.assertEqual(out["status"], "pass")
            self.assertIn("added/moved", out["detail"])
        finally:
            os.chdir(old)
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
