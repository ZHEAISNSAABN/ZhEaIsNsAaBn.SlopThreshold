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
