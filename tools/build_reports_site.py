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
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} - SlopThreshold BuildReports</title>
<link rel="stylesheet" href="https://hassanragai.dev/uikit/themes/sunset.css">
<style>
body{{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;background:var(--zh-bg);color:var(--zh-text)}}
.navbar{{background:var(--zh-gradient);color:var(--zh-on-accent);padding:.7rem 1rem;font-weight:700}}
.navbar a{{color:var(--zh-on-accent);text-decoration:none}}
.wrap{{max-width:64rem;margin:0 auto;padding:1.2rem 1rem 3rem}}
.card{{background:var(--zh-surface);border:1px solid var(--zh-line);border-radius:.8rem;padding:1rem 1.2rem;margin:.7rem 0;box-shadow:var(--zh-shadow)}}
.card h3{{margin:.1rem 0 .4rem}} .meta{{color:var(--zh-muted);font-size:.9rem}}
.pill{{display:inline-block;padding:.1rem .6rem;border-radius:999px;font-size:.78rem;font-weight:700}}
.pill.pass{{background:#2ea44f;color:#fff}} .pill.fail{{background:#cf222e;color:#fff}} .pill.skip{{background:#6e7781;color:#fff}}
a{{color:var(--zh-rose-soft)}} pre{{background:var(--zh-surface-muted);border:1px solid var(--zh-line);padding:1rem;overflow:auto;border-radius:.6rem;white-space:pre-wrap;font-size:.82rem}}
.badges img{{margin-right:.4rem;vertical-align:middle}}
</style></head>
<body><div class="navbar"><a href="../">ZhEaIsNsAaBn.SlopThreshold</a> &middot; BuildReports</div>
<div class="wrap"><h1>{html.escape(title)}</h1>{body}</div></body></html>
"""


def report_page(title, code, output):
    status = "pass" if code == 0 else "fail"
    return page(title, f'<p><span class="pill {status}">{"PASS" if code == 0 else "FAIL"} (exit {code})</span></p>'
                       f"<pre>{html.escape(output[-20000:])}</pre>")


BADGE_COLORS = {"pass": "#2ea44f", "fail": "#cf222e", "skip": "#6e7781", "info": "#1f6feb"}


def badge_svg(label, message, color):
    label_w = 7 * len(label) + 12
    msg_w = 7 * len(message) + 12
    total = label_w + msg_w
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{total}" height="20" role="img" aria-label="{html.escape(label)}: {html.escape(message)}">
<title>{html.escape(label)}: {html.escape(message)}</title>
<rect width="{label_w}" height="20" fill="#24292f"/>
<rect x="{label_w}" width="{msg_w}" height="20" fill="{color}"/>
<text x="{label_w // 2}" y="14" fill="#fff" font-family="Verdana,sans-serif" font-size="11" text-anchor="middle">{html.escape(label)}</text>
<text x="{label_w + msg_w // 2}" y="14" fill="#fff" font-family="Verdana,sans-serif" font-size="11" text-anchor="middle">{html.escape(message)}</text>
</svg>"""


def write_badge(slug, label, message, status):
    import json
    color = BADGE_COLORS[status]
    out = OUT / "badges"
    out.mkdir(exist_ok=True)
    (out / f"{slug}.svg").write_text(badge_svg(label, message, color))
    (out / f"{slug}.json").write_text(json.dumps(
        {"schemaVersion": 1, "label": label, "message": message, "color": color}))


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
        code, out = run([sys.executable, "tools/check_sonar_drift.py", "--editorconfig", "packs/editorconfig-pack/.editorconfig"])
        add("drift", "Sonar profile drift vs pack", code, out)
        code, out = run([sys.executable, "tools/mine_sonar_metrics.py"])
        add("metrics", "Sonar repeat-mining metrics", code, out)
    else:
        for slug, title in [("drift", "Sonar profile drift vs pack"),
                            ("metrics", "Sonar repeat-mining metrics")]:
            (OUT / slug).mkdir(exist_ok=True)
            (OUT / slug / "index.html").write_text(
                page(title, '<p><span class="pill skip">SKIP</span> SONAR_TOKEN not configured for this run.</p>'))
            reports.append((slug, title, 0))

    code, out = run([sys.executable, "tools/check_characters.py", "."])
    add("characters", "Human characters (SG-FMT-13/14/15)", code, out)

    code, out = run([sys.executable, "tools/check_ci_config.py", "."])
    add("ci-config", "CI config (SG-SEC-15, SG-CI-01..05)", code, out)

    version = (ROOT / "VERSION").read_text().strip()
    cards = ""
    for slug, title, code in reports:
        status = "pass" if code == 0 else "fail"
        cards += (f'<div class="card"><h3><a href="{slug}/">{html.escape(title)}</a> '
                  f'<span class="pill {status}">{status.upper()}</span></h3></div>\n')
    import json as _json
    cov_file = ROOT / "artifacts" / "coverage-summary.json"
    if cov_file.exists():
        cov = _json.loads(cov_file.read_text())
        pct = cov.get("totals", {}).get("percent_covered", 0)
        cards += (f'<div class="card"><h3><a href="coverage/">Code coverage</a> '
                  f'<span class="pill {"pass" if pct >= 80 else "fail"}">{pct:.1f}%</span></h3>'
                  '<p class="meta">coverage.py over tools/; also fed to SonarQube via sonar.python.coverage.reportPaths.</p></div>\n')
        write_badge("coverage", "coverage", f"{pct:.0f}%", "pass" if pct >= 80 else "fail")
    else:
        write_badge("coverage", "coverage", "not run", "skip")
    if (ROOT / "artifacts" / "allure-results").exists():
        cards += ('<div class="card"><h3><a href="allure/">Allure test report</a></h3>'
                  '<p class="meta">pytest + allure-pytest, generated by the Allure CLI in CI - the same report style as the .NET libraries.</p></div>\n')
    badge_row = "".join(f'<img alt="{s}" src="badges/{s}.svg">' for s in ["gate", "rules", "version", "health", "sonar", "coverage"])
    (OUT / "index.html").write_text(page(
        "SlopThreshold BuildReports",
        f'<p class="badges">{badge_row}</p>'
        f'<p class="meta">Version {html.escape(version)} - branch {html.escape(os.environ.get("GITHUB_REF_NAME", "local"))} - '
        f'commit {html.escape(os.environ.get("GITHUB_SHA", "local")[:10])}</p>{cards}'))
    failed = [r for r in reports if r[2] != 0]
    write_badge("gate", "SlopThreshold gate", "failing" if failed else "passing",
                "fail" if failed else "pass")
    import re as _re
    rules = len(set(_re.findall(r"SG-[A-Z0-9-]+-\d+", (ROOT / "docs/style-guide.md").read_text())))
    write_badge("rules", "style guide", f"{rules} rules", "info")
    write_badge("version", "version", f"v{version}", "info")
    health = next((r for r in reports if r[0] == "health"), None)
    if health:
        write_badge("health", "package health", "passing" if health[2] == 0 else "failing",
                    "pass" if health[2] == 0 else "fail")
    if os.environ.get("SONAR_TOKEN"):
        write_badge("sonar", "SonarQube", "analysed", "pass")
    else:
        write_badge("sonar", "SonarQube", "not configured", "skip")
    print(f"reports site -> {OUT} ({len(reports)} reports)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
