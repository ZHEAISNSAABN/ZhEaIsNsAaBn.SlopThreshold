"""Branch coverage for validate_guide_tags: statuses, comments, globs,
adoption/decision checks, tag-kind errors, CLI. Unittest style."""

import contextlib
import datetime
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import validate_guide_tags as v  # noqa: E402

TODAY = datetime.date(2026, 12, 2)
GEN = """# Generalized Style Guide v2.1

**Version:** 2.1 (2026-12-02).

- **ST-FMT-03 [DEFAULT]** usings region
- **ST-SEC-04 [REQUIRED]** server-side authorization
- **ST-ERR-03 [REQUIRED]** never swallow
| PDF | `ZhEaIsNsAaBn.PrintPDF` | AddPrintPdf() | Available |
| PDF again | `ZhEaIsNsAaBn.PrintPDF` | duplicate row | Held |
| Runtime | `@zheaisnsaabn/page-runtime` | web | Planned |
| No status | `ZhEaIsNsAaBn.Sql` | data | soon |
A line mentioning `ZhEaIsNsAaBn.Sql` without a table.
"""
RULES, PACKAGES = v.parse_generalized(GEN)
STATUSES = v.parse_package_statuses(GEN)


def guide(body, adoption="This project adopts the Generalized Style Guide v2.1."):
    return f"# P\n\n{adoption}\n\n## Generalized guide overrides\n\n{body}\n"


def run(body, **kw):
    kw.setdefault("generalized_version", "2.1")
    kw.setdefault("package_statuses", STATUSES)
    return v.validate(guide(body), RULES, PACKAGES, TODAY, **kw)


def levels(findings):
    return [(lvl, msg) for lvl, _, msg in findings]


class StatusTests(unittest.TestCase):
    def test_most_restrictive_wins(self):
        self.assertEqual(STATUSES["ZhEaIsNsAaBn.PrintPDF"], "Held")
        self.assertEqual(STATUSES["@zheaisnsaabn/page-runtime"], "Planned")
        self.assertNotIn("ZhEaIsNsAaBn.Sql", STATUSES)

    def test_row_status_edges(self):
        self.assertIsNone(v._row_status("no pipes here"))
        self.assertIsNone(v._row_status("| a | b |"))
        self.assertEqual(v._row_status("| a | Available now |"), "Available")


class StripTests(unittest.TestCase):
    def test_comments_and_fences_blanked(self):
        text = "keep\n<!-- hidden\nstill hidden --> tail\n```\ncode\n```\nafter"
        out = v.strip_ignored(text)
        self.assertEqual(out[0], "keep")
        self.assertNotIn("hidden", out[1] + out[2])
        self.assertIn("tail", out[2])
        self.assertEqual(out[4], "")
        self.assertEqual(out[6], "after")

    def test_inline_comment(self):
        out = v.strip_ignored("a <!-- x --> b")
        self.assertEqual(out[0].replace(" ", ""), "ab")


class GlobTests(unittest.TestCase):
    def test_double_star_forms(self):
        self.assertTrue(v.scope_matches("**/Program.cs", ["src/App/Program.cs"]))
        self.assertTrue(v.scope_matches("**/Program.cs", ["Program.cs"]))
        self.assertTrue(v.scope_matches("src/**", ["src/a/b.cs"]))
        self.assertTrue(v.scope_matches("src/**", ["src"]))
        self.assertTrue(v.scope_matches("a/**/b.cs", ["a/x/y/b.cs"]))

    def test_single_tokens(self):
        self.assertTrue(v.scope_matches("src/*.cs", ["src/a.cs"]))
        self.assertFalse(v.scope_matches("src/*.cs", ["src/x/a.cs"]))
        self.assertTrue(v.scope_matches("src/?.cs", ["src/a.cs"]))
        self.assertTrue(v.scope_matches("src/[a-c].cs", ["src/b.cs"]))
        self.assertTrue(v.scope_matches("src/[!a].cs", ["src/b.cs"]))
        self.assertFalse(v.scope_matches("src/[!a].cs", ["src/a.cs"]))
        self.assertTrue(v.scope_matches("src/[]a].cs", ["src/].cs"]))

    def test_unterminated_class_is_literal(self):
        self.assertTrue(v.scope_matches("src/[abc", ["src/[abc"]))

    def test_literal_prefix_and_normalization(self):
        self.assertTrue(v.scope_matches("src", ["src/a.cs"]))
        self.assertTrue(v.scope_matches("./src", ["src/a.cs"]))
        self.assertTrue(v.scope_matches("/src", ["src/a.cs"]))
        self.assertTrue(v.scope_matches("src\\a.cs", ["src/a.cs"]))
        self.assertFalse(v.scope_matches("src", ["other/a.cs"]))

    def test_invalid_range_is_literal_not_crash(self):
        # The old regex translator raised re.error on [z-a]; the DP
        # matcher reads a reversed range as literal characters.
        self.assertTrue(v.scope_matches("src/[z-a].cs", ["src/z.cs"]))
        self.assertTrue(v.scope_matches("src/[z-a].cs", ["src/-.cs"]))
        self.assertFalse(v.scope_matches("src/[z-a].cs", ["src/m.cs"]))

    def test_adversarial_pattern_stays_fast(self):
        pattern = "**/**/**/a*a*a*a*a*b"
        path = "x/" * 60 + "a" * 120
        self.assertFalse(v.scope_matches(pattern, [path]))
        self.assertTrue(v.scope_matches(pattern, [path + "b"]))

    def test_double_star_mid_pattern(self):
        self.assertTrue(v.scope_matches("a**b", ["axxb"]))
        self.assertTrue(v.scope_matches("a**b", ["a/x/b"]))
        self.assertTrue(v.scope_matches("a/**/b", ["a/b"]))
        self.assertFalse(v.scope_matches("a/**/b", ["ab"]))


class TagLineParserTests(unittest.TestCase):
    def test_valid_forms(self):
        self.assertEqual(
            v.parse_tag_line("- OVERRIDE ST-PAT-09: max 60 - reason"),
            ("OVERRIDE", "ST-PAT-09", "max 60 - reason"))
        self.assertEqual(
            v.parse_tag_line("  * BYPASS-LIB ZhEaIsNsAaBn.Sql: hand-rolled"),
            ("BYPASS-LIB", "ZhEaIsNsAaBn.Sql", "hand-rolled"))
        self.assertEqual(
            v.parse_tag_line("- BYPASS ST-SEC-16:reason"),
            ("BYPASS", "ST-SEC-16", "reason"))

    def test_last_colon_wins(self):
        self.assertEqual(
            v.parse_tag_line("- OVERRIDE ST-X-01: a:b:c"),
            ("OVERRIDE", "ST-X-01", "a:b:c"))

    def test_rejected_forms(self):
        self.assertIsNone(v.parse_tag_line("-OVERRIDE ST-X-01: no space"))
        self.assertIsNone(v.parse_tag_line("- OVERRIDE ST-X-01 : space before colon"))
        self.assertIsNone(v.parse_tag_line("- BYPASSX ST-X-01: bad kind"))
        self.assertIsNone(v.parse_tag_line("- OVERRIDE : empty target"))
        self.assertIsNone(v.parse_tag_line("text - OVERRIDE ST-X-01: not a bullet"))
        self.assertIsNone(v.parse_tag_line("- override ST-X-01: lowercase"))
        self.assertIsNone(v.parse_tag_line("- BYPASS " + "x" * 5000))


    def test_collect_repo_files_skips_git(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / ".git").mkdir()
            (root / ".git" / "config").write_text("x", encoding="utf-8")
            (root / "a.txt").write_text("x", encoding="utf-8")
            self.assertEqual(v.collect_repo_files(root), ["a.txt"])


class AdoptionDecisionTests(unittest.TestCase):
    def test_missing_adoption(self):
        f = v.validate("# P\n\n## Generalized guide overrides\n", RULES, PACKAGES, TODAY, generalized_version="2.1")
        self.assertTrue(any("missing adoption" in m for _, m in levels(f)))

    def test_adoption_without_version(self):
        text = guide("", adoption="This project adopts the Generalized Style Guide.")
        f = v.validate(text, RULES, PACKAGES, TODAY, generalized_version="2.1")
        self.assertTrue(any("without a" in m and "version" in m for _, m in levels(f)))

    def test_stale_adoption_warns(self):
        f = v.validate(guide("", adoption="This project adopts the Generalized Style Guide v1.0."),
                       RULES, PACKAGES, TODAY, generalized_version="2.1")
        self.assertTrue(any(lvl == "WARN" and "stale adoption" in m for lvl, m in levels(f)))

    def test_unparsed_generalized_version_info(self):
        f = v.validate(guide(""), RULES, PACKAGES, TODAY, generalized_version=None)
        self.assertTrue(any(lvl == "INFO" for lvl, _ in levels(f)))

    def test_decision_lines(self):
        cases = [
            ("decision: keep rxjs", "needs review date"),
            ("decision: keep rxjs, review: 2026-13-40", "not a real date"),
            ("decision: keep rxjs, review: 2026-01-01", "expired"),
            ("decision: keep rxjs, review: 2027-12-01", "more than 6 months"),
        ]
        for line, fragment in cases:
            f = run(line)
            self.assertTrue(any(fragment in m for _, m in levels(f)), line)
        self.assertEqual(run("decision: keep rxjs, review: 2027-03-01"), [])


class TagKindTests(unittest.TestCase):
    def test_override_unknown_and_required(self):
        f = run("- OVERRIDE ST-XXX-99: x -- y")
        self.assertTrue(any("unknown rule" in m for _, m in levels(f)))
        f = run("- OVERRIDE ST-SEC-04: x -- y")
        self.assertTrue(any("rule is REQUIRED" in m for _, m in levels(f)))

    def test_override_needs_replacement_and_reason(self):
        f = run("- OVERRIDE ST-FMT-03: just words")
        self.assertTrue(any("needs '<replacement>" in m for _, m in levels(f)))

    def test_bypass_unknown_and_default(self):
        f = run("- BYPASS ST-XXX-99: r -- approved: A, review: 2027-01-01")
        self.assertTrue(any("unknown rule" in m for _, m in levels(f)))
        f = run("- BYPASS ST-FMT-03: r -- approved: A, review: 2027-01-01")
        self.assertTrue(any("rule is DEFAULT" in m for _, m in levels(f)))

    def test_bypass_missing_parts(self):
        f = run("- BYPASS ST-ERR-03:")
        msgs = [m for _, m in levels(f)]
        self.assertTrue(any("missing reason" in m for m in msgs))
        self.assertTrue(any("missing 'approved:" in m for m in msgs))
        self.assertTrue(any("missing 'review:" in m for m in msgs))

    def test_bypass_review_variants(self):
        f = run("- BYPASS ST-ERR-03: r -- approved: A, review: 2026-02-30")
        self.assertTrue(any("not a real date" in m for _, m in levels(f)))
        f = run("- BYPASS ST-ERR-03: r -- approved: A, review: 2026-01-01")
        self.assertTrue(any("expired" in m for _, m in levels(f)))
        f = run("- BYPASS ST-ERR-03: r -- approved: A, review: 2028-06-01")
        self.assertTrue(any("more than 12 months" in m for _, m in levels(f)))

    def test_security_bypass_info(self):
        f = run("- BYPASS ST-SEC-04: r -- approved: A, review: 2027-01-01")
        self.assertTrue(any(lvl == "INFO" and "security rule bypassed" in m for lvl, m in levels(f)))

    def test_bypass_lib_variants(self):
        f = run("- BYPASS-LIB ZhEaIsNsAaBn.Nope: r -- alternative: hand-rolled")
        self.assertTrue(any("not in the generalized guide" in m for _, m in levels(f)))
        f = run("- BYPASS-LIB ZhEaIsNsAaBn.PrintPDF: r")
        self.assertTrue(any("missing 'alternative:" in m for _, m in levels(f)))
        f = run("- BYPASS-LIB ZhEaIsNsAaBn.PrintPDF: -- alternative:")
        msgs = [m for _, m in levels(f)]
        self.assertTrue(any("missing reason" in m for m in msgs))
        self.assertTrue(any("empty alternative" in m for m in msgs))
        f = run("- BYPASS-LIB @zheaisnsaabn/page-runtime: r -- alternative: custom elements")
        self.assertTrue(any("package is Planned" in m for _, m in levels(f)))

    def test_legacy_prefix_warns_and_canonicalizes(self):
        f = run("- OVERRIDE SG-FMT-03: x -- y")
        self.assertTrue(any("legacy SG- prefix" in m for _, m in levels(f)))
        self.assertFalse(any("unknown rule" in m for _, m in levels(f)))

    def test_tag_outside_section_warns(self):
        text = "# P\n\n- OVERRIDE ST-FMT-03: x -- y\n"
        f = v.validate(text, RULES, PACKAGES, TODAY)
        self.assertTrue(any("outside the 'Generalized guide overrides'" in m for _, m in levels(f)))

    def test_duplicate_tag_warns(self):
        f = run("- OVERRIDE ST-FMT-03: x -- y\n- OVERRIDE ST-FMT-03: x -- y")
        self.assertTrue(any("duplicate tag" in m for _, m in levels(f)))

    def test_scope_checks(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "src").mkdir()
            (root / "src" / "a.cs").write_text("x", encoding="utf-8")
            f = run("- OVERRIDE ST-FMT-03: x -- y [scope: src/*.cs]", repo_root=root)
            self.assertEqual(f, [])
            f = run("- OVERRIDE ST-FMT-03: x -- y [scope: nowhere/*.cs]", repo_root=root)
            self.assertTrue(any("matches no files" in m for _, m in levels(f)))
            f = run("- OVERRIDE ST-FMT-03: x -- y [scope: ]", repo_root=root)
            self.assertTrue(any("empty scope" in m for _, m in levels(f)))

    def test_repo_root_not_directory(self):
        f = run("", repo_root="/definitely/not/a/dir")
        self.assertTrue(any("not a directory" in m for _, m in levels(f)))


class CliTests(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self.tmp = tempfile.mkdtemp()
        os.chdir(self.tmp)
        pathlib.Path("GEN.md").write_text(GEN, encoding="utf-8")
        pathlib.Path("P.md").write_text(guide("- OVERRIDE ST-FMT-03: x -- y"), encoding="utf-8")

    def tearDown(self):
        os.chdir(self._cwd)

    def test_main_clean(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(v.main(["P.md", "--generalized", "GEN.md", "--today", "2026-12-02"]), 0)
        self.assertIn("0 error(s)", buf.getvalue())

    def test_main_json_and_strict(self):
        pathlib.Path("P.md").write_text(guide("- OVERRIDE SG-FMT-03: x -- y"), encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(v.main(["P.md", "--generalized", "GEN.md", "--today", "2026-12-02", "--json"]), 0)
        self.assertEqual(json.loads(buf.getvalue())[0]["level"], "WARN")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(v.main(["P.md", "--generalized", "GEN.md", "--today", "2026-12-02", "--strict"]), 1)

    def test_main_errors(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(v.main(["P.md", "--generalized", "missing.md"]), 2)
        pathlib.Path("EMPTY.md").write_text("# nothing\n", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(v.main(["P.md", "--generalized", "EMPTY.md"]), 2)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(v.main(["P.md", "--generalized", "GEN.md", "--repo-root", "missing-dir"]), 2)

    def test_find_generalized(self):
        self.assertIsNone(v.find_generalized("missing.md"))
        self.assertEqual(str(v.find_generalized("GEN.md")), "GEN.md")

    def test_find_generalized_packaged_fallback(self):
        # Pip layout: no repo candidate exists; the guide inside the
        # package (../guide/STYLE_GUIDE.md beside tools/) is found.
        tmp = tempfile.mkdtemp()
        pkg_tools = pathlib.Path(tmp) / "slopthreshold" / "tools"
        pkg_tools.mkdir(parents=True)
        fake_validator = pkg_tools / "validate_guide_tags.py"
        fake_validator.write_text("# placeholder\n", encoding="utf-8")
        guide = pathlib.Path(tmp) / "slopthreshold" / "guide" / "STYLE_GUIDE.md"
        guide.parent.mkdir(parents=True)
        guide.write_text(GEN, encoding="utf-8")
        repo = pathlib.Path(tmp) / "repo"
        repo.mkdir()
        old_cwd = os.getcwd()
        os.chdir(repo)
        self.addCleanup(os.chdir, old_cwd)
        from unittest import mock
        hermetic = [c for c in v.DEFAULT_GENERALIZED_CANDIDATES if not c.startswith("~")]
        with mock.patch.object(v, "__file__", str(fake_validator)), \
             mock.patch.object(v, "DEFAULT_GENERALIZED_CANDIDATES", hermetic):
            found = v.find_generalized(None)
        self.assertEqual(found, guide)


if __name__ == "__main__":
    unittest.main()
