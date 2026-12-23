"""Gap slice O: final closure - JUnit report output, the
Azure/GitLab report-format position, and the docs-drift pin fix.

Unittest style: the CI tool unit-test step runs unittest
without pytest. assertEqual(actual, expected) throughout.
"""

import contextlib
import io
import os
import pathlib
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh

ROOT = pathlib.Path(__file__).resolve().parent.parent

def _parse(doc):
    # S314: parses zh's own generated JUnit XML, not untrusted
    # input.
    return ET.fromstring(doc)  # noqa: S314


RESULTS = [
    zh.result("chars", "fail",
              "ERROR typographic (ST-FMT-13): 1\n"
              "  src/App.cs:12 bad <dash> & quote"),
    zh.result("lint", "warn", "no linter configured"),
    zh.result("git", "pass", "clean"),
    zh.result("drift", "skip", "not checked"),
]


class JunitDocumentTests(unittest.TestCase):
    def test_counts_mirror_the_verdict(self):
        root = _parse(zh.junit_document(RESULTS))
        self.assertEqual(root.tag, "testsuites")
        self.assertEqual(root.get("tests"), "4")
        self.assertEqual(root.get("failures"), "1")
        self.assertEqual(root.get("errors"), "0")
        self.assertEqual(root.get("skipped"), "1")
        suite = root.find("testsuite")
        self.assertEqual(suite.get("name"), "SlopThreshold")
        self.assertEqual(suite.get("tests"), "4")

    def test_failure_skip_and_warn_mapping(self):
        root = _parse(zh.junit_document(RESULTS))
        cases = {c.get("name"): c
                 for c in root.iter("testcase")}
        self.assertEqual(sorted(cases),
                         ["chars", "drift", "git", "lint"])
        self.assertEqual(cases["chars"].get("classname"),
                         "zh.chars")
        failure = cases["chars"].find("failure")
        self.assertEqual(failure.get("type"), "zh-fail")
        self.assertIn("ST-FMT-13", failure.get("message"))
        self.assertIn("src/App.cs:12", failure.text)
        self.assertEqual(
            cases["drift"].find("skipped").get("message"),
            "not checked")
        # JUnit has no warning state: warn is not a failure, its
        # detail rides in system-out (SARIF keeps the level).
        self.assertIsNone(cases["lint"].find("failure"))
        self.assertEqual(cases["lint"].find("system-out").text,
                         "WARN no linter configured")
        self.assertIsNone(cases["git"].find("failure"))
        self.assertEqual(cases["git"].find("system-out").text,
                         "clean")

    def test_escaping_and_control_characters(self):
        doc = zh.junit_document([
            zh.result("ci", "fail", "a < b & c\x00\x07 done")])
        root = _parse(doc)
        text = root.find(".//failure").text
        self.assertEqual(text, "a < b & c done")
        self.assertIn("&lt;", doc)
        self.assertIn("&amp;", doc)

    def test_empty_results(self):
        root = _parse(zh.junit_document([]))
        self.assertEqual(root.get("tests"), "0")
        self.assertEqual(root.get("failures"), "0")
        self.assertEqual(list(root.iter("testcase")), [])


class JunitWriteTests(unittest.TestCase):
    def setUp(self):
        self.cwd = os.getcwd()
        self.tmp = tempfile.TemporaryDirectory()
        os.chdir(self.tmp.name)

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def test_write_creates_parent_dirs(self):
        self.assertEqual(
            zh._write_junit(RESULTS, "reports/zh-junit.xml"),
            True)
        path = pathlib.Path("reports/zh-junit.xml")
        root = _parse(path.read_text(encoding="utf-8"))
        self.assertEqual(root.get("failures"), "1")

    def test_write_refuses_escape(self):
        self.assertEqual(
            zh._write_junit(RESULTS, "../escape.xml"), False)
        self.assertEqual(
            pathlib.Path("../escape.xml").exists(), False)

    def test_parser_and_emit(self):
        args = zh._build_parser().parse_args(
            ["check", "--junit", "zh-junit.xml",
             "--sarif", "zh.sarif"])
        self.assertEqual(args.junit, "zh-junit.xml")
        self.assertEqual(args.sarif, "zh.sarif")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = zh.emit(RESULTS, False, record=False,
                           junit_path="zh-junit.xml")
        self.assertEqual(code, 1)
        root = _parse(pathlib.Path(
            "zh-junit.xml").read_text(encoding="utf-8"))
        self.assertEqual(root.get("tests"), "4")


class ClosureDocsTests(unittest.TestCase):
    def test_install_beta_pin_matches_version(self):
        # The docs-drift gate (ST-GATE-08) requires every
        # slopthreshold==X.Y.Z pin in docs to equal VERSION;
        # the beta example once pinned an older base version.
        version = (ROOT / "VERSION").read_text(
            encoding="utf-8").strip()
        text = (ROOT / "docs" / "install.md").read_text(
            encoding="utf-8")
        pins = re.findall(r"slopthreshold==(\d+\.\d+\.\d+)",
                          text)
        self.assertEqual(pins, [version])

    def test_gap_closure_maps_every_slice(self):
        text = (ROOT / "docs" / "gap-closure.md").read_text(
            encoding="utf-8")
        for letter in "ABCDEFGHIJKLMNO":
            self.assertIn(f"slice {letter}", text)
        for pr in range(174, 189):
            self.assertIn(f"#{pr}", text)
        toc = (ROOT / "docs" / "toc.yml").read_text(
            encoding="utf-8")
        self.assertIn("gap-closure.md", toc)


if __name__ == "__main__":
    unittest.main()
