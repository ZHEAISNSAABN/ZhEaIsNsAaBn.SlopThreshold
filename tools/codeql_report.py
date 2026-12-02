"""CodeQL SARIF parsing shared by zh codeql and the BuildReports security page.

Parses a SARIF 2.1.0 log (CodeQL's output format) into a small summary:
total results, counts by level, and one row per result with rule id, level,
message and location. No network, no CodeQL dependency.
"""
import json
import pathlib

LEVEL_ORDER = {"error": 0, "warning": 1, "note": 2, "none": 3}


def parse_sarif(path):
    """Return {'total', 'by_level', 'results'} for a SARIF file."""
    data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    results = []
    for run in data.get("runs", []):
        rules = {}
        driver = (run.get("tool") or {}).get("driver") or {}
        for rule in driver.get("rules", []) or []:
            rules[rule.get("id")] = rule
        for res in run.get("results", []) or []:
            rule_id = res.get("ruleId") or ""
            level = res.get("level") or (rules.get(rule_id) or {}).get(
                "defaultConfiguration", {}).get("level", "warning")
            message = ((res.get("message") or {}).get("text") or "").strip()
            location = ""
            locs = res.get("locations") or []
            if locs:
                phys = (locs[0].get("physicalLocation") or {})
                uri = ((phys.get("artifactLocation") or {}).get("uri") or "")
                line = ((phys.get("region") or {}).get("startLine") or "")
                location = f"{uri}:{line}" if line else uri
            results.append({"rule": rule_id, "level": level,
                            "message": message, "location": location})
    by_level = {}
    for r in results:
        by_level[r["level"]] = by_level.get(r["level"], 0) + 1
    results.sort(key=lambda r: (LEVEL_ORDER.get(r["level"], 9), r["rule"], r["location"]))
    return {"total": len(results), "by_level": by_level, "results": results}


def summary_line(summary):
    parts = [f"{summary['by_level'][lvl]} {lvl}" for lvl in
             sorted(summary["by_level"], key=lambda l: LEVEL_ORDER.get(l, 9))]
    return f"{summary['total']} result(s)" + (f" ({', '.join(parts)})" if parts else "")


def security_markdown(*, codeql=None, sonar=None, secrets=None, health=None):
    """Build the BuildReports security page (the 'security tab' equivalent).

    Each argument is a dict or None (not run). Sections state honestly when
    a source did not run instead of implying a clean result.
    """
    lines = ["# Security", ""]
    lines.append("## CodeQL (ST-SEC-16)")
    lines.append("")
    if codeql is None:
        lines.append("Not run for this build. CodeQL runs on PRs to UAT/Prod "
                     "and on manual dispatch (`zh codeql` locally).")
    else:
        lines.append(f"**{summary_line(codeql)}**")
        lines.append("")
        if codeql["results"]:
            lines.append("| Level | Rule | Location | Message |")
            lines.append("|---|---|---|---|")
            for r in codeql["results"][:100]:
                msg = r["message"].replace("|", "\\|")[:160]
                lines.append(f"| {r['level']} | {r['rule']} | {r['location']} | {msg} |")
            if codeql["total"] > 100:
                lines.append("")
                lines.append(f"Showing 100 of {codeql['total']} results; "
                             "the full SARIF is in the CI artifact / Security tab.")
        else:
            lines.append("No CodeQL findings.")
    lines.append("")
    lines.append("## SonarQube security")
    lines.append("")
    if sonar is None:
        lines.append("Not run for this build (no SONAR_TOKEN).")
    else:
        lines.append(f"- Vulnerabilities: **{sonar.get('vulnerabilities', '?')}**")
        lines.append(f"- Security hotspots: **{sonar.get('security_hotspots', '?')}**")
        lines.append(f"- Security rating: **{sonar.get('security_rating', '?')}**")
    lines.append("")
    lines.append("## Secrets scan (ST-SEC-14)")
    lines.append("")
    lines.append(secrets if secrets else "Not run for this build.")
    lines.append("")
    lines.append("## Dependency advisories (ST-DEP-02)")
    lines.append("")
    lines.append(health if health else "Not run for this build.")
    lines.append("")
    return "\n".join(lines)
