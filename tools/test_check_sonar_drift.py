"""Unit tests for check_sonar_drift. Run: python3 -m unittest test_check_sonar_drift -v"""

import json
import unittest
from pathlib import Path

import check_sonar_drift as drift

FIXTURES = Path(__file__).parent / "tests" / "fixtures"


def sonar_rule(rule_id, severity="MAJOR", repo="csharpsquid", status="READY",
               type_="CODE_SMELL", profile_severity=None, name=None):
    return drift.SonarRule(
        key=f"{repo}:{rule_id}",
        id=rule_id,
        repo=repo,
        name=name or f"Rule {rule_id}",
        type=type_,
        status=status,
        scope="ALL",
        default_severity=severity,
        profile_severity=profile_severity if profile_severity is not None else severity,
    )


def local_parse(mapping):
    lines = ["[*.cs]"] + [f"dotnet_diagnostic.{k}.severity = {v}" for k, v in mapping.items()]
    return drift.parse_editorconfig_text("\n".join(lines))


class TestEditorconfigParsing(unittest.TestCase):
    def test_fixture_parsing(self):
        parsed = drift.parse_editorconfig(FIXTURES / "editorconfig_sample.txt")
        # S2306 appears twice; last wins (warning, line 20).
        self.assertEqual(parsed.rules["S2306"].severity, "warning")
        self.assertEqual(parsed.duplicates, [{"id": "S2306", "lines": [8, 20], "kept_line": 20}])
        # Case-insensitive key/value + tight spacing.
        self.assertEqual(parsed.rules["S3776"].severity, "warning")
        self.assertEqual(parsed.rules["S1192"].severity, "suggestion")
        # none/silent disable; default/bogus are unspecified.
        self.assertEqual(parsed.rules["S9999"].severity, "none")
        self.assertEqual(parsed.rules["S8888"].severity, "none")
        self.assertIsNone(parsed.rules["S7777"].severity)
        self.assertIsNone(parsed.rules["S6666"].severity)
        self.assertTrue(any("S6666" in w for w in parsed.warnings))
        # Commented-out S1111 is not parsed; CA/IDE counted, not rules.
        self.assertNotIn("S1111", parsed.rules)
        self.assertEqual(parsed.non_s_diagnostics, 2)
        self.assertNotIn("CA1031", parsed.rules)

    def test_empty_and_no_s_rules(self):
        parsed = drift.parse_editorconfig_text("[*]\ncharset = utf-8\n")
        self.assertEqual(parsed.rules, {})
        self.assertEqual(parsed.non_s_diagnostics, 0)

    def test_section_tracked(self):
        parsed = drift.parse_editorconfig_text("[*.cs]\ndotnet_diagnostic.S101.severity = warning\n")
        self.assertEqual(parsed.rules["S101"].section, "*.cs")
        self.assertTrue(parsed.rules["S101"].enabled)


class TestSeverityMapping(unittest.TestCase):
    def test_mapping_table(self):
        self.assertEqual(drift.map_sonar_severity("BLOCKER"), "error")
        self.assertEqual(drift.map_sonar_severity("CRITICAL"), "error")
        self.assertEqual(drift.map_sonar_severity("MAJOR"), "warning")
        self.assertEqual(drift.map_sonar_severity("MINOR"), "suggestion")
        self.assertEqual(drift.map_sonar_severity("INFO"), "suggestion")
        self.assertEqual(drift.map_sonar_severity(" major "), "warning")

    def test_unknown_severity_raises(self):
        with self.assertRaises(ValueError):
            drift.map_sonar_severity("HIGH")

    def test_exact_match_is_none(self):
        self.assertIsNone(drift.classify_severity_mismatch("MAJOR", "warning"))
        self.assertIsNone(drift.classify_severity_mismatch("INFO", "suggestion"))

    def test_looser_material(self):
        m = drift.classify_severity_mismatch("MAJOR", "suggestion")
        self.assertEqual(m["direction"], "local_looser")
        self.assertTrue(m["material"])
        self.assertEqual(m["expected_local"], "warning")

    def test_stricter_material(self):
        m = drift.classify_severity_mismatch("MINOR", "warning")
        self.assertEqual(m["direction"], "local_stricter")
        self.assertTrue(m["material"])

    def test_error_vs_warning_is_exact_but_not_material(self):
        m = drift.classify_severity_mismatch("CRITICAL", "warning")
        self.assertEqual(m["direction"], "local_looser")
        self.assertTrue(m["exact_mismatch"])
        self.assertFalse(m["material"])

    def test_class_mode_collapses_error_and_warning(self):
        self.assertIsNone(drift.classify_severity_mismatch("BLOCKER", "warning", "class"))
        self.assertIsNotNone(drift.classify_severity_mismatch("MAJOR", "suggestion", "class"))


class TestPayloadParsing(unittest.TestCase):
    def test_actives_override_default_severity(self):
        payload = json.loads((FIXTURES / "sonar_rules_search_page.json").read_text())
        rules = {r.id: r for r in drift.parse_rules_search_payload(payload, profile_key="profile-1")}
        # S3776 default CRITICAL, profile severity MAJOR (actives wins).
        self.assertEqual(rules["S3776"].default_severity, "CRITICAL")
        self.assertEqual(rules["S3776"].profile_severity, "MAJOR")
        self.assertEqual(rules["S3776"].severity, "MAJOR")
        self.assertEqual(rules["S3776"].params, [{"key": "threshold", "value": "15"}])
        self.assertEqual(rules["S2076"].kind, "security_taint")
        self.assertEqual(rules["S2306"].repo, "csharpsquid")

    def test_merge_pages_dedupes(self):
        payload = json.loads((FIXTURES / "sonar_rules_search_page.json").read_text())
        merged = drift.merge_rule_pages([payload, payload], profile_key="profile-1")
        self.assertEqual(len(merged), 3)


class TestDriftClassification(unittest.TestCase):
    def test_matched_missing_and_mismatch(self):
        active = [sonar_rule("S1", "BLOCKER"), sonar_rule("S2", "MAJOR"), sonar_rule("S3", "MINOR")]
        local = local_parse({"S1": "error", "S3": "warning"})
        result = drift.classify_drift(active, active, local)
        self.assertEqual(result["matched"], ["S1"])
        self.assertEqual([e["id"] for e in result["missing_locally"]], ["S2"])
        self.assertEqual(result["missing_locally"][0]["local_state"], "absent")
        self.assertEqual([e["id"] for e in result["severity_mismatches"]], ["S3"])
        self.assertEqual(result["severity_mismatches"][0]["direction"], "local_stricter")
        self.assertEqual(result["counts"]["missing_locally"], 1)
        self.assertTrue(drift.has_drift(result, "any"))

    def test_disabled_and_unspecified_locally(self):
        active = [sonar_rule("S1"), sonar_rule("S2")]
        local = local_parse({"S1": "none", "S2": "default"})
        result = drift.classify_drift(active, active, local)
        self.assertEqual([e["id"] for e in result["disabled_locally"]], ["S1"])
        self.assertEqual([e["id"] for e in result["missing_locally"]], ["S2"])
        self.assertEqual(result["missing_locally"][0]["local_state"], "unspecified_default")

    def test_local_not_active_states(self):
        active = [sonar_rule("S1")]
        all_rules = [sonar_rule("S1"), sonar_rule("S2"), sonar_rule("S3", status="DEPRECATED")]
        local = local_parse({"S1": "warning", "S2": "warning", "S3": "error", "S4": "suggestion", "S5": "none"})
        result = drift.classify_drift(active, all_rules, local)
        states = {e["id"]: e["state"] for e in result["local_not_active"]}
        self.assertEqual(states, {"S2": "inactive", "S3": "inactive_deprecated", "S4": "unknown_absent"})
        # S5 disabled locally and inactive in Sonar: agreement, no drift entry.
        self.assertNotIn("S5", states)

    def test_server_only_excluded_from_drift(self):
        arch = sonar_rule("S7788", "MAJOR", repo="csharparchitecture")
        result = drift.classify_drift([arch], [arch], local_parse({}))
        self.assertEqual(result["counts"]["missing_locally"], 0)
        self.assertEqual(result["counts"]["server_only_active"], 1)
        self.assertFalse(drift.has_drift(result, "any"))

    def test_local_line_for_server_only_rule_is_flagged(self):
        arch = sonar_rule("S7788", "MAJOR", repo="csharparchitecture")
        result = drift.classify_drift([arch], [arch], local_parse({"S7788": "warning"}))
        self.assertEqual(result["local_not_active"][0]["state"], "active_server_only")

    def test_taint_included_by_default_excluded_on_request(self):
        taint = sonar_rule("S2076", "BLOCKER", repo="roslyn.sonaranalyzer.security.cs", type_="VULNERABILITY")
        included = drift.classify_drift([taint], [taint], local_parse({}))
        self.assertEqual(included["counts"]["missing_locally"], 1)
        self.assertEqual(included["missing_locally"][0]["kind"], "security_taint")
        excluded = drift.classify_drift([taint], [taint], local_parse({}), exclude_taint=True)
        self.assertEqual(excluded["counts"]["missing_locally"], 0)
        self.assertEqual(excluded["counts"]["taint_excluded"], 1)

    def test_allowlist_suppresses_drift(self):
        active = [sonar_rule("S1", "BLOCKER"), sonar_rule("S2", "MAJOR")]
        local = local_parse({"S2": "suggestion"})
        result = drift.classify_drift(active, active, local, allowlist={"S1": "staged", "S2": "intentional"})
        self.assertEqual(result["counts"]["missing_locally"], 0)
        self.assertEqual(result["counts"]["severity_mismatch"], 0)
        self.assertEqual(result["counts"]["allowlisted"], 2)
        self.assertFalse(drift.has_drift(result, "any"))

    def test_class_mode_matches_blocker_warning(self):
        active = [sonar_rule("S1", "BLOCKER")]
        local = local_parse({"S1": "warning"})
        exact = drift.classify_drift(active, active, local, severity_mode="exact")
        klass = drift.classify_drift(active, active, local, severity_mode="class")
        self.assertEqual(exact["counts"]["severity_mismatch"], 1)
        self.assertEqual(klass["matched"], ["S1"])

    def test_missing_sorted_by_severity_then_id(self):
        active = [sonar_rule("S10", "MINOR"), sonar_rule("S2", "BLOCKER"), sonar_rule("S100", "BLOCKER")]
        result = drift.classify_drift(active, active, local_parse({}))
        self.assertEqual([e["id"] for e in result["missing_locally"]], ["S2", "S100", "S10"])

    def test_fail_on_modes(self):
        active = [sonar_rule("S1", "CRITICAL")]
        local = local_parse({"S1": "warning"})  # exact mismatch, non-material
        result = drift.classify_drift(active, active, local)
        self.assertTrue(drift.has_drift(result, "any"))
        self.assertFalse(drift.has_drift(result, "presence"))
        self.assertFalse(drift.has_drift(result, "material"))
        self.assertFalse(drift.has_drift(result, "never"))


class TestAllowlistLoading(unittest.TestCase):
    def test_text_and_json_formats(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            self.addCleanup(os.chdir, os.getcwd())
            os.chdir(tmp)
            text_path = Path(tmp) / "allow.txt"
            text_path.write_text("# comment\nS1234 staged for later\nS99 # intentional\n")
            self.assertEqual(
                drift.load_allowlist(text_path), {"S1234": "staged for later", "S99": "intentional"}
            )
            json_path = Path(tmp) / "allow.json"
            json_path.write_text('{"s42": "because"}')
            self.assertEqual(drift.load_allowlist(json_path), {"S42": "because"})


class FakeClient:
    """In-memory SonarClient stand-in for run_check/main tests."""

    def __init__(self, active, all_rules):
        self._active = active
        self._all = all_rules
        self.profile = {
            "key": "profile-1",
            "name": "Test profile",
            "language": "cs",
            "languageName": "C#",
            "isDefault": True,
            "isBuiltIn": True,
            "activeRuleCount": len(active),
        }

    def get_project_profiles(self, project_key, language="cs"):
        return [self.profile]

    def get_profiles(self, language="cs"):
        return [self.profile]

    def get_active_rules(self, profile_key, language="cs"):
        return self._active

    def get_all_rules(self, language="cs"):
        return self._all


class TestRunCheckAndMain(unittest.TestCase):
    def _editorconfig(self, tmp, mapping):
        path = Path(tmp) / ".editorconfig"
        lines = ["[*.cs]"] + [f"dotnet_diagnostic.{k}.severity = {v}" for k, v in mapping.items()]
        path.write_text("\n".join(lines) + "\n")
        return path

    def test_run_check_clean(self):
        import os
        import tempfile

        active = [sonar_rule("S1", "BLOCKER")]
        with tempfile.TemporaryDirectory() as tmp:
            self.addCleanup(os.chdir, os.getcwd())
            os.chdir(tmp)
            path = self._editorconfig(tmp, {"S1": "error"})
            report = drift.run_check(
                FakeClient(active, active), path, drift.DriftOptions(projects={"P": "key-1"}))
        self.assertFalse(report["drift"])
        self.assertEqual(report["profiles"][0]["counts"]["matched"], 1)
        json.dumps(report)  # JSON-serializable
        self.assertIn("VERDICT: CLEAN", drift.render_text(report))

    def test_main_exit_codes(self):
        import os
        import tempfile

        active = [sonar_rule("S1", "BLOCKER"), sonar_rule("S2", "MAJOR")]
        with tempfile.TemporaryDirectory() as tmp:
            self.addCleanup(os.chdir, os.getcwd())
            os.chdir(tmp)
            path = self._editorconfig(tmp, {"S1": "error"})
            code = drift.main(
                ["--editorconfig", str(path), "--projects", "P=key-1", "--summary-only"],
                client=FakeClient(active, active),
            )
            self.assertEqual(code, 1)  # S2 missing -> drift
            code = drift.main(
                ["--editorconfig", str(path), "--projects", "P=key-1", "--fail-on", "never", "--summary-only"],
                client=FakeClient(active, active),
            )
            self.assertEqual(code, 0)

    def test_main_missing_editorconfig_is_error(self):
        code = drift.main(["--editorconfig", "/nonexistent/.editorconfig"], client=FakeClient([], []))
        self.assertEqual(code, 2)

    def test_parse_projects(self):
        self.assertEqual(drift.parse_projects(["A=k1,B=k2", "k3"]), {"A": "k1", "B": "k2", "k3": "k3"})
        self.assertEqual(drift.parse_projects(None), drift.DEFAULT_PROJECTS)


if __name__ == "__main__":
    unittest.main()
