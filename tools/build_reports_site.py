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
guide rule count, the version and the package health gate, plus a
"not run" coverage badge when no coverage percent is available for
the publisher to parse.
"""
import json
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "artifacts" / "reports-input"
COVERAGE_SUMMARY = ROOT / "artifacts" / "coverage-summary.json"
REPO_URL = "https://github.com/ZHEAISNSAABN/ZhEaIsNsAaBn.SlopThreshold"
MAX_OUTPUT_CHARS = 20000
SKIP_TEXT = "SONAR_TOKEN not configured for this run."


def run(cmd, cwd=ROOT):
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def _result(slug, title, code, output):
    return {"slug": slug, "title": title,
            "status": "pass" if code == 0 else "fail",
            "code": code, "output": output}


def collect_reports(runner=run, sonar_token=None):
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
        code, out = runner([sys.executable, "tools/check_sonar_drift.py",
                            "--editorconfig", "packs/editorconfig-pack/.editorconfig"])
        reports.append(_result("drift", "Sonar profile drift vs pack", code, out))
        code, out = runner([sys.executable, "tools/mine_sonar_metrics.py"])
        reports.append(_result("metrics", "Sonar repeat-mining metrics", code, out))
    else:
        for slug, title in [("drift", "Sonar profile drift vs pack"),
                            ("metrics", "Sonar repeat-mining metrics")]:
            reports.append({"slug": slug, "title": title, "status": "skip",
                            "code": 0, "output": SKIP_TEXT})

    code, out = runner([sys.executable, "tools/check_characters.py", "."])
    reports.append(_result("characters", "Human characters (SG-FMT-13/14/15)", code, out))

    code, out = runner([sys.executable, "tools/check_ci_config.py", "."])
    reports.append(_result("ci-config", "CI config (SG-SEC-15, SG-CI-01..05)", code, out))

    return reports


def coverage_percent_known(path=COVERAGE_SUMMARY):
    """True when a coverage.py summary carries a percent for the publisher."""
    try:
        data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    totals = data.get("totals") or {}
    return totals.get("percent_covered") is not None or data.get("percent_covered") is not None


def build_manifest(reports, *, version, branch, commit, rules_count, coverage_known):
    """Build the schema-v1 manifest dict from collected report results.

    Skips do not fail the gate: project.status is "failed" only when a
    report actually failed, matching the gate badge this repo published
    before the publisher rendered the site.
    """
    failed = [r for r in reports if r["status"] == "fail"]
    manifest_reports = []
    for r in reports:
        summary = SKIP_TEXT if r["status"] == "skip" else f"exit code {r['code']}"
        manifest_reports.append({
            "slug": r["slug"], "title": r["title"], "status": r["status"],
            "summary": summary, "textFile": f"{r['slug']}.txt"})
    badges = [
        {"slug": "rules", "label": "style guide",
         "message": f"{rules_count} rules", "status": "info"},
        {"slug": "version", "label": "version",
         "message": f"v{version}", "status": "info"},
    ]
    health = next((r for r in reports if r["slug"] == "health"), None)
    if health is not None:
        badges.append({"slug": "health", "label": "package health",
                       "message": "passing" if health["status"] == "pass" else "failing",
                       "status": "pass" if health["status"] == "pass" else "fail"})
    if not coverage_known:
        # The publisher writes the coverage badge from --coverage-file when
        # a percent is known; without one it writes none, so carry the
        # "not run" badge here to keep badges/coverage.svg stable.
        badges.append({"slug": "coverage", "label": "coverage",
                       "message": "not run", "status": "skip"})
    return {
        "project": {"name": "ZhEaIsNsAaBn.SlopThreshold", "slug": "slopthreshold",
                    "version": version, "branch": branch, "commit": commit,
                    "status": "failed" if failed else "passed",
                    "repoUrl": REPO_URL},
        "reports": manifest_reports,
        "coverage": {"threshold": 80, "href": "coverage/"},
        "badges": badges,
    }


def write_outputs(manifest, reports, out_dir=OUT):
    """Write manifest.json and one text file per report; return the manifest path."""
    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for r in reports:
        header = f"{r['title']}\nstatus: {r['status']} (exit {r['code']})\n\n"
        text = header + r["output"][-MAX_OUTPUT_CHARS:] + "\n"
        (out_dir / f"{r['slug']}.txt").write_text(text, encoding="utf-8")
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest_path


def main():
    reports = collect_reports()
    version = (ROOT / "VERSION").read_text().strip()
    rules = len(set(re.findall(r"SG-[A-Z0-9-]+-\d+",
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
