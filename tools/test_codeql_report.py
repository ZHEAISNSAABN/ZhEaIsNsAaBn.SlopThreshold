import json
import pathlib
import tempfile
import unittest

import codeql_report

SARIF = {
    "version": "2.1.0",
    "runs": [{
        "tool": {"driver": {"name": "CodeQL", "rules": [
            {"id": "cs/sql-injection", "defaultConfiguration": {"level": "error"}},
            {"id": "cs/log-forging", "defaultConfiguration": {"level": "warning"}},
        ]}},
        "results": [
            {"ruleId": "cs/sql-injection",
             "message": {"text": "SQL query built from user input"},
             "locations": [{"physicalLocation": {
                 "artifactLocation": {"uri": "src/Repo.cs"},
                 "region": {"startLine": 42}}}]},
            {"ruleId": "cs/log-forging", "level": "note",
             "message": {"text": "Log entry from user input"},
             "locations": [{"physicalLocation": {
                 "artifactLocation": {"uri": "src/Log.cs"},
                 "region": {"startLine": 7}}}]},
        ],
    }],
}


class TestParseSarif(unittest.TestCase):
    def _write(self, data):
        with tempfile.NamedTemporaryFile("w", suffix=".sarif", delete=False) as f:
            json.dump(data, f)
            return f.name

    def test_counts_and_default_level(self):
        s = codeql_report.parse_sarif(self._write(SARIF))
        self.assertEqual(s["total"], 2)
        self.assertEqual(s["by_level"], {"error": 1, "note": 1})
        self.assertEqual(s["results"][0]["rule"], "cs/sql-injection")
        self.assertEqual(s["results"][0]["location"], "src/Repo.cs:42")

    def test_empty_runs(self):
        s = codeql_report.parse_sarif(self._write({"runs": []}))
        self.assertEqual(s["total"], 0)

    def test_security_markdown_honest_not_run(self):
        md = codeql_report.security_markdown()
        self.assertIn("Not run for this build", md)
        self.assertIn("ST-SEC-16", md)

    def test_security_markdown_table(self):
        s = codeql_report.parse_sarif(self._write(SARIF))
        md = codeql_report.security_markdown(codeql=s)
        self.assertIn("| error | cs/sql-injection | src/Repo.cs:42 |", md)


if __name__ == "__main__":
    unittest.main()
