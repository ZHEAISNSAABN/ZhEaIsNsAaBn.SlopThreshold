"""Coverage for build_reports_site rendering/collect paths, pr_comment
Sonar/upsert paths, report_pdf rendering and codeql_report edges.
Network and subprocess are mocked. Unittest style."""

import contextlib
import importlib.util
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import build_reports_site as brs  # noqa: E402
import codeql_report  # noqa: E402
import pr_comment  # noqa: E402
import report_pdf  # noqa: E402


class FakeResp:
    def __init__(self, payload):
        self._raw = json.dumps(payload).encode()

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


DRIFT_JSON = json.dumps({
    "generated_at": "2026-12-03", "severity_mode": "material", "fail_on": "material",
    "profiles": [{
        "profile": {"name": "ZhEaIsNsAaBn Way"},
        "counts": {"matched": 361, "missing_locally": 1},
        "severity_mismatches": [
            {"id": "S1", "material": True, "local_severity": "error", "sonar_severity": "warning"},
            {"id": "S2", "material": False},
        ],
        "missing_locally": [{"id": f"S{i}", "sonar_severity": "error", "type": "BUG", "name": f"rule {i}"} for i in range(65)],
        "disabled_locally": [],
        "local_not_active": [{"id": "S9", "sonar_severity": "info", "type": "SMELL", "name": "n"}],
    }],
})


class DriftMarkdownTests(unittest.TestCase):
    def test_full_render(self):
        md = brs._drift_markdown(1, DRIFT_JSON)
        self.assertIn("Profile: ZhEaIsNsAaBn Way", md)
        self.assertIn("Material severity mismatches", md)
        self.assertIn("and 5 more", md)
        self.assertIn("Full JSON", md)

    def test_bad_json_returns_none(self):
        self.assertIsNone(brs._drift_markdown(1, "not json"))

    def test_empty_profiles(self):
        md = brs._drift_markdown(0, json.dumps({"profiles": []}))
        self.assertIn("Full JSON", md)


class MetricsMarkdownTests(unittest.TestCase):
    def test_no_reports_dir(self):
        with mock.patch.object(brs, "ROOT", pathlib.Path(tempfile.mkdtemp())):
            self.assertIsNone(brs._metrics_markdown(0, "projects=1"))

    def test_latest_report_used(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "tools" / "reports").mkdir(parents=True)
            (root / "tools" / "reports" / "2026-12-01.md").write_text("old", encoding="utf-8")
            (root / "tools" / "reports" / "2026-12-03.md").write_text("new body", encoding="utf-8")
            with mock.patch.object(brs, "ROOT", root):
                md = brs._metrics_markdown(0, "projects=3\nprevious_snapshot=2026-11-01\nnoise")
        self.assertIn("new body", md)
        self.assertIn("projects=3", md)


class CodeqlLoadTests(unittest.TestCase):
    def test_missing_sarif(self):
        with mock.patch.object(brs, "ROOT", pathlib.Path(tempfile.mkdtemp())):
            self.assertIsNone(brs._load_codeql())

    def test_bad_sarif(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "artifacts").mkdir()
            (root / "artifacts" / "codeql.sarif").write_text("nope", encoding="utf-8")
            with mock.patch.object(brs, "ROOT", root):
                self.assertIsNone(brs._load_codeql())


class SonarSecurityTests(unittest.TestCase):
    def test_no_token(self):
        self.assertIsNone(brs._fetch_sonar_security(""))

    def test_no_key(self):
        with mock.patch.dict(os.environ, {"SONAR_PROJECT_KEY": ""}, clear=False):
            self.assertIsNone(brs._fetch_sonar_security("tok"))

    def test_measures_parsed(self):
        payload = {"component": {"measures": [
            {"metric": "vulnerabilities", "value": "0"},
            {"metric": "security_hotspots", "value": "2"},
            {"metric": "security_rating", "value": "1.0"}]}}
        with mock.patch.dict(os.environ, {"SONAR_PROJECT_KEY": "K"}, clear=False), \
             mock.patch.object(brs, "open_https", return_value=FakeResp(payload)):
            out = brs._fetch_sonar_security("tok")
        self.assertEqual(out["security_hotspots"], "2")

    def test_fetch_failure(self):
        with mock.patch.dict(os.environ, {"SONAR_PROJECT_KEY": "K"}, clear=False), \
             mock.patch.object(brs, "open_https", side_effect=OSError("down")):
            self.assertIsNone(brs._fetch_sonar_security("tok"))


class CollectReportsTests(unittest.TestCase):
    def _runner(self, drift_out=DRIFT_JSON):
        def run(cmd, cwd=None):
            joined = " ".join(cmd)
            if "check_sonar_drift" in joined:
                return 0, drift_out
            if "mine_sonar_metrics" in joined:
                return 0, "projects=1"
            return 0, "ok"
        return run

    def test_collect_with_token(self):
        with mock.patch.object(brs, "_fetch_sonar_security", return_value=None), \
             mock.patch.object(brs, "_load_codeql", return_value=None):
            reports = brs.collect_reports(runner=self._runner(), sonar_token="tok")
        slugs = [r["slug"] for r in reports]
        self.assertEqual(slugs, ["unit-tests", "starters", "health", "drift", "metrics",
                                 "characters", "ci-config", "security", "skillspector"])
        drift = next(r for r in reports if r["slug"] == "drift")
        self.assertIn("Profile:", drift["md"])

    def test_collect_without_token_skips(self):
        with mock.patch.object(brs, "_fetch_sonar_security", return_value=None), \
             mock.patch.object(brs, "_load_codeql", return_value=None):
            reports = brs.collect_reports(runner=self._runner(), sonar_token="")
        drift = next(r for r in reports if r["slug"] == "drift")
        self.assertEqual(drift["status"], "skip")

    def test_security_report_fails_on_codeql_errors(self):
        codeql = {"total": 1, "by_level": {"error": 1}, "results": []}
        with mock.patch.object(brs, "_load_codeql", return_value=codeql), \
             mock.patch.object(brs, "_fetch_sonar_security", return_value=None):
            rep = brs._security_report([], "tok")
        self.assertEqual(rep["status"], "fail")

    def test_health_line(self):
        self.assertIsNone(brs._health_line([]))
        line = brs._health_line([{"slug": "health", "status": "pass"}])
        self.assertIn("**pass**", line)

    def test_coverage_percent_known(self):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "cov.json"
            self.assertFalse(brs.coverage_percent_known(p))
            p.write_text(json.dumps({"totals": {"percent_covered": 88.5}}), encoding="utf-8")
            self.assertTrue(brs.coverage_percent_known(p))
            p.write_text("bad", encoding="utf-8")
            self.assertFalse(brs.coverage_percent_known(p))

    def test_main_writes_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "docs").mkdir()
            (root / "docs" / "style-guide.md").write_text("- **ST-FMT-03 [DEFAULT]** x\n", encoding="utf-8")
            (root / "VERSION").write_text("2.1.0\n", encoding="utf-8")
            reports = [{"slug": "health", "title": "Health", "status": "fail", "code": 1, "output": "bad"}]
            real_write = brs.write_outputs
            with mock.patch.object(brs, "ROOT", root), \
                 mock.patch.object(brs, "COVERAGE_SUMMARY", root / "none.json"), \
                 mock.patch.object(brs, "collect_reports", return_value=reports), \
                 mock.patch.object(brs, "write_outputs", lambda m, r: real_write(m, r, out_dir=root / "out")):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    self.assertEqual(brs.main(), 0)
            self.assertIn("failing reports: health", buf.getvalue())
            manifest = json.loads((root / "out" / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["project"]["status"], "failed")


class PrCommentTests(unittest.TestCase):
    def test_sonar_scope(self):
        self.assertEqual(pr_comment._sonar_scope({"SONAR_PR": "26"}), "pullRequest=26")
        self.assertEqual(pr_comment._sonar_scope({"SONAR_BRANCH": "UAT"}), "branch=UAT")
        self.assertEqual(pr_comment._sonar_scope({}), "branch=Dev")

    def test_measures_by_metric(self):
        self.assertIsNone(pr_comment._measures_by_metric({}))
        data = {"component": {"measures": [{"metric": "bugs", "value": "0"}]}}
        self.assertEqual(pr_comment._measures_by_metric(data), {"bugs": "0"})

    def test_sonar_measures_paths(self):
        self.assertIsNone(pr_comment._sonar_measures({}))
        env = {"SONAR_TOKEN": "t", "SONAR_HOST_URL": "https://sonar.test", "SONAR_PROJECT_KEY": "K"}
        payload = {"component": {"measures": [{"metric": "alert_status", "value": "OK"}]}}
        with mock.patch.object(pr_comment, "open_https", return_value=FakeResp(payload)):
            self.assertEqual(pr_comment._sonar_measures(env), {"alert_status": "OK"})
        with mock.patch.object(pr_comment, "open_https", side_effect=OSError("down")):
            self.assertIsNone(pr_comment._sonar_measures(env))

    def test_codeql_summary_missing(self):
        with mock.patch.object(pr_comment, "SARIF", pathlib.Path(tempfile.mkdtemp()) / "no.sarif"):
            self.assertIsNone(pr_comment._codeql_summary())

    def test_upsert_creates_then_updates(self):
        calls = []

        class Done:
            def __init__(self, stdout=""):
                self.stdout = stdout

        def runner_create(cmd, **kw):
            calls.append(cmd)
            if "--paginate" in cmd:
                return Done('{"id": 1, "body": "unrelated"}\nnot-json\n')
            return Done()

        self.assertEqual(pr_comment.upsert_comment("o/r", 5, "body", runner=runner_create), "created")
        self.assertTrue(any("POST" in c for c in calls))

        def runner_update(cmd, **kw):
            calls.append(cmd)
            if "--paginate" in cmd:
                return Done(json.dumps({"id": 42, "body": pr_comment.MARKER + " old"}) + "\n")
            return Done()

        self.assertEqual(pr_comment.upsert_comment("o/r", 5, "body", runner=runner_update), "updated")
        self.assertTrue(any("PATCH" in c for c in calls))

    def test_main_dry_run_and_missing_manifest(self):
        with mock.patch.object(pr_comment, "MANIFEST", pathlib.Path(tempfile.mkdtemp()) / "no.json"), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(pr_comment.main(["--repo", "o/r", "--pr", "1"]), 2)
        with tempfile.TemporaryDirectory() as td:
            manifest = pathlib.Path(td) / "manifest.json"
            manifest.write_text(json.dumps({"project": {"name": "P", "status": "passed", "commit": "abc", "version": "1.0"},
                                            "reports": []}), encoding="utf-8")
            with mock.patch.object(pr_comment, "MANIFEST", manifest), \
                 mock.patch.object(pr_comment, "_sonar_measures", return_value=None), \
                 mock.patch.object(pr_comment, "_codeql_summary", return_value=None):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    self.assertEqual(pr_comment.main(["--repo", "o/r", "--pr", "1", "--dry-run"]), 0)
                self.assertIn(pr_comment.MARKER, buf.getvalue())


@unittest.skipUnless(importlib.util.find_spec("reportlab"), "reportlab not installed in this step")
class ReportPdfTests(unittest.TestCase):
    MANIFEST = {"project": {"name": "ZhEaIsNsAaBn.SlopThreshold", "version": "2.1.0",
                            "branch": "Dev", "commit": "abc123def456", "status": "passed"},
                "reports": [{"title": "Health", "status": "pass", "summary": "exit code 0"}],
                "coverage": {"percent": 87.5, "threshold": 80}}

    def test_render_pdf(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td) / "r.pdf"
            report_pdf.render_pdf(self.MANIFEST, "# Security\n\nAll **good** & fine.\n| table row |\n", out)
            self.assertTrue(out.read_bytes().startswith(b"%PDF"))

    def test_render_pdf_no_coverage_no_security(self):
        manifest = {"project": {"name": "P"}, "reports": [], "coverage": {}}
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td) / "r.pdf"
            report_pdf.render_pdf(manifest, "", out)
            self.assertTrue(out.is_file())

    def test_main(self):
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as td:
            os.chdir(td)
            try:
                pathlib.Path("manifest.json").write_text(json.dumps(self.MANIFEST), encoding="utf-8")
                pathlib.Path("security.md").write_text("# Security\n\nok\n", encoding="utf-8")
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    code = report_pdf.main(["--manifest", "manifest.json", "--security-md", "security.md",
                                            "--out", "out/r.pdf"])
                self.assertEqual(code, 0)
                self.assertTrue(pathlib.Path("out/r.pdf").is_file())
            finally:
                os.chdir(cwd)


class CodeqlReportEdgeTests(unittest.TestCase):
    def test_result_without_location(self):
        self.assertEqual(codeql_report._result_location({}), "")
        self.assertEqual(codeql_report._result_location(
            {"locations": [{"physicalLocation": {"artifactLocation": {"uri": "a.py"}}}]}), "a.py")

    def test_level_fallback_to_rule_default(self):
        rules = {"r1": {"defaultConfiguration": {"level": "error"}}}
        self.assertEqual(codeql_report._result_level({}, "r1", rules), "error")
        self.assertEqual(codeql_report._result_level({}, "nope", rules), "warning")

    def test_table_truncates_at_100(self):
        codeql = {"total": 150, "by_level": {"warning": 150},
                  "results": [{"level": "warning", "rule": "r", "location": "a.py:1", "message": "m|x"}] * 150}
        lines = codeql_report._codeql_table_lines(codeql)
        self.assertTrue(any("Showing 100 of 150" in ln for ln in lines))

    def test_sections(self):
        self.assertIn("Not run", "\n".join(codeql_report._codeql_section(None)))
        empty = {"total": 0, "by_level": {}, "results": []}
        self.assertIn("No CodeQL findings.", "\n".join(codeql_report._codeql_section(empty)))
        self.assertIn("Not run", "\n".join(codeql_report._sonar_section(None)))
        sonar = {"vulnerabilities": "0", "security_hotspots": "1", "security_rating": "1.0"}
        self.assertIn("Vulnerabilities: **0**", "\n".join(codeql_report._sonar_section(sonar)))


if __name__ == "__main__":
    unittest.main()
