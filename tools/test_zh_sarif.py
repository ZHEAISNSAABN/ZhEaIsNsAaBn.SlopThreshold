"""SARIF emitter + pre-commit manifest + distribution drift (gap A)."""
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh

ROOT = pathlib.Path(__file__).resolve().parent.parent


class SarifTests(unittest.TestCase):
    def test_document_shape_and_levels(self):
        doc = zh.sarif_document([
            zh.result("chars", "fail",
                      "ERROR typographic (ST-FMT-13): 1\n"
                      "  src/App.cs:12 bad dash"),
            zh.result("lint", "warn", "no linter configured"),
            zh.result("git", "pass", "clean"),
            zh.result("drift", "skip", "not checked"),
        ])
        self.assertEqual(doc["version"], "2.1.0")
        run = doc["runs"][0]
        self.assertEqual(run["tool"]["driver"]["name"], "SlopThreshold")
        results = run["results"]
        self.assertEqual(len(results), 3)
        self.assertEqual(results[0]["ruleId"], "ST-FMT-13")
        self.assertEqual(results[0]["level"], "error")
        loc = results[1]["locations"][0]["physicalLocation"]
        self.assertEqual(loc["artifactLocation"]["uri"], "src/App.cs")
        self.assertEqual(loc["region"]["startLine"], 12)
        self.assertEqual(results[2]["ruleId"], "zh/lint")
        self.assertEqual(results[2]["level"], "warning")
        rule_ids = {r["id"] for r in run["tool"]["driver"]["rules"]}
        self.assertEqual(rule_ids, {"ST-FMT-13", "zh/lint"})

    def test_empty_when_all_pass(self):
        doc = zh.sarif_document([zh.result("git", "pass", "clean")])
        self.assertEqual(doc["runs"][0]["results"], [])
        self.assertEqual(doc["runs"][0]["tool"]["driver"]["rules"], [])

    def test_write_sarif_round_trip(self):
        with tempfile.TemporaryDirectory(dir=".") as tmp:
            path = pathlib.Path(tmp) / "out.sarif"
            self.assertTrue(zh._write_sarif(
                [zh.result("ci", "fail", "inline token (ST-SEC-15)")],
                str(path)))
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                doc["runs"][0]["results"][0]["ruleId"], "ST-SEC-15")

    def test_write_sarif_refuses_escape(self):
        self.assertFalse(zh._write_sarif(
            [zh.result("ci", "fail", "x")], "../escape.sarif"))

    def test_parser_accepts_sarif(self):
        args = zh._build_parser().parse_args(
            ["check", "--sarif", "zh.sarif"])
        self.assertEqual(args.sarif, "zh.sarif")


class DistributionTests(unittest.TestCase):
    def test_pre_commit_manifest(self):
        text = (ROOT / ".pre-commit-hooks.yaml").read_text(
            encoding="utf-8")
        for hook_id in ("zh-check", "zh-chars", "zh-msg"):
            self.assertIn(f"id: {hook_id}", text)
        self.assertIn("language: system", text)

    def test_pypi_readme_rule_count_current(self):
        text = (ROOT / "pypi" / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("296-rule", text)
        self.assertIn("332-rule", text)

    def test_changelog_and_deprecation_exist(self):
        self.assertIn("2.6.1", (ROOT / "CHANGELOG.md").read_text(
            encoding="utf-8"))
        policy = (ROOT / "docs" / "deprecation.md").read_text(
            encoding="utf-8")
        self.assertIn("rule ID", policy)


if __name__ == "__main__":
    unittest.main()
