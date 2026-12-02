import json
import pathlib
import tempfile
import unittest

from build_reports_site import build_manifest, collect_reports, write_outputs


def _report(slug, status, code=0, output="ok"):
    return {"slug": slug, "title": slug.replace("-", " ").title(),
            "status": status, "code": code, "output": output}


class TestManifest(unittest.TestCase):
    def _manifest(self, reports, coverage_known=True):
        return build_manifest(reports, version="1.5.0", branch="Dev",
                              commit="abc123", rules_count=258,
                              coverage_known=coverage_known)

    def test_shape_passing(self):
        m = self._manifest([_report("unit-tests", "pass"), _report("health", "pass")])
        self.assertEqual(m["project"]["name"], "ZhEaIsNsAaBn.SlopThreshold")
        self.assertEqual(m["project"]["slug"], "slopthreshold")
        self.assertEqual(m["project"]["version"], "1.5.0")
        self.assertEqual(m["project"]["branch"], "Dev")
        self.assertEqual(m["project"]["status"], "passed")
        self.assertTrue(m["project"]["repoUrl"].startswith("https://github.com/"))
        # The publisher parses the percent from --coverage-file, so the
        # manifest carries the threshold and href only.
        self.assertEqual(m["coverage"], {"threshold": 80, "href": "coverage/"})
        self.assertNotIn("percent", m["coverage"])
        for r in m["reports"]:
            self.assertIn(r["status"], ("pass", "fail", "skip", "info"))
            self.assertEqual(r["textFile"], r["slug"] + ".txt")
            self.assertTrue(r["title"])
            self.assertTrue(r["summary"])
        badges = {b["slug"]: b for b in m["badges"]}
        self.assertEqual(badges["rules"]["message"], "258 rules")
        self.assertEqual(badges["rules"]["status"], "info")
        self.assertEqual(badges["version"]["message"], "v1.5.0")
        self.assertEqual(badges["health"]["message"], "passing")
        self.assertEqual(badges["health"]["status"], "pass")
        # Gate, Sonar and (when known) coverage badges are publisher-owned.
        self.assertNotIn("gate", badges)
        self.assertNotIn("sonar", badges)
        self.assertNotIn("coverage", badges)

    def test_failure_sets_project_status_and_health_badge(self):
        m = self._manifest([_report("unit-tests", "pass"),
                            _report("health", "fail", code=1)])
        self.assertEqual(m["project"]["status"], "failed")
        badges = {b["slug"]: b for b in m["badges"]}
        self.assertEqual(badges["health"]["message"], "failing")
        self.assertEqual(badges["health"]["status"], "fail")
        self.assertEqual(m["reports"][1]["summary"], "exit code 1")

    def test_skip_summary_and_coverage_fallback_badge(self):
        m = self._manifest(
            [_report("drift", "skip", output="SONAR_TOKEN not configured for this run.")],
            coverage_known=False)
        # Skips do not fail the gate.
        self.assertEqual(m["project"]["status"], "passed")
        self.assertIn("SONAR_TOKEN", m["reports"][0]["summary"])
        badges = {b["slug"]: b for b in m["badges"]}
        self.assertEqual(badges["coverage"]["message"], "not run")
        self.assertEqual(badges["coverage"]["status"], "skip")

    def test_write_outputs(self):
        reports = [_report("unit-tests", "pass", output="all green")]
        m = self._manifest(reports)
        with tempfile.TemporaryDirectory() as tmp:
            path = write_outputs(m, reports, out_dir=pathlib.Path(tmp))
            loaded = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["project"]["slug"], "slopthreshold")
            self.assertEqual(loaded["reports"][0]["textFile"], "unit-tests.txt")
            text = (pathlib.Path(tmp) / "unit-tests.txt").read_text(encoding="utf-8")
            self.assertIn("all green", text)
            self.assertIn("exit 0", text)

    def test_collect_reports_stubbed(self):
        def fake(cmd, cwd=None):
            return 0, "ok"

        reports = collect_reports(runner=fake, sonar_token="")
        self.assertEqual([r["slug"] for r in reports],
                         ["unit-tests", "starters", "health", "drift",
                          "metrics", "characters", "ci-config", "security"])
        self.assertEqual(reports[3]["status"], "skip")
        self.assertEqual(reports[4]["status"], "skip")
        self.assertTrue(all(r["status"] in ("pass", "skip") for r in reports))

    def test_collect_reports_stubbed_failure(self):
        def fake(cmd, cwd=None):
            if "check_package_health.py" in " ".join(cmd):
                return 1, "health gate failed"
            return 0, "ok"

        reports = collect_reports(runner=fake, sonar_token="token")
        by_slug = {r["slug"]: r for r in reports}
        self.assertEqual(by_slug["health"]["status"], "fail")
        self.assertEqual(by_slug["drift"]["status"], "pass")
        m = self._manifest(reports)
        self.assertEqual(m["project"]["status"], "failed")


if __name__ == "__main__":
    unittest.main()
