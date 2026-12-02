#!/usr/bin/env python3
"""Build the BuildReports site for SlopThreshold.

Runs the deterministic checks that make sense as published reports and writes
a small static site: an index page plus one page per report. Sonar-backed
reports (drift, metrics) run only when SONAR_TOKEN is present; everything
else always runs. The site is deployed by CI to the repo's own Pages project
and registered in the REPORTS KV registry, mirroring ZhEaIsNsAaBn.Essentials.
"""
import html
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "artifacts" / "reports-site"


def run(cmd, cwd=ROOT):
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def page(title, body):
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>{html.escape(title)} — SlopThreshold BuildReports</title>
<style>body{{font-family:system-ui,sans-serif;margin:2rem auto;max-width:56rem;padding:0 1rem;background:#0d0f14;color:#e8e6e3}}
a{{color:#f0a35e}} pre{{background:#161a22;padding:1rem;overflow:auto;border-radius:.5rem;white-space:pre-wrap}}
.pass{{color:#7ee2a0}} .fail{{color:#ff8a8a}} .skip{{color:#9aa3b2}}</style></head>
<body><p><a href="../">SlopThreshold BuildReports</a></p><h1>{html.escape(title)}</h1>{body}</body></html>
"""


def report_page(title, code, output):
    status = "pass" if code == 0 else "fail"
    return page(title, f'<p class="{status}">{"PASS" if code == 0 else "FAIL"} (exit {code})</p>'
                       f"<pre>{html.escape(output[-20000:])}</pre>")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    reports = []

    def add(slug, title, code, output):
        (OUT / slug).mkdir(exist_ok=True)
        (OUT / slug / "index.html").write_text(report_page(title, code, output))
        reports.append((slug, title, code))

    code, out = run([sys.executable, "-m", "unittest", "discover", "-p", "test_*.py"], cwd=ROOT / "tools")
    add("unit-tests", "Tool unit tests", code, out)

    starters = []
    code_all = 0
    for kind in ["app", "library", "frontend"]:
        c, o = run([sys.executable, "tools/validate_guide_tags.py",
                    f"packs/project-guide-starters/{kind}-STYLE_GUIDE.md",
                    "--strict", "--generalized", "docs/style-guide.md"])
        starters.append(f"== {kind} ==\n{o}")
        code_all = code_all or c
    add("starters", "Starter guides validate against the guide", code_all, "\n".join(starters))

    code, out = run([sys.executable, "tools/check_package_health.py",
                     "--props", "packs/editorconfig-pack/Directory.Packages.props"])
    add("health", "Package health gate (own pins)", code, out)

    if os.environ.get("SONAR_TOKEN"):
        code, out = run([sys.executable, "tools/check_sonar_drift.py"])
        add("drift", "Sonar profile drift vs pack", code, out)
        code, out = run([sys.executable, "tools/mine_sonar_metrics.py"])
        add("metrics", "Sonar repeat-mining metrics", code, out)
    else:
        for slug, title in [("drift", "Sonar profile drift vs pack"),
                            ("metrics", "Sonar repeat-mining metrics")]:
            (OUT / slug).mkdir(exist_ok=True)
            (OUT / slug / "index.html").write_text(
                page(title, '<p class="skip">SKIP — SONAR_TOKEN not configured for this run.</p>'))
            reports.append((slug, title, 0))

    version = (ROOT / "VERSION").read_text().strip()
    rows = "\n".join(
        f'<li><a href="{slug}/">{html.escape(title)}</a> — '
        f'<span class="{"pass" if code == 0 else "fail"}">{"PASS" if code == 0 else "FAIL"}</span></li>'
        for slug, title, code in reports)
    (OUT / "index.html").write_text(page(
        "SlopThreshold BuildReports",
        f"<p>Version {html.escape(version)} · branch {html.escape(os.environ.get('GITHUB_REF_NAME', 'local'))} · "
        f"commit {html.escape(os.environ.get('GITHUB_SHA', 'local')[:10])}</p><ul>{rows}</ul>"))
    print(f"reports site -> {OUT} ({len(reports)} reports)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
