"""Fetcher, OSV, evidence, bypass and main-flow coverage for the health gate.
All network access is mocked. Unittest style."""

import contextlib
import datetime
import gzip
import io
import json
import os
import pathlib
import sys
import tempfile
import typing
import unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import check_package_health as health  # noqa: E402

TODAY = datetime.date(2026, 12, 2)
GH_OK = {"archived": False, "last_commit": "2026-11-01", "open_prs": 3, "unanswered_recent": 0}


class FakeResp:
    def __init__(self, payload, headers=None):
        self._raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.headers = headers or {}

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class HttpJsonTests(unittest.TestCase):
    def test_plain_json(self):
        with mock.patch.object(health, "open_https", return_value=FakeResp({"a": 1}, {"Link": "x"})):
            data, headers = health.http_json("https://x.test/")
        self.assertEqual(data, {"a": 1})
        self.assertEqual(headers, {"Link": "x"})

    def test_gzip_payload(self):
        raw = gzip.compress(json.dumps({"b": 2}).encode())
        with mock.patch.object(health, "open_https", return_value=FakeResp(raw)):
            data, _ = health.http_json("https://x.test/")
        self.assertEqual(data, {"b": 2})

    def test_gh_headers_token(self):
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "t"}, clear=True):
            self.assertEqual(health.gh_headers(), {"Authorization": "Bearer t"})
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(health.gh_headers(), {})

    def test_parse_github_repo(self):
        self.assertEqual(health.parse_github_repo("https://github.com/Owner/Repo.git"), ("Owner", "Repo"))
        self.assertEqual(health.parse_github_repo("git@github.com:Owner/Repo"), ("Owner", "Repo"))
        self.assertIsNone(health.parse_github_repo("https://example.com/x"))
        self.assertIsNone(health.parse_github_repo(""))
        self.assertIsNone(health.parse_github_repo(None))


class FetchGithubTests(unittest.TestCase):
    def setUp(self):
        import os
        os.environ["ZH_HEALTH_NO_CACHE"] = "1"
        self.addCleanup(os.environ.pop, "ZH_HEALTH_NO_CACHE", None)
    def test_full_enrichment(self):
        calls = []

        def fake(url, headers=None):
            calls.append(url)
            if url.endswith("/repos/o/r"):
                return {"archived": False}, {}
            if "/commits" in url:
                return [{"commit": {"committer": {"date": "2026-11-20T00:00:00Z"}}}], {}
            if "/pulls" in url:
                return [], {"Link": '<https://api.github.com/x?page=7>; rel="last"'}
            return [{"created_at": "2026-01-01T00:00:00Z", "comments": 0},
                    {"created_at": "2026-01-01T00:00:00Z", "comments": 2},
                    {"created_at": "2026-01-01T00:00:00Z", "comments": 0, "pull_request": {}}], {}

        with mock.patch.object(health, "http_json", side_effect=fake):
            data = health.fetch_github("o", "r")
        self.assertEqual(data["last_commit"], "2026-11-20")
        self.assertEqual(data["open_prs"], 7)
        self.assertEqual(data["unanswered_recent"], 1)

    def test_repo_lookup_failure(self):
        with mock.patch.object(health, "http_json", side_effect=RuntimeError("boom")):
            data = health.fetch_github("o", "r")
        self.assertIn("error", data)

    def test_enrichment_failure_leaves_none(self):
        def fake(url, headers=None):
            if url.endswith("/repos/o/r"):
                return {"archived": True}, {}
            raise RuntimeError("nope")

        with mock.patch.object(health, "http_json", side_effect=fake):
            data = health.fetch_github("o", "r")
        self.assertTrue(data["archived"])
        self.assertIsNone(data["last_commit"])


class FetchNugetTests(unittest.TestCase):
    def test_inline_and_paged_items(self):
        index = {"items": [{"items": [{"catalogEntry": {"version": "1.0.0"}}]},
                           {"@id": "https://page2"}]}

        def fake(url, headers=None):
            if url == "https://page2":
                return {"items": [{"catalogEntry": {"version": "2.0.0"}}]}, {}
            return index, {}

        with mock.patch.object(health, "http_json", side_effect=fake):
            entries = health.fetch_nuget("Pkg")
        self.assertEqual([e["version"] for e in entries], ["1.0.0", "2.0.0"])


class OsvTests(unittest.TestCase):
    PAYLOAD: typing.ClassVar = {"vulns": [
        {"id": "GHSA-1", "aliases": ["CVE-2026-1"], "summary": "bad thing",
         "database_specific": {"severity": "HIGH"},
         "affected": [{"ranges": [{"events": [{"introduced": "0"}, {"fixed": "2.0.0"}]}]}]},
        {"id": "GHSA-2", "severity": [{"score": "CVSS:3.1/AV:N"}]},
        {"id": "GHSA-3", "severity": [{"score": "7.5"}]},
        {"id": "GHSA-4", "withdrawn": "2026-01-01"},
        {"id": "GHSA-5"},
    ]}

    def test_parse_osv_vulns(self):
        vulns = health.parse_osv_vulns(self.PAYLOAD)
        self.assertEqual(len(vulns), 4)
        self.assertEqual(vulns[0]["cve"], "CVE-2026-1")
        self.assertEqual(vulns[0]["severity"], "high")
        self.assertEqual(vulns[0]["fixed"], "2.0.0")
        self.assertEqual(vulns[1]["severity"], "see advisory")
        self.assertEqual(vulns[2]["severity"], "7.5")
        self.assertEqual(vulns[3]["severity"], "unknown")

    def test_parse_osv_empty(self):
        self.assertEqual(health.parse_osv_vulns(None), [])
        self.assertEqual(health.parse_osv_vulns({}), [])

    def test_fetch_osv_success(self):
        with mock.patch.object(health, "open_https", return_value=FakeResp({"vulns": []})):
            self.assertEqual(health.fetch_osv("NuGet", "P", "1.0.0"), [])

    def test_fetch_osv_unreachable_returns_none(self):
        with mock.patch.object(health, "open_https", side_effect=OSError("down")):
            self.assertIsNone(health.fetch_osv("NuGet", "P", "1.0.0"))

    def test_grade_vulns(self):
        fails, facts = [], {}
        health.grade_vulns([{"id": "GHSA-1", "cve": "CVE-1", "severity": "high", "fixed": "2.0.0"},
                            {"id": "GHSA-2", "cve": None, "severity": "low", "fixed": None}],
                           "1.0.0", fails, facts)
        self.assertEqual(facts["vulns"], 2)
        self.assertIn("fixed in 2.0.0", fails[0])
        self.assertIn("no fix published", fails[1])


class GradeGithubTests(unittest.TestCase):
    def test_no_repo_warns(self):
        fails, warns, facts = [], [], {}
        health.grade_github(None, TODAY, fails, warns, facts)
        self.assertTrue(warns)

    def test_error_warns(self):
        fails, warns, facts = [], [], {}
        health.grade_github({"error": "lookup failed"}, TODAY, fails, warns, facts)
        self.assertEqual(warns, ["lookup failed"])

    def test_commit_age_bands(self):
        for commit, expect_fail, expect_warn in [("2024-01-01", True, False), ("2026-03-01", False, True), ("2026-11-01", False, False)]:
            fails, warns, facts = [], [], {}
            health.grade_github({"archived": False, "last_commit": commit, "open_prs": 0, "unanswered_recent": 0},
                                TODAY, fails, warns, facts)
            self.assertEqual(bool(fails), expect_fail, commit)
            self.assertEqual(bool(warns), expect_warn, commit)


class NpmGradeTests(unittest.TestCase):
    def registry(self, licence="MIT", published="2026-10-01T00:00:00Z"):
        return {"dist-tags": {"latest": "3.0.0"}, "time": {"3.0.0": published},
                "license": licence, "versions": {"3.0.0": {"license": licence}}}

    def test_healthy(self):
        v, _r, _facts = health.grade_npm(self.registry(), GH_OK, TODAY, pinned_version="3.0.0", vulns=[])
        self.assertEqual(v, "PASS")

    def test_missing_licence_warns(self):
        reg = self.registry(licence="")
        v, _r, _ = health.grade_npm(reg, GH_OK, TODAY, vulns=[])
        self.assertEqual(v, "WARN")

    def test_copyleft_fails(self):
        v, _r, _ = health.grade_npm(self.registry(licence="GPL-3.0"), GH_OK, TODAY, vulns=[])
        self.assertEqual(v, "FAIL")

    def test_osv_unavailable_warns(self):
        v, r, _ = health.grade_npm(self.registry(), GH_OK, TODAY, vulns=None)
        self.assertEqual(v, "WARN")
        self.assertTrue(any("OSV unavailable" in x for x in r))

    def test_vuln_fails(self):
        vulns = [{"id": "GHSA-9", "cve": None, "severity": "high", "fixed": "3.0.1"}]
        v, _r, _ = health.grade_npm(self.registry(), GH_OK, TODAY, pinned_version="3.0.0", vulns=vulns)
        self.assertEqual(v, "FAIL")

    def test_no_latest_version(self):
        v, _r, _facts = health.grade_npm({}, GH_OK, TODAY, vulns=[])
        self.assertEqual(v, "WARN")  # licence missing

    def test_npm_pinned_version(self):
        self.assertEqual(health._npm_pinned_version("^1.2.3"), "1.2.3")
        self.assertEqual(health._npm_pinned_version(">=2.0.0 <3.0.0"), "2.0.0")
        self.assertIsNone(health._npm_pinned_version(""))

    def test_npm_vulns_gate(self):
        with mock.patch.object(health, "fetch_osv", return_value=[]):
            self.assertEqual(health._npm_vulns("pkg", "1.2.3"), [])
        self.assertIsNone(health._npm_vulns("pkg", "latest"))
        self.assertIsNone(health._npm_vulns("pkg", None))


class BypassTests(unittest.TestCase):
    def test_valid_bypass_downgrades(self):
        ex = {"P": {"bypass": {"approved": "Hassan Ragai", "review": "2027-06-01"}}}
        v, _r = health.apply_bypass("P", "FAIL", ["old"], ex, TODAY)
        self.assertEqual(v, "WARN")

    def test_expired_bypass_stands(self):
        ex = {"P": {"bypass": {"approved": "Hassan Ragai", "review": "2026-01-01"}}}
        v, r = health.apply_bypass("P", "FAIL", ["old"], ex, TODAY)
        self.assertEqual(v, "FAIL")
        self.assertTrue(any("expired" in x for x in r))

    def test_bypass_needs_approver_and_date(self):
        v, _ = health.apply_bypass("P", "FAIL", [], {"P": {"bypass": {"review": "2027-01-01"}}}, TODAY)
        self.assertEqual(v, "FAIL")
        v, _ = health.apply_bypass("P", "FAIL", [], {"P": {"bypass": {"approved": "X", "review": "soon"}}}, TODAY)
        self.assertEqual(v, "FAIL")

    def test_non_fail_untouched(self):
        v, r = health.apply_bypass("P", "WARN", ["w"], {"P": {"bypass": {}}}, TODAY)
        self.assertEqual((v, r), ("WARN", ["w"]))


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self.tmp = tempfile.mkdtemp()
        os.chdir(self.tmp)

    def tearDown(self):
        os.chdir(self._cwd)

    def test_write_evidence_inserts_and_replaces(self):
        props = pathlib.Path("Directory.Packages.props")
        props.write_text('<Project>\n  <PackageVersion Include="Newtonsoft.Json" Version="13.0.3" />\n</Project>\n', encoding="utf-8")
        results = [("Newtonsoft.Json", "13.0.3", "PASS", {"last_release": "2023-03-08", "last_commit": "2026-01-01", "licence": "MIT"})]
        health.write_evidence("Directory.Packages.props", results, TODAY)
        text = props.read_text(encoding="utf-8")
        self.assertIn("checked 2026-12-02", text)
        health.write_evidence("Directory.Packages.props", results, TODAY)
        self.assertEqual(props.read_text(encoding="utf-8").count("checked 2026-12-02"), 1)

    def test_write_evidence_missing_package_warns(self):
        props = pathlib.Path("Directory.Packages.props")
        props.write_text("<Project />\n", encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            health.write_evidence("Directory.Packages.props", [("Nope", "1.0.0", "PASS", {})], TODAY)
        self.assertIn("could not place", buf.getvalue())

    def test_load_exemptions_nested_relative_path(self):
        # Regression: resolve_under joins relative paths onto the root,
        # so passing base / "health-gate.json" doubled the directory
        # and exemptions silently never loaded for nested pack paths.
        with tempfile.TemporaryDirectory() as td:
            pack = pathlib.Path(td) / "packs" / "frontend-lint-pack"
            pack.mkdir(parents=True)
            (pack / "health-gate.json").write_text(
                '{"exemptions": {"rxjs": {"bypass": {"approved": "H", "review": "2027-06-01"}}}}',
                encoding="utf-8")
            cwd = os.getcwd()
            os.chdir(td)
            try:
                loaded = health.load_exemptions("packs/frontend-lint-pack/package.json")
            finally:
                os.chdir(cwd)
            self.assertEqual(loaded["rxjs"]["bypass"]["review"], "2027-06-01")

    def test_load_exemptions(self):
        self.assertEqual(health.load_exemptions(None), {})
        pathlib.Path("health-gate.json").write_text(json.dumps({"exemptions": {"P": {"buildOnly": True}}}), encoding="utf-8")
        self.assertEqual(health.load_exemptions("Directory.Packages.props"), {"P": {"buildOnly": True}})


class NuspecAndCheckTests(unittest.TestCase):
    def test_nuspec_facts(self):
        xml = ('<package><metadata><repository type="git" url="https://github.com/o/r" />'
               '<license type="expression">MIT</license></metadata></package>')
        with mock.patch.object(health, "open_https", return_value=FakeResp(xml.encode())):
            facts = health.fetch_nuspec_facts("P", "1.0.0")
        self.assertEqual(facts, {"repository": "https://github.com/o/r", "licence": "MIT"})

    def test_nuspec_licence_file_and_failure(self):
        xml = '<package><metadata><license type="file">LICENSE.txt</license></metadata></package>'
        with mock.patch.object(health, "open_https", return_value=FakeResp(xml.encode())):
            self.assertEqual(health.fetch_nuspec_facts("P", "1.0.0")["licence"], "file")
        with mock.patch.object(health, "open_https", side_effect=OSError("x")):
            self.assertEqual(health.fetch_nuspec_facts("P", "1.0.0"), {})

    def test_check_nuget_package(self):
        entries = [{"version": "1.0.0", "published": "2026-10-01T00:00:00Z", "licenseExpression": "",
                    "dependencyGroups": [{"targetFramework": "net8.0"}], "vulnerabilities": []}]
        with mock.patch.object(health, "fetch_nuget", return_value=entries), \
             mock.patch.object(health, "fetch_nuspec_facts", return_value={"repository": "https://github.com/o/r", "licence": "MIT"}), \
             mock.patch.object(health, "fetch_github", return_value=GH_OK), \
             mock.patch.object(health, "fetch_osv", return_value=[]):
            pid, _version, verdict, _reasons, facts = health.check_nuget_package("P", "1.0.0", TODAY, {})
        self.assertEqual((pid, verdict), ("P", "PASS"))
        self.assertEqual(facts["licence"], "MIT")

    def test_check_npm_dependency(self):
        registry = {"dist-tags": {"latest": "1.0.0"}, "time": {"1.0.0": "2026-10-01T00:00:00Z"},
                    "license": "MIT", "repository": {"url": "https://github.com/o/r"}}
        with mock.patch.object(health, "http_json", return_value=(registry, {})), \
             mock.patch.object(health, "fetch_github", return_value=GH_OK), \
             mock.patch.object(health, "fetch_osv", return_value=[]):
            name, _version, verdict, _reasons, _facts = health._check_npm_dependency("pkg", "^1.0.0", TODAY, {})
        self.assertEqual((name, verdict), ("pkg", "PASS"))


class MainTests(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self.tmp = tempfile.mkdtemp()
        os.chdir(self.tmp)

    def tearDown(self):
        os.chdir(self._cwd)

    def test_main_props_and_package(self):
        pathlib.Path("Directory.Packages.props").write_text(
            '<Project>\n  <PackageVersion Include="Newtonsoft.Json" Version="13.0.3" />\n'
            '  <PackageVersion Include="ZhEaIsNsAaBn.LayerResponse" Version="0.9.0" />\n</Project>\n', encoding="utf-8")
        ok = ("Newtonsoft.Json", "13.0.3", "PASS", [], {"latest": "13.0.3", "last_release": "2023-03-08", "licence": "MIT", "vulns": 0})
        with mock.patch.object(health, "check_nuget_package", return_value=ok):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = health.main(["--props", "Directory.Packages.props", "--today", "2026-12-02", "--write-evidence"])
        self.assertEqual(code, 0)
        self.assertIn("SKIP ZhEaIsNsAaBn.LayerResponse", buf.getvalue())
        self.assertIn("Evidence comments written", buf.getvalue())

    def test_main_fail_exit(self):
        bad = ("P", "1.0.0", "FAIL", ["old"], {"latest": "1.0.0", "last_release": "2020-01-01", "licence": "MIT", "vulns": 0})
        with mock.patch.object(health, "check_nuget_package", return_value=bad), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(health.main(["--package", "P@1.0.0"]), 1)

    def test_main_npm(self):
        pathlib.Path("package.json").write_text(json.dumps({"dependencies": {"a": "^1.0.0"}, "devDependencies": {"b": "~2.0.0"}}), encoding="utf-8")
        ok = ("a", "1.0.0", "PASS", [], {"latest": "1.0.0", "licence": "MIT"})
        with mock.patch.object(health, "_check_npm_dependency", return_value=ok), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(health.main(["--npm", "package.json"]), 0)


if __name__ == "__main__":
    unittest.main()
