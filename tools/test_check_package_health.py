import datetime
import os
import pathlib
import tempfile
import unittest
import urllib.error
from unittest import mock

import check_package_health as health
from check_package_health import grade_npm, grade_nuget, parse_props

TODAY = datetime.date(2026, 12, 2)
GH_OK = {"archived": False, "last_commit": "2026-11-01", "open_prs": 3, "unanswered_recent": 0}

def entry(version, published, licence="MIT", tfms=("net8.0",), vulns=None, deprecated=False):
    e = {"version": version, "published": published, "licenseExpression": licence,
         "dependencyGroups": [{"targetFramework": t} for t in tfms], "vulnerabilities": vulns or []}
    if deprecated:
        e["deprecation"] = {"message": "deprecated"}
    return e

class TestNuGetGrading(unittest.TestCase):
    def test_healthy_passes(self):
        v, _r, _ = grade_nuget("1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z")], GH_OK, TODAY, vulns=[])
        self.assertEqual("PASS", v)

    def test_old_release_fails(self):
        v, r, _ = grade_nuget("1.0.0", [entry("1.0.0", "2024-01-01T00:00:00Z")], GH_OK, TODAY)
        self.assertEqual("FAIL", v)
        self.assertTrue(any("ST-DEP-02" in x for x in r))

    def test_warn_band(self):
        v, _r, _ = grade_nuget("1.0.0", [entry("1.0.0", "2025-08-01T00:00:00Z")], GH_OK, TODAY)
        self.assertEqual("WARN", v)

    def test_prerelease_only_fails(self):
        v, _, _ = grade_nuget(None, [entry("1.0.0-beta.1", "2026-10-01T00:00:00Z")], GH_OK, TODAY)
        self.assertEqual("FAIL", v)

    def test_advisory_on_pinned_fails(self):
        entries = [entry("1.0.0", "2026-01-01T00:00:00Z", vulns=[{"advisoryUrl": "https://x/GHSA-1"}]),
                   entry("2.0.0", "2026-10-01T00:00:00Z")]
        v, r, _ = grade_nuget("1.0.0", entries, GH_OK, TODAY)
        self.assertEqual("FAIL", v)
        self.assertTrue(any("GHSA-1" in x for x in r))

    def test_copyleft_fails_but_build_only_warns(self):
        entries = [entry("1.0.0", "2026-10-01T00:00:00Z", licence="LGPL-3.0-only")]
        v, _, _ = grade_nuget("1.0.0", entries, GH_OK, TODAY)
        self.assertEqual("FAIL", v)
        v2, _, _ = grade_nuget("1.0.0", entries, GH_OK, TODAY, build_only=True)
        self.assertEqual("WARN", v2)

    def test_archived_and_stale_commit_fail(self):
        gh = {"archived": True, "last_commit": "2024-06-01", "open_prs": 80, "unanswered_recent": 4}
        v, r, _ = grade_nuget("1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z")], gh, TODAY)
        self.assertEqual("FAIL", v)
        self.assertTrue(any("archived" in x for x in r))
        self.assertTrue(any("open PRs" in x for x in r))

    def test_repo_tfm_net8_package_on_net10_repo_passes(self):
        v, _r, _ = grade_nuget("1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z", tfms=("net8.0",))],
                               GH_OK, TODAY, vulns=[], repo_tfms={"net10.0"})
        self.assertEqual("PASS", v)

    def test_repo_tfm_net11_package_on_net10_repo_fails(self):
        v, r, _ = grade_nuget("1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z", tfms=("net11.0",))],
                              GH_OK, TODAY, vulns=[], repo_tfms={"net10.0"})
        self.assertEqual("FAIL", v)
        self.assertTrue(any("repo target frameworks" in x for x in r))

    def test_multi_tfm_repo_needs_every_target_satisfied(self):
        v, _r, _ = grade_nuget("1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z", tfms=("net9.0",))],
                               GH_OK, TODAY, vulns=[], repo_tfms={"net8.0", "net10.0"})
        self.assertEqual("WARN", v)  # fits net10.0 project; per-project restore decides
        v2, _r2, _ = grade_nuget("1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z", tfms=("net8.0",))],
                                 GH_OK, TODAY, vulns=[], repo_tfms={"net8.0", "net10.0"})
        self.assertEqual("PASS", v2)

    def test_corrupt_github_cache_is_a_miss_not_a_crash(self):
        import check_package_health as health
        with mock.patch.object(health, "_github_cache",
                               return_value={"o/r": {"date": "not-a-date",
                                                     "data": {}}}), \
                mock.patch.object(health, "_fetch_github_live",
                                  return_value={"archived": False}) as live:
            data = health.fetch_github("o", "r")
        self.assertEqual({"archived": False}, data)
        live.assert_called_once()

    def test_no_repo_tfm_framework_unknown_never_fails(self):
        v, r, _ = grade_nuget("1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z", tfms=("net48",))],
                              GH_OK, TODAY, vulns=[], repo_tfms=set())
        self.assertEqual("WARN", v)
        self.assertTrue(any("unchecked" in x for x in r))

    def test_github_403_is_unknown_not_fail(self):
        import urllib.error

        import check_package_health as health
        err = urllib.error.HTTPError("u", 403, "rate", {}, None)
        with mock.patch.object(health, "http_json", side_effect=err), \
                mock.patch.object(health, "_github_cache", return_value={}):
            data = health.fetch_github("o", "r")
        self.assertTrue(data.get("rate_limited"))
        v, _r, _ = grade_nuget("1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z")],
                               data, TODAY, vulns=[])
        self.assertNotEqual("FAIL", v)

    def test_compat_only_tfm_warns(self):
        v, _r, _ = grade_nuget("1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z", tfms=("netstandard2.0",))], GH_OK, TODAY)
        self.assertEqual("WARN", v)

    def test_deprecated_fails(self):
        v, _, _ = grade_nuget("1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z", deprecated=True)], GH_OK, TODAY)
        self.assertEqual("FAIL", v)

class TestNpmGrading(unittest.TestCase):
    def test_npm_healthy(self):
        registry = {"dist-tags": {"latest": "1.2.0"}, "time": {"1.2.0": "2026-09-01T00:00:00Z"}, "license": "MIT"}
        v, _, _ = grade_npm(registry, GH_OK, TODAY, vulns=[])
        self.assertEqual("PASS", v)

    def test_npm_old_fails(self):
        registry = {"dist-tags": {"latest": "1.2.0"}, "time": {"1.2.0": "2023-01-01T00:00:00Z"}, "license": "MIT"}
        v, _, _ = grade_npm(registry, GH_OK, TODAY)
        self.assertEqual("FAIL", v)

class TestPropsParsing(unittest.TestCase):
    def test_parse(self):
        pins = parse_props('<PackageVersion Include="A.B" Version="1.2.3" />')
        self.assertEqual([("A.B", "1.2.3")], pins)

if __name__ == "__main__":
    unittest.main()

class TestBypass(unittest.TestCase):
    def test_valid_bypass_downgrades_fail(self):
        from check_package_health import apply_bypass
        ex = {"rxjs": {"bypass": {"approved": "A", "review": "2027-06-01"}}}
        v, _r = apply_bypass("rxjs", "FAIL", ["old release"], ex, TODAY)
        self.assertEqual("WARN", v)

    def test_expired_bypass_keeps_fail(self):
        from check_package_health import apply_bypass
        ex = {"rxjs": {"bypass": {"approved": "A", "review": "2026-01-01"}}}
        v, _ = apply_bypass("rxjs", "FAIL", ["old release"], ex, TODAY)
        self.assertEqual("FAIL", v)

class TestVulns(unittest.TestCase):
    def test_parse_osv_extracts_fixed_and_cve(self):
        from check_package_health import parse_osv_vulns
        payload = {"vulns": [{"id": "GHSA-5crp-9r3c-p9vr", "aliases": ["CVE-2024-21907"],
                              "database_specific": {"severity": "HIGH"},
                              "affected": [{"ranges": [{"events": [{"introduced": "0"}, {"fixed": "13.0.1"}]}]}]}]}
        vulns = parse_osv_vulns(payload)
        self.assertEqual(1, len(vulns))
        self.assertEqual("CVE-2024-21907", vulns[0]["cve"])
        self.assertEqual("13.0.1", vulns[0]["fixed"])
        self.assertEqual("high", vulns[0]["severity"])

    def test_withdrawn_vulns_skipped(self):
        from check_package_health import parse_osv_vulns
        self.assertEqual([], parse_osv_vulns({"vulns": [{"id": "X", "withdrawn": "2026-01-01"}]}))

    def test_grade_vulns_fails_with_fix_hint(self):
        from check_package_health import grade_vulns
        fails, facts = [], {}
        grade_vulns([{"id": "GHSA-x", "cve": "CVE-1", "severity": "high", "fixed": "2.0.0"}], "1.0.0", fails, facts)
        self.assertIn("fixed in 2.0.0", fails[0])
        self.assertEqual(1, facts["vulns"])


class CsprojScanTests(unittest.TestCase):
    def test_parse_csproj_refs(self):
        import check_package_health as health
        refs = health.parse_csproj_refs(
            '<PackageReference Include="Serilog" Version="4.0.0" />'
            '<PackageReference Include="NoVersion" />'
            '<PackageReference Include="Override" VersionOverride="1.2.3" />')
        self.assertEqual([("Serilog", "4.0.0"), ("Override", "1.2.3")], refs)

    def test_collect_csproj_pins_groups_versions(self):
        import pathlib
        import tempfile

        import check_package_health as health
        root = pathlib.Path(tempfile.mkdtemp())
        (root / "a.csproj").write_text(
            '<PackageReference Include="Serilog" Version="4.0.0" />', encoding="utf-8")
        (root / "sub").mkdir()
        (root / "sub" / "b.csproj").write_text(
            '<PackageReference Include="Serilog" Version="4.1.0" />', encoding="utf-8")
        (root / "bin").mkdir()
        (root / "bin" / "c.csproj").write_text(
            '<PackageReference Include="Ghost" Version="9.9.9" />', encoding="utf-8")
        pins = health.collect_csproj_pins(root)
        self.assertEqual({"Serilog": {"4.0.0", "4.1.0"}}, pins)


class Health404Tests(unittest.TestCase):
    """GC gate 2026-12-08: a nuget.org 404 classifies, never crashes."""

    def _check(self, exc, nuget_config=None):
        import os
        import pathlib
        import tempfile

        import check_package_health as health
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                if nuget_config:
                    pathlib.Path("nuget.config").write_text(
                        nuget_config, encoding="utf-8")
                with mock.patch.object(health, "fetch_nuget",
                                       side_effect=exc):
                    return health.check_nuget_package(
                        "ACIG.Infrastructure.Core", "1.0.0",
                        datetime.date(2026, 12, 9), {})
            finally:
                os.chdir(old)

    def test_404_with_private_source_skips(self):
        import check_package_health as health
        config = ('<configuration><packageSources>'
                  '<add key="acig" value="https://pkgs.dev.azure.com/acig/feed" />'
                  '</packageSources></configuration>')
        _pid, _ver, verdict, reasons, _facts = self._check(
            health.PackageNotFound("x"), config)
        self.assertEqual("SKIP", verdict)
        self.assertIn("private/unlisted", reasons[0])

    def test_404_without_private_source_warns(self):
        import check_package_health as health
        _pid, _ver, verdict, reasons, _facts = self._check(
            health.PackageNotFound("x"))
        self.assertEqual("WARN", verdict)
        self.assertIn("not found on nuget.org", reasons[0])

    def test_repository_path_and_v2_source_are_not_private(self):
        import check_package_health as health
        config = ('<configuration><config>'
                  '<add key="repositoryPath" value="..\\packages" />'
                  '</config><packageSources>'
                  '<add key="nuget.org" value="https://www.nuget.org/api/v2/" />'
                  '</packageSources></configuration>')
        _pid, _ver, verdict, _reasons, _facts = self._check(
            health.PackageNotFound("x"), config)
        self.assertEqual("WARN", verdict)

    def test_disabled_private_source_does_not_count(self):
        import check_package_health as health
        config = ('<configuration><packageSources>'
                  '<add key="acig" value="https://pkgs.dev.azure.com/acig/feed" />'
                  '</packageSources><disabledPackageSources>'
                  '<add key="acig" value="true" />'
                  '</disabledPackageSources></configuration>')
        _pid, _ver, verdict, _reasons, _facts = self._check(
            health.PackageNotFound("x"), config)
        self.assertEqual("WARN", verdict)

    def test_prerelease_only_warns_not_crashes(self):
        import check_package_health as health
        entries = [{"version": "1.0.0-beta.1"}]
        with mock.patch.object(health, "fetch_nuget", return_value=entries):
            _pid, _ver, verdict, reasons, _facts = health.check_nuget_package(
                "Beta.Only", "1.0.0-beta.1", datetime.date(2026, 12, 9), {})
        self.assertEqual("FAIL", verdict)
        self.assertIn("prerelease-only", reasons[0])

    def test_empty_entries_warns_unknown(self):
        import check_package_health as health
        with mock.patch.object(health, "fetch_nuget", return_value=[]):
            _pid, _ver, verdict, reasons, _facts = health.check_nuget_package(
                "Empty.Package", "1.0.0", datetime.date(2026, 12, 9), {})
        self.assertEqual("WARN", verdict)
        self.assertIn("no versions", reasons[0])

    def test_paged_404_is_lookup_failed_not_not_found(self):
        import urllib.error

        import check_package_health as health
        index = {"items": [{"@id": "https://api.nuget.org/page2"}]}
        err = urllib.error.HTTPError("u", 404, "nf", {}, None)
        with (mock.patch.object(health, "http_json",
                                side_effect=[(index, {}), err]),
              self.assertRaises(health.LookupFailed)):
            health.fetch_nuget("Paged.Package")

    def test_uppercase_nuget_org_host_is_public(self):
        import check_package_health as health
        config = ('<configuration><packageSources>'
                  '<add key="nuget.org" value="HTTPS://API.NUGET.ORG/v3/index.json" />'
                  '</packageSources></configuration>')
        _pid, _ver, verdict, _reasons, _facts = self._check(
            health.PackageNotFound("x"), config)
        self.assertEqual("WARN", verdict)

    def test_fetch_nuget_maps_http_404(self):
        import urllib.error

        import check_package_health as health
        err = urllib.error.HTTPError("u", 404, "nf", {}, None)
        with mock.patch.object(health, "http_json", side_effect=err), self.assertRaises(health.PackageNotFound):
            health.fetch_nuget("Nope.Package")

    def test_fetch_nuget_paged_failure_is_lookup_failed(self):
        import urllib.error

        import check_package_health as health
        index = {"items": [{"@id": "https://api.nuget.org/page2"}]}
        err = urllib.error.HTTPError("u", 503, "down", {}, None)
        with mock.patch.object(health, "http_json",
                               side_effect=[(index, {}), err]), self.assertRaises(health.LookupFailed):
            health.fetch_nuget("Paged.Package")

    def test_lookup_failure_is_unknown_warn(self):
        import check_package_health as health
        _pid, _ver, verdict, reasons, _facts = self._check(
            health.LookupFailed("nuget.org HTTP 503"))
        self.assertEqual("WARN", verdict)
        self.assertIn("unknown", reasons[0])

    def test_fetch_nuget_http_500_is_lookup_failed(self):
        import urllib.error

        import check_package_health as health
        err = urllib.error.HTTPError("u", 500, "boom", {}, None)
        with mock.patch.object(health, "http_json", side_effect=err), self.assertRaises(health.LookupFailed):
            health.fetch_nuget("Down.Package")

    def test_fetch_nuget_network_failure_is_lookup_failed(self):
        import urllib.error

        import check_package_health as health
        with mock.patch.object(health, "http_json",
                               side_effect=urllib.error.URLError("down")), self.assertRaises(health.LookupFailed):
            health.fetch_nuget("Down.Package")

    def test_fetch_nuget_non_object_index_is_lookup_failed(self):
        import check_package_health as health
        with mock.patch.object(health, "http_json", return_value=(["nope"], {})), self.assertRaises(health.LookupFailed):
            health.fetch_nuget("Odd.Package")

    def test_fetch_nuget_entry_without_version_is_lookup_failed(self):
        import check_package_health as health
        index = {"items": [{"items": [{"catalogEntry": {"published": "2026-01-01"}}]}]}
        with mock.patch.object(health, "http_json", return_value=(index, {})), self.assertRaises(health.LookupFailed):
            health.fetch_nuget("Odd.Package")

    def test_malformed_nuget_config_is_unknown_not_private(self):
        import check_package_health as health
        _pid, _ver, verdict, _reasons, _facts = self._check(
            health.PackageNotFound("x"), "<configuration><packageSources>")
        self.assertEqual("WARN", verdict)

    def test_clear_with_only_nuget_org_is_not_private(self):
        import check_package_health as health
        config = ('<configuration><packageSources><clear />'
                  '<add key="nuget.org" value="https://api.nuget.org/v3/index.json" />'
                  '</packageSources></configuration>')
        _pid, _ver, verdict, _reasons, _facts = self._check(
            health.PackageNotFound("x"), config)
        self.assertEqual("WARN", verdict)

    def test_local_folder_source_is_private(self):
        import check_package_health as health
        config = ('<configuration><packageSources>'
                  '<add key="local" value="../packages" />'
                  '</packageSources></configuration>')
        _pid, _ver, verdict, _reasons, _facts = self._check(
            health.PackageNotFound("x"), config)
        self.assertEqual("SKIP", verdict)

    def test_npm_404_warns_not_found(self):
        import urllib.error

        import check_package_health as health
        err = urllib.error.HTTPError("u", 404, "nf", {}, None)
        with mock.patch.object(health, "http_json", side_effect=err):
            _name, _ver, verdict, reasons, _facts = health._check_npm_dependency(
                "nope-pkg", "^1.0.0", TODAY, {})
        self.assertEqual("WARN", verdict)
        self.assertIn("not found on npm", reasons[0])

    def test_npm_http_500_warns_unknown(self):
        import urllib.error

        import check_package_health as health
        err = urllib.error.HTTPError("u", 500, "boom", {}, None)
        with mock.patch.object(health, "http_json", side_effect=err):
            _name, _ver, verdict, reasons, _facts = health._check_npm_dependency(
                "down-pkg", "^1.0.0", TODAY, {})
        self.assertEqual("WARN", verdict)
        self.assertIn("HTTP 500", reasons[0])

    def test_npm_network_failure_warns_unknown(self):
        import urllib.error

        import check_package_health as health
        with mock.patch.object(health, "http_json",
                               side_effect=urllib.error.URLError("down")):
            _name, _ver, verdict, reasons, _facts = health._check_npm_dependency(
                "down-pkg", "^1.0.0", TODAY, {})
        self.assertEqual("WARN", verdict)
        self.assertIn("unknown", reasons[0])

    def test_fetch_nuget_paged_page_success(self):
        import check_package_health as health
        index = {"items": [{"@id": "https://api.nuget.org/page2"}]}
        page = {"items": [{"catalogEntry": {"version": "1.0.0"}}]}
        with mock.patch.object(health, "http_json",
                               side_effect=[(index, {}), (page, {})]):
            entries = health.fetch_nuget("Paged.Package")
        self.assertEqual(["1.0.0"], [e["version"] for e in entries])


class FreshReviewFixHealthTests(unittest.TestCase):
    """Regressions from the 2026-12-08 fresh-session review of PR #58."""

    def test_parse_csproj_refs_all_forms(self):
        import check_package_health as health
        refs = health.parse_csproj_refs(
            '<Project><ItemGroup>'
            '<PackageReference Version="1.0.0" Include="AttrFirst" />'
            "<PackageReference Include='Single' Version='2.0.0' />"
            '<PackageReference Include="Elem"><Version>3.0.0</Version></PackageReference>'
            '<PackageReference Update="Upd" Version="4.0.0" />'
            '<PackageReference Include="Both" Version="1.0.0" VersionOverride="2.0.0" />'
            '</ItemGroup></Project>')
        self.assertEqual(
            [("AttrFirst", "1.0.0"), ("Single", "2.0.0"), ("Elem", "3.0.0"),
             ("Upd", "4.0.0"), ("Both", "2.0.0")], refs)

    def test_parse_props_element_form(self):
        import check_package_health as health
        pins = health.parse_props(
            '<Project><ItemGroup>'
            '<PackageVersion Include="Serilog"><Version>4.0.0</Version></PackageVersion>'
            '</ItemGroup></Project>')
        self.assertEqual([("Serilog", "4.0.0")], pins)

    def test_parse_malformed_xml_yields_no_refs(self):
        import check_package_health as health
        self.assertEqual([], health.parse_csproj_refs(
            '<PackageReference Include="Broken"'))
        self.assertEqual([], health.parse_props("not xml at all <<<"))

    def test_parse_element_version_whitespace(self):
        import check_package_health as health
        refs = health.parse_csproj_refs(
            '<Project>'
            '<PackageReference Include="Pad"><Version> 1.0.0 </Version></PackageReference>'
            '<PackageReference Include="Empty"><Version></Version></PackageReference>'
            '<PackageReference Include="Blank"><Version> </Version></PackageReference>'
            '</Project>')
        self.assertEqual([("Pad", "1.0.0")], refs)

    def test_collect_pins_case_insensitive(self):
        import pathlib
        import tempfile

        import check_package_health as health
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "a.csproj").write_text(
                '<Project><PackageReference Include="Serilog" Version="4.0.0" /></Project>',
                encoding="utf-8")
            (root / "b.csproj").write_text(
                '<Project><PackageReference Include="serilog" Version="4.0.0" /></Project>',
                encoding="utf-8")
            self.assertEqual({"Serilog": {"4.0.0"}}, health.collect_csproj_pins(root))

    def test_drift_becomes_warn_result(self):
        import datetime
        import pathlib
        import tempfile
        import types

        import check_package_health as health
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "a.csproj").write_text(
                '<Project><PackageReference Include="Serilog" Version="4.0.0" /></Project>',
                encoding="utf-8")
            (root / "b.csproj").write_text(
                '<Project><PackageReference Include="Serilog" Version="4.1.0" /></Project>',
                encoding="utf-8")
            args = types.SimpleNamespace(scan_csproj=str(root))
            results = []
            with mock.patch.object(
                    health, "check_nuget_package",
                    side_effect=lambda pid, ver, today, ex, *a: (pid, ver, "PASS", [], {})):
                health._collect_csproj_results(
                    args, datetime.date(2026, 12, 8), {}, results)
            warns = [r for r in results if r[2] == "WARN"]
            self.assertEqual(1, len(warns))
            self.assertIn("version drift", warns[0][3][0])


class CacheAndTfmTests(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self.tmp = tempfile.mkdtemp()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, self._cwd)

    def test_cache_store_roundtrip(self):
        health._github_cache_store("o/r", {"archived": False})
        cache = health._github_cache()
        self.assertEqual({"archived": False}, cache["o/r"]["data"])
        self.assertTrue(
            (pathlib.Path(self.tmp) / ".slopthreshold"
             / "health-cache.json").is_file())

    def test_cache_store_ends_with_final_newline(self):
        # ST-FMT-16: the cache is a text file in the scanned tree, so
        # its own writer must end it with exactly one newline.
        health._github_cache_store("o/r", {"archived": False})
        raw = (pathlib.Path(self.tmp) / ".slopthreshold"
               / "health-cache.json").read_bytes()
        self.assertTrue(raw.endswith(b"\n"))
        self.assertFalse(raw.endswith(b"\n\n"))

    def test_cache_path_escape_refused(self):
        with mock.patch.object(health, "CACHE_PATH",
                               pathlib.Path("../evil.json")), \
                self.assertRaises(OSError):
            health._cache_path()

    def test_fetch_github_cache_only_unknown(self):
        with mock.patch.dict(os.environ, {"ZH_HEALTH_CACHE_ONLY": "1"}):
            data = health.fetch_github("o", "r")
        self.assertIn("cache-only", data["error"])
        self.assertIsNone(data["archived"])

    def test_http_error_stages(self):
        exc = urllib.error.HTTPError("u", 404, "nf", None, None)
        data = {}
        health._github_http_error(data, exc, "lookup")
        self.assertEqual("github repo lookup failed: HTTP 404",
                         data["error"])
        data = {}
        health._github_http_error(data, exc, "enrichment")
        self.assertIn("enrichment incomplete", data["error"])
        limited = urllib.error.HTTPError("u", 429, "rl", None, None)
        data = {}
        health._github_http_error(data, limited, "lookup")
        self.assertTrue(data["rate_limited"])

    def test_tfm_version_families(self):
        self.assertEqual(("modern", (8, 0)), health._tfm_version("net8.0"))
        self.assertEqual(("core", (3, 1)),
                         health._tfm_version("netcoreapp3.1"))
        self.assertEqual(("framework", (4, 8)),
                         health._tfm_version("net48"))
        self.assertEqual(("standard", (2, 0)),
                         health._tfm_version("netstandard2.0"))
        self.assertIsNone(health._tfm_version("monoandroid"))

    def test_tfm_satisfies_platform_and_family(self):
        self.assertTrue(health._tfm_satisfies("net8.0", "net10.0"))
        self.assertFalse(health._tfm_satisfies("net10.0", "net8.0"))
        self.assertFalse(
            health._tfm_satisfies("net8.0-windows", "net8.0"))
        self.assertFalse(health._tfm_satisfies("net48", "net8.0"))
        self.assertFalse(health._tfm_satisfies("unknown", "net8.0"))

    def test_grade_partial_repo_coverage_warns(self):
        v, r, _ = grade_nuget(
            "1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z",
                            tfms=("net8.0",))],
            GH_OK, TODAY, vulns=[], repo_tfms={"net8.0", "net48"})
        self.assertEqual("WARN", v)
        self.assertTrue(any("not on all repo" in x for x in r))

    def test_grade_no_repo_coverage_fails(self):
        v, r, _ = grade_nuget(
            "1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z",
                            tfms=("net10.0",))],
            GH_OK, TODAY, vulns=[], repo_tfms={"net8.0"})
        self.assertEqual("FAIL", v)
        self.assertTrue(any("does not run" in x for x in r))

    def test_grade_compat_only_with_repo_warns(self):
        v, r, _ = grade_nuget(
            "1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z",
                            tfms=("netstandard2.0",))],
            GH_OK, TODAY, vulns=[], repo_tfms={"net48"})
        self.assertEqual("WARN", v)
        self.assertTrue(any("compatibility-only" in x for x in r))

    def test_repo_tfms_scan(self):
        proj = pathlib.Path(self.tmp) / "app.csproj"
        proj.write_text(
            "<Project><PropertyGroup>"
            "<TargetFrameworks>net8.0;net10.0</TargetFrameworks>"
            "</PropertyGroup></Project>", encoding="utf-8")
        broken = pathlib.Path(self.tmp) / "broken.csproj"
        broken.write_text("<Project><bad", encoding="utf-8")
        self.assertEqual({"net8.0", "net10.0"},
                         health.discover_repo_tfms(self.tmp))


class HealthRobustnessTests(unittest.TestCase):
    """2026-12-16 adoption report: metadata None rows + a traceback
    FAIL. Malformed/unreachable registry data is unknown (WARN),
    never a crash and never printed as None."""

    def test_missing_published_warns_not_crashes(self):
        entries = [{"version": "1.0.0", "licenseExpression": "MIT",
                    "dependencyGroups": [{"targetFramework": "net8.0"}]}]
        verdict, reasons, facts = grade_nuget(
            "1.0.0", entries, GH_OK, TODAY, vulns=[])
        self.assertEqual("WARN", verdict)
        self.assertTrue(any("release date missing" in r for r in reasons))
        self.assertEqual("unknown", facts["last_release"])

    def test_unlisted_1900_published_is_unknown_not_ancient(self):
        verdict, reasons, _facts = grade_nuget(
            "1.0.0", [entry("1.0.0", "1900-01-01T00:00:00Z")],
            GH_OK, TODAY, vulns=[])
        self.assertEqual("WARN", verdict)
        self.assertFalse(any("months old" in r for r in reasons))

    def test_string_repository_and_malformed_groups_do_not_crash(self):
        entries = [{"version": "1.0.0", "published": "2026-10-01T00:00:00Z",
                    "licenseExpression": "MIT", "repository": "https://github.com/o/r",
                    "dependencyGroups": ["junk", {"targetFramework": None}],
                    "vulnerabilities": ["junk"]}]
        with mock.patch.object(health, "fetch_nuget", return_value=entries), \
                mock.patch.object(health, "fetch_nuspec_facts", return_value={}), \
                mock.patch.object(health, "fetch_github", return_value=GH_OK), \
                mock.patch.object(health, "fetch_osv", return_value=[]):
            _pid, _ver, verdict, _reasons, _facts = health.check_nuget_package(
                "Odd.Package", "1.0.0", TODAY, {})
        self.assertIn(verdict, ("PASS", "WARN"))

    def test_grading_exception_is_warn_not_traceback(self):
        entries = [entry("1.0.0", "2026-10-01T00:00:00Z")]
        with mock.patch.object(health, "fetch_nuget", return_value=entries), \
                mock.patch.object(health, "fetch_osv",
                                  side_effect=RuntimeError("boom")):
            _pid, _ver, verdict, reasons, _facts = health.check_nuget_package(
                "Boom.Package", "1.0.0", TODAY, {})
        self.assertEqual("WARN", verdict)
        self.assertIn("unknown", reasons[0])

    def test_lookup_failure_grades_from_cache(self):
        entries = [entry("1.0.0", "2026-10-01T00:00:00Z")]
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                health._github_cache_store("nuget:cached.package", entries)
                with mock.patch.object(
                        health, "fetch_nuget",
                        side_effect=health.LookupFailed("down")), \
                        mock.patch.object(health, "fetch_nuspec_facts",
                                          return_value={}), \
                        mock.patch.object(health, "fetch_osv", return_value=[]):
                    _pid, _ver, verdict, reasons, facts = \
                        health.check_nuget_package(
                            "Cached.Package", "1.0.0", TODAY, {})
            finally:
                os.chdir(old)
        self.assertEqual("WARN", verdict)  # PASS downgraded: stale metadata
        self.assertTrue(any("cached metadata" in r for r in reasons))
        self.assertEqual("1.0.0", facts["latest"])

    def test_cache_only_without_cache_warns_without_network(self):
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                with mock.patch.dict(os.environ,
                                     {"ZH_HEALTH_CACHE_ONLY": "1"}), \
                        mock.patch.object(health, "fetch_nuget") as fetch:
                    _pid, _ver, verdict, reasons, _facts = \
                        health.check_nuget_package(
                            "Uncached.Package", "1.0.0", TODAY, {})
            finally:
                os.chdir(old)
        self.assertEqual("WARN", verdict)
        self.assertIn("unknown", reasons[0])
        fetch.assert_not_called()

    def test_print_result_never_shows_none(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            health._print_result("Pkg", None, "WARN", ["unknown"], {})
        self.assertNotIn("None", out.getvalue())
        self.assertIn("unknown", out.getvalue())
