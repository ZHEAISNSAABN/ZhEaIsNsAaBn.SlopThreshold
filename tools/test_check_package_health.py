import datetime
import unittest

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
        v, r, _ = grade_nuget("Pkg", "1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z")], GH_OK, TODAY)
        self.assertEqual("PASS", v)

    def test_old_release_fails(self):
        v, r, _ = grade_nuget("Pkg", "1.0.0", [entry("1.0.0", "2024-01-01T00:00:00Z")], GH_OK, TODAY)
        self.assertEqual("FAIL", v)
        self.assertTrue(any("SG-DEP-02" in x for x in r))

    def test_warn_band(self):
        v, r, _ = grade_nuget("Pkg", "1.0.0", [entry("1.0.0", "2025-08-01T00:00:00Z")], GH_OK, TODAY)
        self.assertEqual("WARN", v)

    def test_prerelease_only_fails(self):
        v, _, _ = grade_nuget("Pkg", None, [entry("1.0.0-beta.1", "2026-10-01T00:00:00Z")], GH_OK, TODAY)
        self.assertEqual("FAIL", v)

    def test_advisory_on_pinned_fails(self):
        entries = [entry("1.0.0", "2026-01-01T00:00:00Z", vulns=[{"advisoryUrl": "https://x/GHSA-1"}]),
                   entry("2.0.0", "2026-10-01T00:00:00Z")]
        v, r, _ = grade_nuget("Pkg", "1.0.0", entries, GH_OK, TODAY)
        self.assertEqual("FAIL", v)
        self.assertTrue(any("GHSA-1" in x for x in r))

    def test_copyleft_fails_but_build_only_warns(self):
        entries = [entry("1.0.0", "2026-10-01T00:00:00Z", licence="LGPL-3.0-only")]
        v, _, _ = grade_nuget("Pkg", "1.0.0", entries, GH_OK, TODAY)
        self.assertEqual("FAIL", v)
        v2, _, _ = grade_nuget("Pkg", "1.0.0", entries, GH_OK, TODAY, build_only=True)
        self.assertEqual("WARN", v2)

    def test_archived_and_stale_commit_fail(self):
        gh = {"archived": True, "last_commit": "2024-06-01", "open_prs": 80, "unanswered_recent": 4}
        v, r, _ = grade_nuget("Pkg", "1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z")], gh, TODAY)
        self.assertEqual("FAIL", v)
        self.assertTrue(any("archived" in x for x in r))
        self.assertTrue(any("open PRs" in x for x in r))

    def test_compat_only_tfm_warns(self):
        v, r, _ = grade_nuget("Pkg", "1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z", tfms=("netstandard2.0",))], GH_OK, TODAY)
        self.assertEqual("WARN", v)

    def test_deprecated_fails(self):
        v, _, _ = grade_nuget("Pkg", "1.0.0", [entry("1.0.0", "2026-10-01T00:00:00Z", deprecated=True)], GH_OK, TODAY)
        self.assertEqual("FAIL", v)

class TestNpmGrading(unittest.TestCase):
    def test_npm_healthy(self):
        registry = {"dist-tags": {"latest": "1.2.0"}, "time": {"1.2.0": "2026-09-01T00:00:00Z"}, "license": "MIT"}
        v, _, _ = grade_npm("pkg", registry, GH_OK, TODAY)
        self.assertEqual("PASS", v)

    def test_npm_old_fails(self):
        registry = {"dist-tags": {"latest": "1.2.0"}, "time": {"1.2.0": "2023-01-01T00:00:00Z"}, "license": "MIT"}
        v, _, _ = grade_npm("pkg", registry, GH_OK, TODAY)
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
        v, r = apply_bypass("rxjs", "FAIL", ["old release"], ex, TODAY)
        self.assertEqual("WARN", v)

    def test_expired_bypass_keeps_fail(self):
        from check_package_health import apply_bypass
        ex = {"rxjs": {"bypass": {"approved": "A", "review": "2026-01-01"}}}
        v, _ = apply_bypass("rxjs", "FAIL", ["old release"], ex, TODAY)
        self.assertEqual("FAIL", v)
