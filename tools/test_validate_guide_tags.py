import datetime
import pathlib
import tempfile
import unittest

from validate_guide_tags import (
    parse_generalized,
    parse_generalized_version,
    parse_package_statuses,
    validate,
)

GENERALIZED = """
# Generalized Style Guide \u2014 test fixture

**Version:** 1.1 (2026-12-02). Rule IDs are stable across versions.

- **ST-FMT-03 [DEFAULT]** usings region
- **ST-SEC-04 [REQUIRED]** server-side authorization
- **ST-ERR-03 [REQUIRED]** never swallow
| PDF | `ZhEaIsNsAaBn.PrintPDF` | AddPrintPdf() | Available |
| Page runtime | `@zheaisnsaabn/page-runtime` | web components | Planned |
| Settings | `ZhEaIsNsAaBn.APPSettings` | EF source | Held \u2014 do not use |
"""
RULES, PACKAGES = parse_generalized(GENERALIZED)
GEN_VERSION = parse_generalized_version(GENERALIZED)
STATUSES = parse_package_statuses(GENERALIZED)
TODAY = datetime.date(2026, 12, 2)

def run(body):
    text = "# P\n\n## Generalized guide overrides\n\n" + body + "\n"
    return validate(text, RULES, PACKAGES, TODAY)

def run2(body, repo_root=None, gen_version=GEN_VERSION):
    """v2 helper: valid adoption line plus v2 checks enabled."""
    text = ("# P\n\nThis project adopts the Generalized Style Guide v1.1.\n\n"
            "## Generalized guide overrides\n\n" + body + "\n")
    return validate(text, RULES, PACKAGES, TODAY,
                    generalized_version=gen_version,
                    package_statuses=STATUSES,
                    repo_root=repo_root)

def run_full(text, repo_root=None, gen_version=GEN_VERSION):
    return validate(text, RULES, PACKAGES, TODAY,
                    generalized_version=gen_version,
                    package_statuses=STATUSES,
                    repo_root=repo_root)

def levels(findings):
    return [f[0] for f in findings]

def messages(findings):
    return [m for _, _, m in findings]

class TestValidator(unittest.TestCase):
    def test_valid_tags_pass(self):
        f = run("- OVERRIDE ST-FMT-03: tooling sorts usings \u2014 team decision\n"
                "- BYPASS ST-ERR-03: legacy importer \u2014 approved: Team Lead, review: 2027-06-01\n"
                "- BYPASS-LIB ZhEaIsNsAaBn.PrintPDF: needs PDF/A \u2014 alternative: Chromium print pipeline")
        self.assertNotIn("ERROR", levels(f))

    def test_unknown_id_fails(self):
        f = run("- OVERRIDE ST-XXX-99: x \u2014 y")
        self.assertIn("ERROR", levels(f))

    def test_override_on_required_fails(self):
        f = run("- OVERRIDE ST-ERR-03: swallow in importer \u2014 legacy")
        self.assertTrue(any("use BYPASS" in m for _, _, m in f))

    def test_bypass_on_default_fails(self):
        f = run("- BYPASS ST-FMT-03: no region \u2014 approved: A, review: 2027-01-01")
        self.assertTrue(any("use OVERRIDE" in m for _, _, m in f))

    def test_expired_bypass_fails(self):
        f = run("- BYPASS ST-ERR-03: legacy \u2014 approved: A, review: 2026-01-01")
        self.assertTrue(any("expired" in m for _, _, m in f))

    def test_missing_approver_fails(self):
        f = run("- BYPASS ST-ERR-03: legacy \u2014 review: 2027-01-01")
        self.assertTrue(any("approved" in m for _, _, m in f))

    def test_missing_reason_fails(self):
        f = run("- OVERRIDE ST-FMT-03: tooling sorts usings")
        self.assertIn("ERROR", levels(f))

    def test_bypass_lib_missing_alternative_fails(self):
        f = run("- BYPASS-LIB ZhEaIsNsAaBn.PrintPDF: needs PDF/A")
        self.assertTrue(any("alternative" in m for _, _, m in f))

    def test_bypass_lib_unknown_package_fails(self):
        f = run("- BYPASS-LIB ZhEaIsNsAaBn.Nope: x \u2014 alternative: y")
        self.assertTrue(any("not in" in m for _, _, m in f))

    def test_security_bypass_is_info(self):
        f = run("- BYPASS ST-SEC-04: legacy endpoint \u2014 approved: A, review: 2027-03-01")
        self.assertIn("INFO", levels(f))
        self.assertNotIn("ERROR", levels(f))

    def test_fenced_examples_ignored(self):
        f = run("```markdown\n- BYPASS ST-ERR-03: example without approver\n```")
        self.assertEqual([], f)

    def test_comment_examples_ignored(self):
        f = run("<!-- - BYPASS ST-ERR-03: example -->")
        self.assertEqual([], f)

    def test_scope_and_duplicate(self):
        f = run("- OVERRIDE ST-FMT-03: a \u2014 b [scope: src/legacy/**]\n"
                "- OVERRIDE ST-FMT-03: a \u2014 b [scope: src/legacy/**]")
        self.assertIn("WARN", levels(f))
        self.assertNotIn("ERROR", levels(f))

    def test_tag_outside_section_warns(self):
        text = "# P\n\n- OVERRIDE ST-FMT-03: a \u2014 b\n"
        f = validate(text, RULES, PACKAGES, TODAY)
        self.assertTrue(any("outside" in m for _, _, m in f))

class TestAdoption(unittest.TestCase):
    def test_adoption_present_matching_passes(self):
        f = run2("- OVERRIDE ST-FMT-03: a \u2014 b")
        self.assertEqual([], f)

    def test_adoption_missing_errors(self):
        f = run_full("# P\n\n## Generalized guide overrides\n\n"
                     "- OVERRIDE ST-FMT-03: a \u2014 b\n")
        self.assertTrue(any(lvl == "ERROR" and "missing adoption line" in m
                            for lvl, _, m in f))

    def test_adoption_stale_version_warns(self):
        f = run_full("# P\n\nThis project adopts the Generalized Style "
                     "Guide v1.0.\n\n## Generalized guide overrides\n\n"
                     "- OVERRIDE ST-FMT-03: a \u2014 b\n")
        self.assertTrue(any(lvl == "WARN" and "stale adoption" in m
                            for lvl, _, m in f))
        self.assertNotIn("ERROR", levels(f))

    def test_adoption_without_version_errors(self):
        f = run_full("# P\n\nThis project adopts the Generalized Style "
                     "Guide.\n\n## Generalized guide overrides\n\n"
                     "- OVERRIDE ST-FMT-03: a \u2014 b\n")
        self.assertTrue(any(lvl == "ERROR" and "without a version" in m
                            for lvl, _, m in f))

    def test_adoption_unparsable_generalized_info(self):
        f = run2("- OVERRIDE ST-FMT-03: a \u2014 b", gen_version=None)
        self.assertTrue(any(lvl == "INFO" and "comparison skipped" in m
                            for lvl, _, m in f))
        self.assertNotIn("ERROR", levels(f))
        self.assertNotIn("WARN", levels(f))

    def test_neutral_marker_satisfies_adoption(self):
        f = run_full("# P\n\n<!-- adopted-style-guide -->\n\n"
                     "## Generalized guide overrides\n\n"
                     "- OVERRIDE ST-FMT-03: a \u2014 b\n")
        self.assertNotIn("ERROR", levels(f))
        self.assertTrue(any("neutral adoption" in m for m in messages(f)))

    def test_neutral_flag_satisfies_adoption(self):
        f = validate("# P\n\n## Generalized guide overrides\n\n"
                       "- OVERRIDE ST-FMT-03: a \u2014 b\n",
                       RULES, PACKAGES, TODAY,
                       generalized_version=GEN_VERSION, neutral=True)
        self.assertNotIn("ERROR", levels(f))

    def test_neutral_marker_still_validates_tags(self):
        f = run_full("# P\n\n<!-- adopted-style-guide -->\n\n"
                     "## Generalized guide overrides\n\n"
                     "- OVERRIDE ST-NOPE-99: a \u2014 b\n")
        self.assertTrue(any(level == "ERROR" for level, _, _ in f))

    def test_neutral_marker_in_tilde_fence_does_not_count(self):
        f = run_full("# P\n\n~~~\n<!-- adopted-style-guide -->\n~~~\n\n"
                     "## Generalized guide overrides\n\n"
                     "- OVERRIDE ST-FMT-03: a \u2014 b\n")
        self.assertTrue(any("missing adoption line" in m for m in messages(f)))

    def test_neutral_marker_in_inline_code_does_not_count(self):
        f = run_full("# P\n\nUse `<!-- adopted-style-guide -->` to adopt.\n\n"
                     "## Generalized guide overrides\n\n"
                     "- OVERRIDE ST-FMT-03: a \u2014 b\n")
        self.assertTrue(any("missing adoption line" in m for m in messages(f)))

    def test_neutral_marker_in_fence_does_not_count(self):
        f = run_full("# P\n\n```markdown\n<!-- adopted-style-guide -->\n```\n\n"
                     "## Generalized guide overrides\n\n"
                     "- OVERRIDE ST-FMT-03: a \u2014 b\n")
        self.assertTrue(any("missing adoption line" in m for m in messages(f)))

    def test_neutral_marker_in_blockquote_fence_does_not_count(self):
        f = run_full("# P\n\n> ```markdown\n> <!-- adopted-style-guide -->\n> ```\n\n"
                     "## Generalized guide overrides\n\n"
                     "- OVERRIDE ST-FMT-03: a \u2014 b\n")
        self.assertTrue(any("missing adoption line" in m for m in messages(f)))

    def test_adoption_in_fence_does_not_count(self):
        f = run_full("# P\n\n```markdown\nThis project adopts the "
                     "Generalized Style Guide v1.1.\n```\n\n"
                     "## Generalized guide overrides\n\n"
                     "- OVERRIDE ST-FMT-03: a \u2014 b\n")
        self.assertTrue(any("missing adoption line" in m for m in messages(f)))

    def test_parse_generalized_version(self):
        self.assertEqual("1.1", GEN_VERSION)
        self.assertIsNone(parse_generalized_version("# Guide with no version\n"))
        self.assertEqual("2.0", parse_generalized_version(
            "# Generalized Style Guide v2.0\n"))

class TestBypassLibStatus(unittest.TestCase):
    def test_parse_package_statuses(self):
        self.assertEqual("Available", STATUSES["ZhEaIsNsAaBn.PrintPDF"])
        self.assertEqual("Planned", STATUSES["@zheaisnsaabn/page-runtime"])
        self.assertEqual("Held", STATUSES["ZhEaIsNsAaBn.APPSettings"])

    def test_bypass_lib_planned_warns(self):
        f = run2("- BYPASS-LIB @zheaisnsaabn/page-runtime: not ready \u2014 "
                 "alternative: project runtime behind an interface")
        self.assertTrue(any(lvl == "WARN" and "Planned" in m
                            and "build behind an interface" in m
                            for lvl, _, m in f))
        self.assertNotIn("ERROR", levels(f))

    def test_bypass_lib_held_warns(self):
        f = run2("- BYPASS-LIB ZhEaIsNsAaBn.APPSettings: reload issue \u2014 "
                 "alternative: appsettings.json plus options pattern")
        self.assertTrue(any(lvl == "WARN" and "Held" in m
                            and "build behind an interface" in m
                            for lvl, _, m in f))
        self.assertNotIn("ERROR", levels(f))

    def test_bypass_lib_available_no_warn(self):
        f = run2("- BYPASS-LIB ZhEaIsNsAaBn.PrintPDF: needs PDF/A \u2014 "
                 "alternative: Chromium print pipeline")
        self.assertEqual([], f)

class TestScopeGlobs(unittest.TestCase):
    def make_repo(self, files):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        for rel in files:
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x", encoding="utf-8")
        return root

    def test_scope_matching_file_passes(self):
        root = self.make_repo(["src/legacy/Importer.cs"])
        f = run2("- OVERRIDE ST-FMT-03: a \u2014 b [scope: src/legacy/**]",
                 repo_root=root)
        self.assertEqual([], f)

    def test_scope_matching_nothing_warns(self):
        root = self.make_repo(["src/legacy/Importer.cs"])
        f = run2("- OVERRIDE ST-FMT-03: a \u2014 b [scope: src/nope/**]",
                 repo_root=root)
        self.assertTrue(any(lvl == "WARN" and "matches no files" in m
                            for lvl, _, m in f))
        self.assertNotIn("ERROR", levels(f))

    def test_scope_without_repo_root_skips(self):
        f = run2("- OVERRIDE ST-FMT-03: a \u2014 b [scope: src/nope/**]")
        self.assertEqual([], f)

    def test_scope_star_stays_in_segment(self):
        root = self.make_repo(["src/sub/Deep.cs"])
        f = run2("- OVERRIDE ST-FMT-03: a \u2014 b [scope: src/*.cs]",
                 repo_root=root)
        self.assertTrue(any("matches no files" in m for m in messages(f)))
        root2 = self.make_repo(["src/Top.cs"])
        f2 = run2("- OVERRIDE ST-FMT-03: a \u2014 b [scope: src/*.cs]",
                  repo_root=root2)
        self.assertEqual([], f2)

    def test_scope_double_star_cs(self):
        root = self.make_repo(["src/sub/Deep.cs"])
        f = run2("- OVERRIDE ST-FMT-03: a \u2014 b [scope: src/**/*.cs]",
                 repo_root=root)
        self.assertEqual([], f)
        root2 = self.make_repo(["src/Top.cs"])
        f2 = run2("- OVERRIDE ST-FMT-03: a \u2014 b [scope: src/**/*.cs]",
                  repo_root=root2)
        self.assertEqual([], f2)

    def test_scope_directory_prefix(self):
        root = self.make_repo(["src/legacy/Importer.cs"])
        f = run2("- OVERRIDE ST-FMT-03: a \u2014 b [scope: src/legacy]",
                 repo_root=root)
        self.assertEqual([], f)

class TestDecisionLines(unittest.TestCase):
    def test_decision_with_valid_review_passes(self):
        f = run2("Decision: keep Newtonsoft.Json 12.x, advisory accepted "
                 "for the importer only \u2014 review: 2027-03-01")
        self.assertEqual([], f)

    def test_decision_missing_review_errors(self):
        f = run2("Decision: keep Newtonsoft.Json 12.x for the importer")
        self.assertTrue(any(
            lvl == "ERROR" and m == "decision line needs review date "
            "within 6 months (ST-DEP-03)" for lvl, _, m in f))

    def test_decision_expired_errors(self):
        f = run2("Decision: keep old pin \u2014 review: 2026-01-01")
        self.assertTrue(any(lvl == "ERROR" and "expired" in m
                            for lvl, _, m in f))

    def test_decision_too_far_errors(self):
        f = run2("Decision: keep old pin \u2014 review: 2027-12-01")
        self.assertTrue(any(lvl == "ERROR" and "more than 6 months" in m
                            for lvl, _, m in f))

    def test_decision_boundary(self):
        # TODAY is 2026-12-02; six calendar months later is 2027-06-02.
        ok = run2("Decision: keep old pin \u2014 review: 2027-06-02")
        self.assertEqual([], ok)
        late = run2("Decision: keep old pin \u2014 review: 2027-06-03")
        self.assertIn("ERROR", levels(late))

    def test_decision_case_insensitive(self):
        f = run2("DECISION: keep old pin")
        self.assertIn("ERROR", levels(f))

    def test_decision_in_fence_ignored(self):
        f = run2("```text\nDecision: example without a review date\n```")
        self.assertEqual([], f)

    def test_decision_in_comment_ignored(self):
        f = run2("<!-- Decision: example without a review date -->")
        self.assertEqual([], f)

    def test_decision_word_without_colon_ok(self):
        f = run2("Notes about decision making and open decisions live here.")
        self.assertEqual([], f)

    def test_decision_invalid_date_errors(self):
        f = run2("Decision: keep old pin \u2014 review: 2026-02-30")
        self.assertTrue(any(lvl == "ERROR" and "not a real date" in m
                            for lvl, _, m in f))

class TestHardening(unittest.TestCase):
    def test_bypass_invalid_review_date_errors(self):
        f = run("- BYPASS ST-ERR-03: legacy \u2014 approved: A, review: 2026-02-30")
        self.assertTrue(any(lvl == "ERROR" and "not a real date" in m
                            for lvl, _, m in f))

if __name__ == "__main__":
    unittest.main()


class TestRuleIdShapes(unittest.TestCase):
    def test_a11y_and_i18n_ids_are_recognised(self):
        """Regression: RULE_RE must match IDs with digits in the area."""
        rules, _ = parse_generalized(
            "- **ST-FE-A11Y-01 [DEFAULT]** focus order\n"
            "- **ST-FE-I18N-01 [REQUIRED]** dates\n"
        )
        self.assertEqual("DEFAULT", rules.get("ST-FE-A11Y-01"))
        self.assertEqual("REQUIRED", rules.get("ST-FE-I18N-01"))


class LegacyPrefixTest(unittest.TestCase):
    def test_legacy_sg_tag_warns_and_validates(self):
        findings = run2("- OVERRIDE SG-FMT-03: keep \u2014 legacy tag from v1.x")
        self.assertTrue(any("legacy SG- prefix" in f[2] for f in findings), findings)
        self.assertFalse(any(f[0] == "ERROR" for f in findings), findings)
