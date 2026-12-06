"""Tests for tools/pr_comment.py (gate comment rendering + upsert)."""
import json
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import pr_comment

MANIFEST = {
    "project": {"commit": "abc1234567890", "version": "2.1.0"},
    "reports": [
        {"slug": "unit-tests", "title": "Tool unit tests", "status": "pass", "summary": "162 passed"},
        {"slug": "drift", "title": "Sonar profile drift vs pack", "status": "fail", "summary": "3 material"},
    ],
    "coverage": {"percent": 74.0, "threshold": 80},
}


def test_render_failing_gate():
    body = pr_comment.render_comment(MANIFEST, sonar=None, codeql=None,
                                     reports_url="https://example.test/reports/")
    assert pr_comment.MARKER in body
    assert "Gate failing" in body
    assert "\u274c FAIL" in body
    assert "\u2705 PASS" in body
    assert "74.0%" in body
    assert "not fetched" in body
    assert "https://example.test/reports/" in body


def test_render_passing_with_sonar_and_codeql():
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["reports"][1]["status"] = "pass"
    sonar = {"alert_status": "OK", "bugs": "0", "vulnerabilities": "2",
             "code_smells": "9", "coverage": "91.0", "new_violations": "0"}
    body = pr_comment.render_comment(manifest, sonar=sonar,
                                     codeql=("0 errors, 1 warning", [{"level": "warning"}]))
    assert "Gate passing" in body
    assert "SonarQube gate:** \u2705 passing" in body
    assert "vulnerabilities 2" in body
    assert "CodeQL (ST-SEC-16):** \u2705 0 errors, 1 warning" in body


def test_fetch_sonar_payload_refuses_redirects(monkeypatch):
    # The Authorization header must never ride a redirect to another host:
    # _fetch_sonar_payload has to pass a no-redirect opener.
    import http_util
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"component": {"measures": []}}'

    def fake_open_https(url, data=None, headers=None, timeout=30, opener=None, request_hook=None):
        captured["opener"] = opener
        captured["headers"] = headers
        return FakeResponse()

    monkeypatch.setattr(pr_comment, "open_https", fake_open_https)
    result = pr_comment._fetch_sonar_payload("https://sonar.example.test/api/x", "tok")
    assert result == {"component": {"measures": []}}
    assert captured["headers"]["Authorization"] == "Bearer tok"
    opener = captured["opener"]
    assert opener is not None
    import urllib.request
    handlers = [h for h in opener.handlers
                if isinstance(h, urllib.request.HTTPRedirectHandler)]
    assert handlers
    try:
        handlers[0].redirect_request(None, None, 302, "Found", {}, "https://evil.test/")
    except http_util.RedirectRefusedError:
        pass
    else:
        raise AssertionError("redirect handler did not refuse the redirect")


def test_render_codeql_summary_dict_with_errors():
    # Regression (PR #49): _codeql_summary returns parse_sarif's dict
    # {"total", "by_level", "results"}; _codeql_section must not iterate it.
    summary = {"total": 2, "by_level": {"error": 1, "warning": 1},
               "results": [{"level": "error"}, {"level": "warning"}]}
    body = pr_comment.render_comment(MANIFEST, sonar=None,
                                     codeql=("2 result(s) (1 error, 1 warning)", summary))
    assert "CodeQL (ST-SEC-16):** \u274c 2 result(s) (1 error, 1 warning)" in body


def test_render_codeql_summary_dict_clean():
    summary = {"total": 0, "by_level": {}, "results": []}
    body = pr_comment.render_comment(MANIFEST, sonar=None,
                                     codeql=("0 result(s)", summary))
    assert "CodeQL (ST-SEC-16):** \u2705 0 result(s)" in body


def test_codeql_summary_reads_real_sarif_shape(tmp_path, monkeypatch):
    # End to end through codeql_report.parse_sarif with a minimal SARIF.
    sarif = {"runs": [{"results": [
        {"level": "error", "ruleId": "py/test",
         "message": {"text": "boom"},
         "locations": [{"physicalLocation": {
             "artifactLocation": {"uri": "tools/x.py"},
             "region": {"startLine": 3}}}]}]}]}
    path = tmp_path / "codeql.sarif"
    path.write_text(json.dumps(sarif), encoding="utf-8")
    monkeypatch.setattr(pr_comment, "SARIF", path)
    line, summary = pr_comment._codeql_summary()
    assert summary["by_level"] == {"error": 1}
    body = pr_comment.render_comment(MANIFEST, sonar=None, codeql=(line, summary))
    assert "\u274c" in body.split("CodeQL (ST-SEC-16):**")[1].split("\n")[0]


def test_upsert_updates_existing_marker_comment():
    calls = []

    class Result:
        def __init__(self, stdout=""):
            self.stdout = stdout

    def fake_runner(cmd, **kwargs):
        calls.append(cmd)
        if "--paginate" in cmd:
            return Result(json.dumps({"id": 42, "body": pr_comment.MARKER + " old"}))
        return Result()

    assert pr_comment.upsert_comment("O/R", 7, "new body", runner=fake_runner) == "updated"
    assert any("PATCH" in c for c in calls)


def test_upsert_creates_when_no_marker():
    calls = []

    class Result:
        def __init__(self, stdout=""):
            self.stdout = stdout

    def fake_runner(cmd, **kwargs):
        calls.append(cmd)
        return Result(json.dumps({"id": 1, "body": "unrelated"}))

    assert pr_comment.upsert_comment("O/R", 7, "body", runner=fake_runner) == "created"
    assert any("POST" in c for c in calls)
