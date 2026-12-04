#!/usr/bin/env python3
"""Unit tests for mine_sonar_metrics. No network: fixtures only.

Run: python3 -m unittest test_mine_sonar_metrics -v
"""

import json
import tempfile
import unittest
from pathlib import Path

import mine_sonar_metrics as m

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"

EDITORCONFIG_SAMPLE = """
[*.cs]
dotnet_diagnostic.S2306.severity = error
dotnet_diagnostic.S6966.severity = warning
dotnet_diagnostic.S4136.severity = suggestion
dotnet_diagnostic.CA1031.severity = warning
csharp_style_expression_bodied_methods = true:warning
csharp_style_expression_bodied_constructors = true:warning
csharp_style_var_for_built_in_types = true:warning
dotnet_style_prefer_collection_expression = true:warning
"""

SUGGESTION_SEVERITIES = {
    "S2306": "error",
    "S6966": "warning",
    "S5555": "warning",
    "S107": "warning",
    "IDE0022": "warning",
}


def build_current_snapshot():
    raw = json.loads((FIXTURES / "raw_counts.json").read_text(encoding="utf-8"))
    return m.build_snapshot(
        "2026-12-02",
        m.SnapshotData(
            per_project=raw["per_project"],
            project_keys={"Alpha": "alpha-key", "Beta": "beta-key"},
            rule_metadata=raw["rule_metadata"],
            editorconfig_severities=SUGGESTION_SEVERITIES,
        ),
        m.SnapshotMeta(
            editorconfig_path="fixture",
            server=raw["server"],
            generated_at="2026-12-02T00:00:00Z",
        ),
    )


def load_previous():
    return m.load_snapshot(FIXTURES / "previous_snapshot.json")


class TestFacetParsing(unittest.TestCase):
    def test_parse_facet_rules_counts_and_totals(self):
        payload = {
            "paging": {"total": 7},
            "facets": [
                {"property": "severities", "values": [{"val": "MAJOR", "count": 7}]},
                {
                    "property": "rules",
                    "values": [
                        {"val": "csharpsquid:S2306", "count": 5},
                        {"val": "csharpsquid:S2306", "count": 1},
                        {"val": "docker:S6471", "count": 1},
                    ],
                },
            ],
        }
        counts, paging_total, facet_sum = m.parse_facet_rules(payload)
        self.assertEqual(counts, {"csharpsquid:S2306": 6, "docker:S6471": 1})
        self.assertEqual(paging_total, 7)
        self.assertEqual(facet_sum, 7)

    def test_facet_sum_mismatch_is_detectable(self):
        payload = {
            "paging": {"total": 100},
            "facets": [
                {"property": "rules", "values": [{"val": "csharpsquid:S1", "count": 3}]}
            ],
        }
        _, paging_total, facet_sum = m.parse_facet_rules(payload)
        self.assertNotEqual(paging_total, facet_sum)

    def test_count_rules_from_issues_fallback(self):
        issues = [
            {"rule": "csharpsquid:S2306"},
            {"rule": "csharpsquid:S2306"},
            {"rule": "docker:S6471"},
            {"component": "no-rule-field"},
        ]
        self.assertEqual(
            m.count_rules_from_issues(issues),
            {"csharpsquid:S2306": 2, "docker:S6471": 1},
        )


class TestRuleIdHelpers(unittest.TestCase):
    def test_short_and_repo(self):
        self.assertEqual(m.short_rule_id("csharpsquid:S2306"), "S2306")
        self.assertEqual(m.rule_repo("external_roslyn:IDE0022"), "external_roslyn")

    def test_is_dotnet_rule(self):
        self.assertTrue(m.is_dotnet_rule("csharpsquid:S2306"))
        self.assertTrue(m.is_dotnet_rule("external_roslyn:CA1031"))
        self.assertFalse(m.is_dotnet_rule("docker:S6471"))
        self.assertFalse(m.is_dotnet_rule("githubactions:S7636"))


class TestEditorconfigParsing(unittest.TestCase):
    def test_diagnostics_and_synthetic_style_mappings(self):
        severities = m.parse_editorconfig_severities(EDITORCONFIG_SAMPLE)
        self.assertEqual(severities["S2306"], "error")
        self.assertEqual(severities["S6966"], "warning")
        self.assertEqual(severities["S4136"], "suggestion")
        self.assertEqual(severities["CA1031"], "warning")
        # Style-preference governed IDE rules are mapped synthetically.
        self.assertEqual(severities["IDE0022"], "warning")
        self.assertEqual(severities["IDE0021"], "warning")
        self.assertEqual(severities["IDE0007"], "warning")
        self.assertEqual(severities["IDE0028"], "warning")

    def test_real_pack_editorconfig_parses(self):
        pack = HERE.parent / "editorconfig-pack" / ".editorconfig"
        if not pack.is_file():
            self.skipTest("editorconfig-pack not present")
        severities = m.parse_editorconfig_severities(pack.read_text(encoding="utf-8"))
        self.assertEqual(severities["S2306"], "error")
        self.assertEqual(severities["S6966"], "warning")
        self.assertEqual(severities["IDE0022"], "warning")
        self.assertGreater(len(severities), 30)


class TestAggregation(unittest.TestCase):
    def test_aggregate_counts(self):
        raw = json.loads((FIXTURES / "raw_counts.json").read_text(encoding="utf-8"))
        totals = m.aggregate_counts(raw["per_project"])
        s2306 = totals["csharpsquid:S2306"]
        self.assertEqual((s2306["open"], s2306["resolved"], s2306["total"]), (3, 5, 8))
        self.assertEqual(s2306["projects"]["Alpha"], {"open": 2, "resolved": 5})
        self.assertEqual(s2306["projects"]["Beta"], {"open": 1, "resolved": 0})
        s6966 = totals["csharpsquid:S6966"]
        self.assertEqual((s6966["open"], s6966["resolved"], s6966["total"]), (1, 11, 12))

    def test_build_snapshot_shape_and_json_roundtrip(self):
        snapshot = build_current_snapshot()
        self.assertEqual(snapshot["totals"]["open"], 11)
        self.assertEqual(snapshot["totals"]["resolved"], 19)
        self.assertEqual(snapshot["totals"]["total"], 30)
        self.assertEqual(snapshot["totals"]["distinct_rules"], 5)
        self.assertEqual(snapshot["projects"]["Alpha"]["totals"]["total"], 19)
        entry = snapshot["totals"]["per_rule"]["csharpsquid:S2306"]
        self.assertEqual(entry["short_id"], "S2306")
        self.assertIn("async", entry["name"])
        # Must be JSON-serializable as-is (it is written verbatim to disk).
        self.assertEqual(json.loads(json.dumps(snapshot))["date"], "2026-12-02")


class TestTrend(unittest.TestCase):
    def test_first_snapshot_has_no_trend(self):
        trend = m.compute_trend(build_current_snapshot(), None)
        self.assertIsNone(trend["previous_date"])
        self.assertEqual(trend["deltas"], {})
        self.assertEqual(trend["new_rules"], [])

    def test_deltas_new_and_gone_quiet(self):
        trend = m.compute_trend(build_current_snapshot(), load_previous())
        self.assertEqual(trend["previous_date"], "2026-11-25")
        s2306 = trend["deltas"]["csharpsquid:S2306"]
        self.assertEqual(
            (s2306["open_delta"], s2306["resolved_delta"], s2306["total_delta"]),
            (-2, 0, -2),
        )
        self.assertEqual(trend["deltas"]["csharpsquid:S6966"]["total_delta"], 0)
        self.assertIn("csharpsquid:S9999", trend["new_rules"])
        self.assertIn("docker:S6471", trend["new_rules"])
        self.assertIn("csharpsquid:S5555", trend["gone_quiet"])
        self.assertIn("external_roslyn:IDE0022", trend["gone_quiet"])
        self.assertIn("csharpsquid:S5555", trend["disappeared"])
        self.assertIn("csharpsquid:S7777", trend["disappeared"])
        self.assertNotIn("csharpsquid:S7777", trend["gone_quiet"])  # open was already 0
        self.assertEqual(trend["rising"][0], "csharpsquid:S9999")


class TestSuggestions(unittest.TestCase):
    def setUp(self):
        self.snapshot = build_current_snapshot()
        self.trend = m.compute_trend(self.snapshot, load_previous())
        self.suggestions = m.make_suggestions(
            self.snapshot, self.trend, SUGGESTION_SEVERITIES
        )

    def test_relax_candidates_need_zero_new_hits_and_no_open(self):
        relaxed = {item["rule"] for item in self.suggestions["relax_candidates"]}
        self.assertIn("S5555", relaxed)   # gone quiet, delta -3
        self.assertIn("S107", relaxed)    # governed, never fired
        self.assertNotIn("S6966", relaxed)  # zero delta but 1 open remains
        self.assertNotIn("S2306", relaxed)  # 3 open remain

    def test_add_candidates_for_ungoverned_repeats(self):
        added = {item["rule"]: item for item in self.suggestions["add_candidates"]}
        self.assertIn("csharpsquid:S9999", added)
        self.assertEqual(added["csharpsquid:S9999"]["suggested_severity"], "warning")
        self.assertTrue(added["csharpsquid:S9999"]["is_new"])
        self.assertIn("docker:S6471", added)
        self.assertEqual(added["docker:S6471"]["suggested_severity"], "")
        self.assertIn("not a .editorconfig diagnostic", added["docker:S6471"]["handling"])
        self.assertNotIn("csharpsquid:S2306", added)  # already governed

    def test_still_firing_despite_error(self):
        firing = {item["rule"]: item for item in self.suggestions["still_firing"]}
        self.assertIn("csharpsquid:S2306", firing)
        self.assertEqual(firing["csharpsquid:S2306"]["open"], 3)
        self.assertIn(
            "pack not adopted or profile drift - investigate",
            firing["csharpsquid:S2306"]["reason"],
        )
        self.assertIn("no new hits", firing["csharpsquid:S2306"]["reason"])

    def test_first_snapshot_suggestions(self):
        trend = m.compute_trend(self.snapshot, None)
        suggestions = m.make_suggestions(self.snapshot, trend, SUGGESTION_SEVERITIES)
        relaxed = {item["rule"] for item in suggestions["relax_candidates"]}
        self.assertIn("S107", relaxed)
        self.assertNotIn("S6966", relaxed)
        s107 = next(i for i in suggestions["relax_candidates"] if i["rule"] == "S107")
        self.assertIn("provisional", s107["reason"])
        added = {item["rule"] for item in suggestions["add_candidates"]}
        self.assertIn("csharpsquid:S9999", added)  # total 4 >= ADD_MIN_TOTAL
        firing = {item["rule"] for item in suggestions["still_firing"]}
        self.assertIn("csharpsquid:S2306", firing)


class TestReport(unittest.TestCase):
    def test_report_contains_all_sections(self):
        snapshot = build_current_snapshot()
        trend = m.compute_trend(snapshot, load_previous())
        suggestions = m.make_suggestions(snapshot, trend, SUGGESTION_SEVERITIES)
        report = m.render_report(snapshot, trend, suggestions)
        for needle in (
            "# SonarQube metrics - 2026-12-02",
            "## Headline numbers",
            "## Top repeated rules",
            "csharpsquid:S6966",
            "## Trend vs previous snapshot",
            "Previous snapshot: **2026-11-25**",
            "### New rules appearing",
            "### Rules gone quiet",
            "## Severity-tuning suggestions",
            "### Candidates to relax",
            "### Candidates to add to editorconfig-pack",
            "### Still firing despite local error severity",
            "pack not adopted or profile drift - investigate",
            "## Vs original mining baseline (2026-12-02)",
            "## Method & caveats",
        ):
            self.assertIn(needle, report)

    def test_first_run_report_says_no_previous(self):
        snapshot = build_current_snapshot()
        trend = m.compute_trend(snapshot, None)
        suggestions = m.make_suggestions(snapshot, trend, SUGGESTION_SEVERITIES)
        report = m.render_report(snapshot, trend, suggestions)
        self.assertIn("No previous snapshot exists yet", report)


class TestSnapshotDiscovery(unittest.TestCase):
    def test_find_previous_snapshot_picks_latest_earlier(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("2026-11-20.json", "2026-11-25.json", "2026-12-02.json", "notes.txt"):
                (root / name).write_text("{}", encoding="utf-8")
            found = m.find_previous_snapshot(root, "2026-12-02")
            self.assertEqual(found.name, "2026-11-25.json")
            self.assertIsNone(m.find_previous_snapshot(root, "2026-11-20"))

    def test_missing_dir_returns_none(self):
        self.assertIsNone(
            m.find_previous_snapshot(Path("/nonexistent-metrics-loop"), "2026-12-02")
        )


class TestOfflineRun(unittest.TestCase):
    def test_offline_raw_end_to_end_writes_snapshot_and_report(self):
        import os

        with tempfile.TemporaryDirectory() as tmp:
            self.addCleanup(os.chdir, os.getcwd())
            os.chdir(tmp)
            (Path(tmp) / "raw_counts.json").write_text(
                (FIXTURES / "raw_counts.json").read_text(encoding="utf-8"), encoding="utf-8")
            rc = m.main(
                [
                    "--date", "2026-12-02",
                    "--out-dir", tmp,
                    "--offline-raw", str(Path(tmp) / "raw_counts.json"),
                ]
            )
            self.assertEqual(rc, 0)
            snapshot = json.loads(
                (Path(tmp) / "snapshots" / "2026-12-02.json").read_text(encoding="utf-8")
            )
            self.assertEqual(snapshot["totals"]["total"], 30)
            report = (Path(tmp) / "reports" / "2026-12-02.md").read_text(encoding="utf-8")
            self.assertIn("Top repeated rules", report)


if __name__ == "__main__":
    unittest.main()


class TestShareableSummary(unittest.TestCase):
    def setUp(self):
        self.snapshot = build_current_snapshot()
        self.trend = m.compute_trend(self.snapshot, None)
        self.suggestions = m.make_suggestions(
            self.snapshot, self.trend, SUGGESTION_SEVERITIES
        )

    def test_block_carries_versions_totals_and_top_rules(self):
        block = m.shareable_summary(
            self.snapshot, self.trend, self.suggestions,
            tool_version="2.2.0", guide_version="2.2",
        )
        totals = self.snapshot["totals"]
        self.assertIn("slopthreshold 2.2.0", block)
        self.assertIn("guide v2.2", block)
        self.assertIn(f"total {totals['total']}", block)
        self.assertIn("top rules (rule: open/resolved/total):", block)
        self.assertIn("trend: first snapshot", block)

    def test_block_leaks_no_private_data(self):
        block = m.shareable_summary(
            self.snapshot, self.trend, self.suggestions,
            tool_version="2.2.0", guide_version="2.2",
        )
        self.assertNotIn(m.BASE_URL, block)
        for doc in self.snapshot["projects"].values():
            if doc["key"]:
                self.assertNotIn(doc["key"], block)
        self.assertNotIn("editorconfig", block)

    def test_report_embeds_shareable_section(self):
        report = m.render_report(
            self.snapshot, self.trend, self.suggestions,
            tool_version="2.2.0", guide_version="2.2",
        )
        self.assertIn("## Shareable summary", report)
        self.assertIn("slopthreshold metrics - shareable summary", report)
