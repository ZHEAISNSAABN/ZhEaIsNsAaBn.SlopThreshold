"""CodeQL SARIF parsing shared by zh codeql and the BuildReports security page.

Parses a SARIF 2.1.0 log (CodeQL's output format) into a small summary:
total results, counts by level, and one row per result with rule id, level,
message and location. No network, no CodeQL dependency.
"""
import json
import pathlib

LEVEL_ORDER = {"error": 0, "warning": 1, "note": 2, "none": 3}


def _rule_index(run):
    rules = {}
    driver = (run.get("tool") or {}).get("driver") or {}
    for rule in driver.get("rules", []) or []:
        rules[rule.get("id")] = rule
    return rules


def _result_level(res, rule_id, rules):
    return res.get("level") or (rules.get(rule_id) or {}).get(
        "defaultConfiguration", {}).get("level", "warning")


def _result_location(res):
    locs = res.get("locations") or []
    if not locs:
        return ""
    phys = (locs[0].get("physicalLocation") or {})
    uri = ((phys.get("artifactLocation") or {}).get("uri") or "")
    line = ((phys.get("region") or {}).get("startLine") or "")
    return f"{uri}:{line}" if line else uri


def _result_row(res, rules):
    rule_id = res.get("ruleId") or ""
    return {"rule": rule_id, "level": _result_level(res, rule_id, rules),
            "message": ((res.get("message") or {}).get("text") or "").strip(),
            "location": _result_location(res)}


def _run_results(run):
    rules = _rule_index(run)
    return [_result_row(res, rules) for res in run.get("results", []) or []]


def _count_levels(results):
    by_level = {}
    for r in results:
        by_level[r["level"]] = by_level.get(r["level"], 0) + 1
    return by_level


def _sort_key(r):
    return (LEVEL_ORDER.get(r["level"], 9), r["rule"], r["location"])


def parse_sarif(path):
    """Return {'total', 'by_level', 'results'} for a SARIF file."""
    data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    results = []
    for run in data.get("runs", []):
        results.extend(_run_results(run))
    results.sort(key=_sort_key)
    return {"total": len(results), "by_level": _count_levels(results),
            "results": results}


def summary_line(summary):
    parts = [f"{summary['by_level'][lvl]} {lvl}" for lvl in
             sorted(summary["by_level"], key=lambda lvl: LEVEL_ORDER.get(lvl, 9))]
    return f"{summary['total']} result(s)" + (f" ({', '.join(parts)})" if parts else "")


def _codeql_table_lines(codeql):
    lines = ["| Level | Rule | Location | Message |", "|---|---|---|---|"]
    for r in codeql["results"][:100]:
        msg = r["message"].replace("|", "\\|")[:160]
        lines.append(f"| {r['level']} | {r['rule']} | {r['location']} | {msg} |")
    if codeql["total"] > 100:
        lines.append("")
        lines.append(f"Showing 100 of {codeql['total']} results; "
                     "the full SARIF is in the CI artifact / Security tab.")
    return lines


def _codeql_section(codeql):
    lines = ["## CodeQL (ST-SEC-16)", ""]
    if codeql is None:
        lines.append("Not run for this build. CodeQL runs on PRs to UAT/Prod "
                     "and on manual dispatch (`zh codeql` locally).")
        return lines
    lines.append(f"**{summary_line(codeql)}**")
    lines.append("")
    if not codeql["results"]:
        lines.append("No CodeQL findings.")
        return lines
    lines.extend(_codeql_table_lines(codeql))
    return lines


def _sonar_section(sonar):
    lines = ["## SonarQube security", ""]
    if sonar is None:
        lines.append("Not run for this build (no SONAR_TOKEN).")
        return lines
    lines.append(f"- Vulnerabilities: **{sonar.get('vulnerabilities', '?')}**")
    lines.append(f"- Security hotspots: **{sonar.get('security_hotspots', '?')}**")
    lines.append(f"- Security rating: **{sonar.get('security_rating', '?')}**")
    return lines


def _text_section(title, text):
    return [title, "", text if text else "Not run for this build."]


def security_markdown(*, codeql=None, sonar=None, secrets=None, health=None):
    """Build the BuildReports security page (the 'security tab' equivalent).

    Each argument is a dict or None (not run). Sections state honestly when
    a source did not run instead of implying a clean result.
    """
    lines = ["# Security", ""]
    lines.extend(_codeql_section(codeql))
    lines.append("")
    lines.extend(_sonar_section(sonar))
    lines.append("")
    lines.extend(_text_section("## Secrets scan (ST-SEC-14)", secrets))
    lines.append("")
    lines.extend(_text_section("## Dependency advisories (ST-DEP-02)", health))
    lines.append("")
    return "\n".join(lines)
