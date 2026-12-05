"""Post or update the SlopThreshold gate summary comment on a pull request.

The agreed PR feedback loop: one comment per PR (updated in place, never
spammed) carrying the deterministic gate verdict, the per-check results,
the SonarQube gate/measures for the analysed commit, and the CodeQL
summary when a scan ran. Fork PRs never reach this script (the workflow
job is gated to same-repo pull requests, and fork tokens are read-only).

Inputs (all optional except the manifest):
- artifacts/reports-input/manifest.json  (zhpublish manifest from the build)
- artifacts/codeql.sarif                 (CodeQL results, when present)
- SONAR_TOKEN / SONAR_HOST_URL / SONAR_PROJECT_KEY env (live measures)

Usage: python tools/pr_comment.py --repo OWNER/REPO --pr NUMBER [--dry-run]
The comment is upserted through the gh CLI (GH_TOKEN in env).
"""
import argparse
import json
import os
import pathlib
import subprocess
import sys
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from http_util import no_redirect_opener, open_https  # noqa: E402

MARKER = "<!-- slopthreshold-gate -->"
ROOT = pathlib.Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "artifacts" / "reports-input" / "manifest.json"
SARIF = ROOT / "artifacts" / "codeql.sarif"

# Emoji via escapes: code files stay printable-ASCII (ST-FMT-13).
STATUS_ICON = {"pass": "\u2705", "fail": "\u274c", "skip": "\u23ed\ufe0f", "info": "\u2139\ufe0f"}


_FETCH_FAILED = object()

_SONAR_METRICS = [("bugs", "bugs", ""), ("vulnerabilities", "vulnerabilities", ""),
                  ("code smells", "code_smells", ""), ("coverage", "coverage", "%"),
                  ("new violations", "new_violations", "")]


def _sonar_scope(env):
    if env.get("SONAR_PR"):
        # PR analyses are stored under pullRequest=<n>; fall back to the
        # base branch measures when no PR analysis exists yet.
        return f"pullRequest={urllib.parse.quote(env['SONAR_PR'], safe='')}"
    branch = env.get("SONAR_BRANCH") or "Dev"
    return f"branch={urllib.parse.quote(branch, safe='')}"


def _fetch_sonar_payload(url, token):
    headers = {"Authorization": f"Bearer {token}", "User-Agent": "slopthreshold-pr-comment"}
    try:
        # No-redirect opener: the default opener would copy the
        # Authorization header to a redirect target, even cross-host.
        with open_https(url, headers=headers, timeout=30, opener=no_redirect_opener()) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return _FETCH_FAILED


def _measures_by_metric(data):
    measures = {}
    for item in (data.get("component") or {}).get("measures") or []:
        measures[item.get("metric")] = item.get("value")
    return measures or None


def _sonar_measures(env):
    token = env.get("SONAR_TOKEN") or ""
    host = (env.get("SONAR_HOST_URL") or "").rstrip("/")
    key = env.get("SONAR_PROJECT_KEY") or ""
    if not token or not host or not key:
        return None
    metrics = ("alert_status,bugs,vulnerabilities,code_smells,coverage,"
               "new_violations,new_coverage,security_hotspots")
    url = (f"{host}/api/measures/component?component={urllib.parse.quote(key, safe='')}"
           f"&{_sonar_scope(env)}&metricKeys={metrics}")
    data = _fetch_sonar_payload(url, token)
    if data is _FETCH_FAILED:
        return None
    return _measures_by_metric(data)


def _codeql_summary():
    if not SARIF.exists():
        return None
    sys.path.insert(0, str(ROOT / "tools"))
    from codeql_report import parse_sarif, summary_line
    results = parse_sarif(SARIF)
    return summary_line(results), results


def _failed_reports(reports):
    return [r for r in reports if (r.get("status") or "").lower() == "fail"]


def _verdict_line(project, gate_pass):
    verdict = "\u2705 **Gate passing**" if gate_pass else "\u274c **Gate failing**"
    commit = str(project.get("commit") or "")[:10]
    return (f"{verdict} \u2014 commit `{commit}`"
            f" \u00b7 guide v{project.get('version') or '?'}")


def _check_row(report):
    status = (report.get("status") or "info").lower()
    icon = STATUS_ICON.get(status, STATUS_ICON["info"])
    summary = str(report.get("summary") or "").replace("|", "\\|")
    title = report.get("title") or report.get("slug")
    suffix = f" \u2014 {summary}" if summary else ""
    return f"| {title} | {icon} {status.upper()}{suffix} |"


def _checks_table(reports, coverage):
    lines = ["| Check | Result |", "|---|---|"]
    for report in reports:
        lines.append(_check_row(report))
    if coverage.get("percent") is not None:
        lines.append(f"| Coverage | {coverage['percent']}% (threshold {coverage.get('threshold', 80)}%) |")
    return lines


def _sonar_section(sonar):
    if not sonar:
        return ["**SonarQube:** not fetched for this run (scan runs on the home runner; "
                "measures appear once it completes).", ""]
    gate = {"OK": "\u2705 passing", "ERROR": "\u274c failing"}.get(
        sonar.get("alert_status"), sonar.get("alert_status") or "?")
    parts = [f"**SonarQube gate:** {gate}"]
    for label, key, suffix in _SONAR_METRICS:
        if sonar.get(key) is not None:
            parts.append(f"{label} {sonar[key]}{suffix}")
    return [" \u00b7 ".join(parts), ""]


def _codeql_section(codeql):
    if not codeql:
        return []
    line, summary = codeql
    # parse_sarif returns {"total", "by_level", "results"}; count errors
    # from by_level instead of iterating the summary itself.
    if isinstance(summary, dict):
        errors = summary.get("by_level", {}).get("error", 0)
    else:
        errors = sum(1 for r in summary if isinstance(r, dict) and r.get("level") == "error")
    icon = "\u274c" if errors else "\u2705"
    return [f"**CodeQL (ST-SEC-16):** {icon} {line}", ""]


def render_comment(manifest, sonar=None, codeql=None, reports_url=None):
    project = manifest.get("project") or {}
    reports = manifest.get("reports") or []
    gate_pass = not _failed_reports(reports)
    lines = [MARKER, "## SlopThreshold gate", "",
             _verdict_line(project, gate_pass), ""]
    lines.extend(_checks_table(reports, manifest.get("coverage") or {}))
    lines.append("")
    lines.extend(_sonar_section(sonar))
    lines.extend(_codeql_section(codeql))
    if reports_url:
        lines.append(f"Full reports: {reports_url}")
    lines.append("")
    lines.append("_Posted by SlopThreshold CI \u2014 this comment updates in place on every push._")
    return "\n".join(lines)


def upsert_comment(repo, pr, body, runner=subprocess.run):
    listed = runner(["gh", "api", f"repos/{repo}/issues/{pr}/comments",
                     "--paginate", "--jq", ".[] | {id, body}"],
                    capture_output=True, text=True, check=True)
    existing_id = None
    for line in listed.stdout.splitlines():
        try:
            comment = json.loads(line)
        except json.JSONDecodeError:
            continue
        if MARKER in (comment.get("body") or ""):
            existing_id = comment.get("id")
            break
    if existing_id:
        runner(["gh", "api", "-X", "PATCH", f"repos/{repo}/issues/comments/{existing_id}",
                "-f", f"body={body}"], capture_output=True, text=True, check=True)
        return "updated"
    runner(["gh", "api", "-X", "POST", f"repos/{repo}/issues/{pr}/comments",
            "-f", f"body={body}"], capture_output=True, text=True, check=True)
    return "created"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", required=True, type=int)
    parser.add_argument("--reports-url", default="")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if not MANIFEST.exists():
        print(f"manifest not found: {MANIFEST}", file=sys.stderr)
        return 2
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    body = render_comment(manifest, sonar=_sonar_measures(os.environ),
                          codeql=_codeql_summary(),
                          reports_url=args.reports_url or None)
    if args.dry_run:
        print(body)
        return 0
    print(upsert_comment(args.repo, args.pr, body))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
