#!/usr/bin/env python3
"""Write the BuildReports manifest for SlopThreshold.

Runs the deterministic checks that make sense as published reports and
writes artifacts/reports-input/manifest.json plus one text file per
report. The shared publisher (ZhEaIsNsAaBn.BuildReports build-reports
action, zhpublish reports) renders the Sunset site from the manifest:
report cards, badges, coverage, the static SonarQube summary and the
Allure report. Sonar-backed reports (drift, metrics) run only when
SONAR_TOKEN is present; everything else always runs.

Badge ownership: the publisher writes the gate badge (from
project.status), the coverage badge (from --coverage-file) and the
SonarQube badge (from the fetched analysis, or "not configured").
The manifest carries the badges only this repo can compute: the style
guide rule count, the version, the package health gate and the
SkillSpector verdict (from the scan JSON the CI skillspector job drops
in artifacts/reports-input/skillspector/), plus a "not run" coverage
badge when no coverage percent is available for the publisher to parse.
"""
import json
import os
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from http_util import open_https  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "artifacts" / "reports-input"
COVERAGE_SUMMARY = ROOT / "artifacts" / "coverage-summary.json"
REPO_URL = "https://github.com/ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold"
MAX_OUTPUT_CHARS = 20000
SKIP_TEXT = "SONAR_TOKEN not configured for this run."


def run(cmd, cwd=ROOT):
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def _result(slug, title, code, output, md=None):
    return {"slug": slug, "title": title,
            "status": "pass" if code == 0 else "fail",
            "code": code, "output": output, "md": md}


_DRIFT_SECTIONS = (("missing_locally", "Active in Sonar, missing locally"),
                   ("disabled_locally", "Active in Sonar, disabled locally"),
                   ("local_not_active", "Local but inactive in Sonar"))


def _drift_header(report, code):
    return ["# Sonar profile drift vs pack", "",
            f"Generated {report.get('generated_at', '')} - severity mode "
            f"{report.get('severity_mode', '')}, fail-on {report.get('fail_on', '')}. "
            f"Drift check exit code: {code}.", ""]


def _counts_table(counts):
    lines = ["| Metric | Count |", "|---|---|"]
    for key in sorted(counts):
        lines.append(f"| {key} | {counts[key]} |")
    lines.append("")
    return lines


def _material_table(prof):
    material = [m for m in prof.get("severity_mismatches") or [] if m.get("material")]
    if not material:
        return []
    lines = ["### Material severity mismatches", "",
             "| Rule | Pack | Sonar |", "|---|---|---|"]
    for m in material:
        lines.append(f"| {m.get('id', m.get('rule', '?'))} "
                     f"| {m.get('local_severity', '?')} "
                     f"| {m.get('sonar_severity', m.get('expected', '?'))} |")
    lines.append("")
    return lines


def _rule_list_section(prof, key, title):
    entries = prof.get(key) or []
    if not entries:
        return []
    lines = [f"### {title} ({len(entries)})", "",
             "| Rule | Severity | Type | Name |", "|---|---|---|---|"]
    for e in entries[:60]:
        lines.append(f"| {e.get('id', '?')} | {e.get('sonar_severity', '')} "
                     f"| {e.get('type', '')} | {e.get('name', '')} |")
    if len(entries) > 60:
        lines.append(f"\n... and {len(entries) - 60} more (full list in the JSON below).")
    lines.append("")
    return lines


def _profile_section(prof):
    name = (prof.get("profile") or {}).get("name", "profile")
    lines = [f"## Profile: {name}", ""]
    lines.extend(_counts_table(prof.get("counts") or {}))
    lines.extend(_material_table(prof))
    for key, title in _DRIFT_SECTIONS:
        lines.extend(_rule_list_section(prof, key, title))
    return lines


def _drift_markdown(code, out):
    """Render the drift JSON as a Markdown report (tables, not plain text)."""
    try:
        report = json.loads(out)
    except ValueError:
        return None
    lines = _drift_header(report, code)
    for prof in report.get("profiles") or []:
        lines.extend(_profile_section(prof))
    lines += ["## Full JSON", "", "```json",
              json.dumps(report, indent=2)[:MAX_OUTPUT_CHARS], "```"]
    return "\n".join(lines) + "\n"


def _metrics_markdown(code, out):
    """Use the metrics tool's own dated Markdown report as the page body."""
    reports_dir = ROOT / "tools" / "reports"
    candidates = sorted(reports_dir.glob("*.md")) if reports_dir.is_dir() else []
    if not candidates:
        return None
    body = candidates[-1].read_text(encoding="utf-8", errors="replace")
    summary = "\n".join(line for line in out.splitlines()
                          if line.startswith(("projects=", "previous_snapshot=")))
    header = f"> Metrics run exit code: {code}. {summary}\n\n" if summary else ""
    return header + body



def _load_codeql():
    import codeql_report
    sarif = ROOT / "artifacts" / "codeql.sarif"
    if not sarif.is_file():
        return None
    try:
        return codeql_report.parse_sarif(sarif)
    except (ValueError, OSError):
        return None


def _fetch_sonar_security(sonar_token):
    if not sonar_token:
        return None
    try:
        host = os.environ.get("SONAR_HOST_URL", "https://sonar.hassanragai.dev").rstrip("/")
        key = os.environ.get("SONAR_PROJECT_KEY", "")
        if not key:
            return None
        url = (f"{host}/api/measures/component?component={key}"
               "&metricKeys=vulnerabilities,security_hotspots,security_rating")
        headers = {"Authorization": f"Bearer {sonar_token}", "User-Agent": "Mozilla/5.0"}
        with open_https(url, headers=headers, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        measures = {m["metric"]: m.get("value", "?") for m in
                    data.get("component", {}).get("measures", [])}
        return {"vulnerabilities": measures.get("vulnerabilities", "?"),
                "security_hotspots": measures.get("security_hotspots", "?"),
                "security_rating": measures.get("security_rating", "?")}
    except Exception:
        return None


def _health_line(reports):
    health = next((r for r in reports if r["slug"] == "health"), None)
    if not health:
        return None
    return (f"Health gate status: **{health['status']}** - "
            "advisories (OSV) fail the gate under ST-DEP-02; "
            "see the health report for per-package detail.")


SKILLSPECTOR_DIR = OUT / "skillspector"
SKILLSPECTOR_SKIP_TEXT = "SkillSpector scan results not present for this run."


def _skillspector_results(results_dir=SKILLSPECTOR_DIR):
    """Parse the per-edition SkillSpector JSON reports the CI job wrote.

    Returns one dict per edition (name, score, severity, recommendation,
    issue count), sorted by edition name; unparseable files are skipped
    so a partial artifact degrades to "not run", never to a crash.
    """
    results_dir = pathlib.Path(results_dir)
    results = []
    if not results_dir.is_dir():
        return results
    for path in sorted(results_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        risk = data.get("risk_assessment") or {}
        results.append({
            "edition": path.stem,
            "score": risk.get("score", 0),
            "severity": risk.get("severity", "?"),
            "recommendation": risk.get("recommendation", "?"),
            "issues": len(data.get("issues") or []),
            "complete": bool((data.get("analysis_completeness") or {}).get("is_complete")),
        })
    return results


def _skillspector_clean(results):
    return bool(results) and all(
        r["recommendation"] == "SAFE" and r["issues"] == 0 and r["complete"]
        for r in results)


def _skillspector_report(results_dir=SKILLSPECTOR_DIR):
    """The SkillSpector card: NVIDIA's skill security scanner verdict per
    shipped edition (static stage; CI fails on any finding)."""
    results = _skillspector_results(results_dir)
    if not results:
        return {"slug": "skillspector", "title": "SkillSpector (agent skill security scan)",
                "status": "skip", "code": 0, "output": SKILLSPECTOR_SKIP_TEXT}
    lines = ["# SkillSpector (agent skill security scan)", "",
             "NVIDIA SkillSpector, static stage (`--no-llm`), one scan per shipped "
             "edition. CI fails on any finding or incomplete analysis, so a green "
             "card means every edition scored SAFE with zero issues.", "",
             "| Edition | Score | Severity | Recommendation | Issues | Complete |",
             "|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['edition']} | {r['score']} | {r['severity']} "
                     f"| {r['recommendation']} | {r['issues']} "
                     f"| {'yes' if r['complete'] else 'no'} |")
    lines.append("")
    clean = _skillspector_clean(results)
    worst = max(r["score"] for r in results)
    summary = (f"SAFE {worst} ({len(results)} editions)" if clean
               else f"findings present (worst score {worst})")
    return {"slug": "skillspector", "title": "SkillSpector (agent skill security scan)",
            "status": "pass" if clean else "fail", "code": 0 if clean else 1,
            "output": "\n".join(lines), "md": "\n".join(lines) + "\n",
            "summary": summary, "results": results}


def _security_report(reports, sonar_token):
    """The security-tab equivalent: CodeQL SARIF + Sonar security + secrets
    + dependency advisories in one Markdown page (ST-SEC-16)."""
    import codeql_report
    codeql = _load_codeql()
    md = codeql_report.security_markdown(
        codeql=codeql, sonar=_fetch_sonar_security(sonar_token),
        secrets="gitleaks runs in CI on every change (ST-SEC-14); a leak fails the build and is rotated.",
        health=_health_line(reports))
    errors = (codeql or {}).get("by_level", {}).get("error", 0)
    status = "fail" if errors else "pass"
    return {"slug": "security", "title": "Security (CodeQL, Sonar, secrets, advisories)",
            "status": status, "code": 1 if errors else 0,
            "output": md, "md": md}


def collect_reports(runner=run, sonar_token=None, skillspector_dir=SKILLSPECTOR_DIR):
    """Run every published check; return report results in site order."""
    if sonar_token is None:
        sonar_token = os.environ.get("SONAR_TOKEN", "")
    reports = []

    code, out = runner([sys.executable, "-m", "unittest", "discover", "-p", "test_*.py"],
                       cwd=ROOT / "tools")
    reports.append(_result("unit-tests", "Tool unit tests", code, out))

    starters = []
    code_all = 0
    for kind in ["app", "library", "frontend"]:
        c, o = runner([sys.executable, "tools/validate_guide_tags.py",
                       f"packs/project-guide-starters/{kind}-STYLE_GUIDE.md",
                       "--strict", "--generalized", "docs/style-guide.md"])
        starters.append(f"== {kind} ==\n{o}")
        code_all = code_all or c
    reports.append(_result("starters", "Starter guides validate against the guide",
                           code_all, "\n".join(starters)))

    code, out = runner([sys.executable, "tools/check_package_health.py",
                        "--props", "packs/editorconfig-pack/Directory.Packages.props"])
    reports.append(_result("health", "Package health gate (own pins)", code, out))

    if sonar_token:
        # Drift gates on material differences (same args as zh.json
        # drift_args): the pack is fully pinned, so any material drift is
        # a real regression, not tracked debt.
        code, out = runner([sys.executable, "tools/check_sonar_drift.py",
                            "--editorconfig", "packs/editorconfig-pack/.editorconfig",
                            "--allowlist", "packs/editorconfig-pack/sonar-drift-allowlist.json",
                            "--json", "--fail-on", "material"])
        reports.append(_result("drift", "Sonar profile drift vs pack", code, out,
                               md=_drift_markdown(code, out)))
        code, out = runner([sys.executable, "tools/mine_sonar_metrics.py"])
        reports.append(_result("metrics", "Sonar repeat-mining metrics", code, out,
                               md=_metrics_markdown(code, out)))
    else:
        for slug, title in [("drift", "Sonar profile drift vs pack"),
                            ("metrics", "Sonar repeat-mining metrics")]:
            reports.append({"slug": slug, "title": title, "status": "skip",
                            "code": 0, "output": SKIP_TEXT})

    code, out = runner([sys.executable, "tools/check_characters.py", "."])
    reports.append(_result("characters", "Human characters (ST-FMT-13/14/15)", code, out))

    code, out = runner([sys.executable, "tools/check_ci_config.py", "."])
    reports.append(_result("ci-config", "CI config (ST-SEC-15, ST-CI-01..05)", code, out))

    reports.append(_security_report(reports, sonar_token))
    reports.append(_skillspector_report(skillspector_dir))

    return reports


def coverage_percent_known(path=COVERAGE_SUMMARY):
    """True when a coverage.py summary carries a percent for the publisher."""
    try:
        data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    totals = data.get("totals") or {}
    return totals.get("percent_covered") is not None or data.get("percent_covered") is not None


def _manifest_entry(report):
    if report.get("summary"):
        summary = report["summary"]
    elif report["status"] == "skip":
        summary = report.get("output") or SKIP_TEXT
    else:
        summary = f"exit code {report['code']}"
    entry = {"slug": report["slug"], "title": report["title"],
             "status": report["status"], "summary": summary}
    if report.get("md"):
        entry["mdFile"] = f"{report['slug']}.md"
    else:
        entry["textFile"] = f"{report['slug']}.txt"
    return entry


def _health_badge(reports):
    health = next((r for r in reports if r["slug"] == "health"), None)
    if health is None:
        return []
    passing = health["status"] == "pass"
    return [{"slug": "health", "label": "package health",
             "message": "passing" if passing else "failing",
             "status": "pass" if passing else "fail"}]


def _skillspector_badge(reports):
    report = next((r for r in reports if r["slug"] == "skillspector"), None)
    if report is None or report["status"] == "skip":
        return [{"slug": "skillspector", "label": "SkillSpector",
                 "message": "not run", "status": "skip"}]
    results = report.get("results") or []
    worst = max((r["score"] for r in results), default=0)
    if report["status"] == "pass":
        return [{"slug": "skillspector", "label": "SkillSpector",
                 "message": f"SAFE {worst}", "status": "pass"}]
    return [{"slug": "skillspector", "label": "SkillSpector",
             "message": f"findings ({worst})", "status": "fail"}]


def _manifest_badges(reports, version, rules_count, coverage_known):
    badges = [
        {"slug": "rules", "label": "SlopThreshold",
         "message": f"{rules_count} rules", "status": "info", "icon": "brand"},
        {"slug": "version", "label": "version",
         "message": f"v{version}", "status": "info"},
    ]
    badges.extend(_health_badge(reports))
    badges.extend(_skillspector_badge(reports))
    if not coverage_known:
        # The publisher writes the coverage badge from --coverage-file when
        # a percent is known; without one it writes none, so carry the
        # "not run" badge here to keep badges/coverage.svg stable.
        badges.append({"slug": "coverage", "label": "coverage",
                       "message": "not run", "status": "skip"})
    return badges


def build_manifest(reports, *, version, branch, commit, rules_count, coverage_known):
    """Build the schema-v1 manifest dict from collected report results.

    Skips do not fail the gate: project.status is "failed" only when a
    report actually failed, matching the gate badge this repo published
    before the publisher rendered the site.
    """
    failed = [r for r in reports if r["status"] == "fail"]
    return {
        "project": {"name": "ZhEaIsNsAaBn.SlopThreshold", "slug": "slopthreshold",
                    "version": version, "branch": branch, "commit": commit,
                    "status": "failed" if failed else "passed",
                    "repoUrl": REPO_URL},
        "reports": [_manifest_entry(r) for r in reports],
        "coverage": {"threshold": 80, "href": "coverage/"},
        "badges": _manifest_badges(reports, version, rules_count, coverage_known),
    }


def write_outputs(manifest, reports, out_dir=OUT):
    """Write manifest.json and one text file per report; return the manifest path."""
    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for r in reports:
        if r.get("md"):
            (out_dir / f"{r['slug']}.md").write_text(
                r["md"][-MAX_OUTPUT_CHARS * 4:], encoding="utf-8")
            continue
        header = f"{r['title']}\nstatus: {r['status']} (exit {r['code']})\n\n"
        text = header + r["output"][-MAX_OUTPUT_CHARS:] + "\n"
        (out_dir / f"{r['slug']}.txt").write_text(text, encoding="utf-8")
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest_path


def main():
    reports = collect_reports()
    version = (ROOT / "VERSION").read_text().strip()
    rules = len(set(re.findall(r"ST-[A-Z0-9-]+-\d+",
                               (ROOT / "docs/style-guide.md").read_text())))
    manifest = build_manifest(
        reports, version=version,
        branch=os.environ.get("GITHUB_REF_NAME", "local"),
        commit=os.environ.get("GITHUB_SHA", "local"),
        rules_count=rules,
        coverage_known=coverage_percent_known())
    path = write_outputs(manifest, reports)
    failed = [r["slug"] for r in reports if r["status"] == "fail"]
    print(f"reports manifest -> {path} ({len(reports)} reports, "
          f"status {manifest['project']['status']})")
    if failed:
        print(f"failing reports: {', '.join(failed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
