#!/usr/bin/env python3
"""Re-mine SonarQube rule-repeat metrics for the style-guide metrics loop.

Mines the house projects on sonar.hassanragai.dev via
``/api/issues/search?facets=rules`` (open and resolved separately), aggregates
counts per rule, and writes:

  * ``snapshots/YYYY-MM-DD.json`` - dated machine-readable snapshot
    (per-project + totals per rule, open/resolved split).
  * ``reports/YYYY-MM-DD.md`` - dated human report: top repeated rules,
    trend vs the previous snapshot (deltas, new rules, rules gone quiet),
    and severity-tuning suggestions cross-referenced against
    ``editorconfig-pack/.editorconfig``.

Authentication follows the custom.sonarqube connector pattern: the stored
credential is attached via the dynamic-credentials surrogate helper; no
secret ever appears in this file, in arguments, or in output. A browser
User-Agent is sent because Cloudflare in front of the server bans the
default Python-urllib signature (Error 1010).

Pure aggregation/trend/suggestion logic is importable and unit-tested
without network access (see test_mine_sonar_metrics.py). Network imports
are lazy so importing this module never touches credentials.
"""

from __future__ import annotations

import argparse
import json
import re
import os
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from safe_paths import read_text_under, resolve_under  # noqa: E402
from http_util import open_https  # noqa: E402
from typing import Any, Dict, Iterable, List, Optional, Tuple

BASE_URL = "https://sonar.hassanragai.dev"
CONNECTOR_NAME = "custom.sonarqube"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# House projects (keys verified against the live server).
PROJECTS: Dict[str, str] = {
    "Essentials": "ZHEAISNSAABN_ZhEaIsNsAaBn.Essentials_46150f9b-9ffd-49a9-96d1-3241c6e39fd0",
    "Libraries.V1": "ZHEAISNSAABN_ZhEaIsNsAaBn.Libraries.V1_0acb29d0-de5a-4470-8561-ba6218da007b",
    "MarketPulse": "ZHEAISNSAABN_ZhEaIsNsAaBn.MarketPulse_294a1803-0b28-4363-bd29-bb25f32f9158",
    "Sql": "ZHEAISNSAABN_ZhEaIsNsAaBn.Sql_706d02f9-2a15-4408-a166-5278b47aaaf7",
    "SlopThreshold": "ZHEAISNSAABN_ZhEaIsNsAaBn.SlopThreshold_760b21a8-586b-4ab6-ad71-ef03efbb0272",
}

# Original mining baseline (2026-12-02, open + resolved across the four
# projects), from editorconfig-pack/README.md. Keyed by short rule id.
# Used only as a reference column in reports, never in trend maths.
BASELINE_DATE = "2026-12-02"
BASELINE_COUNTS: Dict[str, int] = {
    "S2306": 82, "S6966": 51, "IDE0022": 20, "S3776": 16, "S3358": 16,
    "CA1031": 16, "S107": 14, "S4136": 12, "IDE0028": 8, "S2326": 8,
    "IDE0007": 7, "S101": 6, "S1192": 6, "S1135": 5, "S3267": 4,
    "S2743": 4, "S8969": 4, "S2365": 4, "S3871": 3, "SYSLIB1045": 3,
    "S6471": 3, "S3011": 2, "S2436": 2, "CA1716": 2, "S6562": 2,
    "S6444": 2, "S3220": 2, "S127": 2, "S3604": 2, "CA1304": 2,
    "S7636": 2, "S125": 1, "S2245": 1, "S2178": 1, "S3218": 1,
    "S3875": 1, "S2583": 1, "S2589": 1, "S1751": 1, "S1481": 1,
    "S3398": 1, "S4035": 1, "S3878": 1, "S6672": 1, "IDE0021": 1,
    "CS9236": 1,
    # README lists githubactions S8233/S8264 combined as 3; split 2/1 per
    # the same-day live re-mine (all other baseline counts matched exactly).
    "S8233": 2, "S8264": 1,
}

# Baseline shorts that belong to non-.NET repos (docker / GitHub Actions).
# Baseline comparison aggregates current counts by short id over .NET rules
# plus these, so e.g. githubactions:S1135 does not inflate csharpsquid:S1135.
NON_DOTNET_BASELINE_SHORTS = {"S6471", "S7636", "S8233", "S8264"}

# Suggestion thresholds (see make_suggestions).
ADD_MIN_TOTAL = 3        # repeats at/above this, not in the pack -> add candidate
ADD_MIN_DELTA = 2        # rising by at least this since previous snapshot -> add candidate
ADD_NEW_MIN_TOTAL = 2    # brand-new rule with at least this many hits -> add candidate

DOTNET_RULE_REPOS = {"csharpsquid", "external_roslyn"}

NONE_BULLET = "- None."


# --------------------------------------------------------------------------
# Rule-id helpers
# --------------------------------------------------------------------------

def short_rule_id(rule_key: str) -> str:
    """'csharpsquid:S2306' -> 'S2306'; 'docker:S6471' -> 'S6471'."""
    return rule_key.rsplit(":", 1)[-1]


def rule_repo(rule_key: str) -> str:
    """'csharpsquid:S2306' -> 'csharpsquid'."""
    return rule_key.rsplit(":", 1)[0] if ":" in rule_key else ""


def is_dotnet_rule(rule_key: str) -> bool:
    """True when the rule can be governed by a .editorconfig diagnostic severity."""
    repo = rule_repo(rule_key)
    return repo in DOTNET_RULE_REPOS or repo.startswith("roslyn")


# --------------------------------------------------------------------------
# Pure parsing / aggregation logic (no network)
# --------------------------------------------------------------------------

def parse_facet_rules(payload: Dict[str, Any]) -> Tuple[Dict[str, int], int, int]:
    """Extract per-rule counts from an /api/issues/search facets payload.

    Returns (counts, paging_total, facet_sum). Callers compare paging_total
    with facet_sum as an integrity check: if they differ the facet was
    truncated and counts must be rebuilt by paging the issues themselves.
    """
    counts: Dict[str, int] = {}
    facet_sum = 0
    for facet in payload.get("facets", []):
        if facet.get("property") == "rules":
            for value in facet.get("values", []):
                rule = value.get("val")
                count = int(value.get("count", 0))
                if rule:
                    counts[rule] = counts.get(rule, 0) + count
                    facet_sum += count
    paging_total = int(payload.get("paging", {}).get("total", payload.get("total", 0)))
    return counts, paging_total, facet_sum


def count_rules_from_issues(issues: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    """Fallback counter: tally the 'rule' field of raw issue objects."""
    counts: Dict[str, int] = defaultdict(int)
    for issue in issues:
        rule = issue.get("rule")
        if rule:
            counts[rule] += 1
    return dict(counts)


_DIAGNOSTIC_RE = re.compile(
    r"^\s*dotnet_diagnostic\.([A-Za-z0-9]+)\.severity\s*=\s*(\w+)", re.MULTILINE
)


def _style_severity(text: str, key: str) -> Optional[str]:
    match = re.search(rf"^\s*{re.escape(key)}\s*=\s*[^:\n]+:(\w+)", text, re.MULTILINE)
    return match.group(1).lower() if match else None


def parse_editorconfig_severities(text: str) -> Dict[str, str]:
    """Parse rule severities declared in an .editorconfig file.

    Primary source: ``dotnet_diagnostic.<RULE>.severity`` lines. A few IDE
    rules are governed by style-preference keys instead of diagnostics, so
    they are mapped synthetically when those keys are present:

      * IDE0022 / IDE0021 <- csharp_style_expression_bodied_methods/_constructors
      * IDE0007           <- csharp_style_var_* keys
      * IDE0028           <- dotnet_style_prefer_collection_expression
                             (fallback: dotnet_style_collection_initializer)

    Returns {short_rule_id: severity} with severity in
    error|warning|suggestion|silent|none|default (as written, lower-cased).
    """
    severities: Dict[str, str] = {}
    for rule, severity in _DIAGNOSTIC_RE.findall(text):
        severities[rule] = severity.lower()

    synthetic = {
        "IDE0022": _style_severity(text, "csharp_style_expression_bodied_methods"),
        "IDE0021": _style_severity(text, "csharp_style_expression_bodied_constructors"),
        "IDE0007": _style_severity(text, "csharp_style_var_for_built_in_types")
        or _style_severity(text, "csharp_style_var_when_type_is_apparent"),
        "IDE0028": _style_severity(text, "dotnet_style_prefer_collection_expression")
        or _style_severity(text, "dotnet_style_collection_initializer"),
    }
    for rule, severity in synthetic.items():
        if severity and rule not in severities:
            severities[rule] = severity
    return severities


def aggregate_counts(
    per_project: Dict[str, Dict[str, Dict[str, int]]]
) -> Dict[str, Dict[str, Any]]:
    """Aggregate {project: {open|resolved: {rule: count}}} into per-rule totals.

    Returns {rule_key: {open, resolved, total, projects: {name: {open, resolved}}}}.
    """
    totals: Dict[str, Dict[str, Any]] = {}
    for project, split in per_project.items():
        for state in ("open", "resolved"):
            for rule, count in split.get(state, {}).items():
                entry = totals.setdefault(
                    rule, {"open": 0, "resolved": 0, "total": 0, "projects": {}}
                )
                entry[state] += int(count)
                entry["total"] += int(count)
                proj = entry["projects"].setdefault(project, {"open": 0, "resolved": 0})
                proj[state] += int(count)
    return totals


@dataclass
class SnapshotData:
    """Mined inputs for one snapshot (counts, keys, rule metadata)."""

    per_project: Dict[str, Dict[str, Dict[str, int]]]
    project_keys: Dict[str, str]
    rule_metadata: Dict[str, Dict[str, str]]
    editorconfig_severities: Dict[str, str]


@dataclass
class SnapshotMeta:
    """Provenance recorded beside the mined counts in a snapshot."""

    editorconfig_path: str = ""
    server: Optional[Dict[str, str]] = None
    mining_meta: Optional[Dict[str, Any]] = None
    generated_at: Optional[str] = None


def build_snapshot(date: str, data: SnapshotData, meta: Optional[SnapshotMeta] = None) -> Dict[str, Any]:
    """Assemble the dated snapshot document (see README for the schema)."""
    meta = meta or SnapshotMeta()
    per_rule = aggregate_counts(data.per_project)
    projects_doc: Dict[str, Any] = {}
    for project, split in data.per_project.items():
        open_counts = dict(sorted(split.get("open", {}).items()))
        resolved_counts = dict(sorted(split.get("resolved", {}).items()))
        projects_doc[project] = {
            "key": data.project_keys.get(project, ""),
            "open": open_counts,
            "resolved": resolved_counts,
            "totals": {
                "open": sum(open_counts.values()),
                "resolved": sum(resolved_counts.values()),
                "total": sum(open_counts.values()) + sum(resolved_counts.values()),
                "distinct_rules": len(set(open_counts) | set(resolved_counts)),
            },
        }
    totals_doc = {
        "open": sum(e["open"] for e in per_rule.values()),
        "resolved": sum(e["resolved"] for e in per_rule.values()),
        "total": sum(e["total"] for e in per_rule.values()),
        "distinct_rules": len(per_rule),
        "per_rule": {
            rule: {
                "short_id": short_rule_id(rule),
                "repo": rule_repo(rule),
                "name": data.rule_metadata.get(rule, {}).get("name", short_rule_id(rule)),
                "sonar_severity": data.rule_metadata.get(rule, {}).get("severity", ""),
                "sonar_type": data.rule_metadata.get(rule, {}).get("type", ""),
                "open": entry["open"],
                "resolved": entry["resolved"],
                "total": entry["total"],
                "projects": entry["projects"],
            }
            for rule, entry in sorted(per_rule.items())
        },
    }
    return {
        "schema_version": 1,
        "date": date,
        "generated_at_utc": meta.generated_at
        or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "server": meta.server or {"base_url": BASE_URL, "version": "", "status": ""},
        "projects": projects_doc,
        "totals": totals_doc,
        "editorconfig": {
            "path": meta.editorconfig_path,
            "severities": dict(sorted(data.editorconfig_severities.items())),
        },
        "baseline_reference": {"date": BASELINE_DATE, "counts_by_short_id": BASELINE_COUNTS},
        "mining": meta.mining_meta or {},
    }


def _per_rule(snapshot: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return snapshot.get("totals", {}).get("per_rule", {})


def compute_trend(
    current: Dict[str, Any], previous: Optional[Dict[str, Any]]
) -> Dict[str, Any]:
    """Compare two snapshots.

    Returns previous_date (None on the first run), per-rule deltas, the list
    of new rules (present now, absent/zero before), rules gone quiet (had
    open issues before, none now), disappeared rules, and rising/falling
    rule lists sorted by total delta.
    """
    curr = _per_rule(current)
    if previous is None:
        return {
            "previous_date": None,
            "deltas": {},
            "new_rules": [],
            "gone_quiet": [],
            "disappeared": [],
            "rising": [],
            "falling": [],
        }
    prev = _per_rule(previous)
    deltas: Dict[str, Dict[str, int]] = {}
    new_rules: List[str] = []
    gone_quiet: List[str] = []
    disappeared: List[str] = []
    for rule in sorted(set(curr) | set(prev)):
        c = curr.get(rule, {"open": 0, "resolved": 0, "total": 0})
        p = prev.get(rule, {"open": 0, "resolved": 0, "total": 0})
        deltas[rule] = {
            "open_delta": c["open"] - p["open"],
            "resolved_delta": c["resolved"] - p["resolved"],
            "total_delta": c["total"] - p["total"],
            "current_open": c["open"],
            "current_total": c["total"],
            "previous_open": p["open"],
            "previous_total": p["total"],
        }
        if c["total"] > 0 and p["total"] == 0:
            new_rules.append(rule)
        if p["open"] > 0 and c["open"] == 0:
            gone_quiet.append(rule)
        if p["total"] > 0 and c["total"] == 0:
            disappeared.append(rule)
    rising = sorted(
        (r for r, d in deltas.items() if d["total_delta"] > 0),
        key=lambda r: (-deltas[r]["total_delta"], r),
    )
    falling = sorted(
        (r for r, d in deltas.items() if d["total_delta"] < 0),
        key=lambda r: (deltas[r]["total_delta"], r),
    )
    return {
        "previous_date": previous.get("date"),
        "deltas": deltas,
        "new_rules": new_rules,
        "gone_quiet": gone_quiet,
        "disappeared": disappeared,
        "rising": rising,
        "falling": falling,
    }


def _suggested_severity(entry: Dict[str, Any]) -> str:
    sonar_sev = (entry.get("sonar_severity") or "").upper()
    if sonar_sev in ("BLOCKER", "CRITICAL"):
        return "error"
    if sonar_sev == "MAJOR":
        return "warning"
    return "warning" if entry.get("total", 0) >= 5 else "suggestion"


def _index_by_short(
    per_rule: Dict[str, Dict[str, Any]]
) -> Dict[str, Dict[str, int]]:
    by_short: Dict[str, Dict[str, int]] = defaultdict(
        lambda: {"open": 0, "resolved": 0, "total": 0}
    )
    for rule, entry in per_rule.items():
        bucket = by_short[short_rule_id(rule)]
        bucket["open"] += entry["open"]
        bucket["resolved"] += entry["resolved"]
        bucket["total"] += entry["total"]
    return by_short


def _short_deltas(
    deltas: Dict[str, Dict[str, int]], short: str
) -> Tuple[int, int]:
    total_delta = sum(
        d["total_delta"] for r, d in deltas.items() if short_rule_id(r) == short
    )
    open_delta = sum(
        d["open_delta"] for r, d in deltas.items() if short_rule_id(r) == short
    )
    return total_delta, open_delta


def _relax_candidate_with_previous(
    short: str,
    severity: str,
    counts: Dict[str, int],
    deltas: Dict[str, Dict[str, int]],
    previous_date: Any,
) -> Optional[Dict[str, Any]]:
    total_delta, open_delta = _short_deltas(deltas, short)
    if total_delta > 0 or open_delta > 0 or counts["open"] != 0:
        return None
    return {
        "rule": short,
        "severity": severity,
        "open": counts["open"],
        "total": counts["total"],
        "total_delta": total_delta,
        "reason": (
            f"zero new hits since {previous_date} and no open "
            f"issues remain (total delta {total_delta:+d}, open delta "
            f"{open_delta:+d}); candidate to relax one step - suggestion only"
        ),
    }


def _relax_candidate_first(
    short: str, severity: str, counts: Dict[str, int]
) -> Optional[Dict[str, Any]]:
    if counts["total"] != 0:
        return None
    return {
        "rule": short,
        "severity": severity,
        "open": 0,
        "total": 0,
        "total_delta": None,
        "reason": (
            "never fired in the mined set; provisional relax "
            "candidate (no previous snapshot yet - weak signal)"
        ),
    }


def _relax_candidates(
    editorconfig_severities: Dict[str, str],
    by_short: Dict[str, Dict[str, int]],
    deltas: Dict[str, Dict[str, int]],
    has_previous: bool,
    previous_date: Any,
) -> List[Dict[str, Any]]:
    relax: List[Dict[str, Any]] = []
    for short, severity in sorted(editorconfig_severities.items()):
        if severity not in ("error", "warning"):
            continue
        counts = by_short.get(short, {"open": 0, "resolved": 0, "total": 0})
        if has_previous:
            candidate = _relax_candidate_with_previous(
                short, severity, counts, deltas, previous_date
            )
        else:
            candidate = _relax_candidate_first(short, severity, counts)
        if candidate is not None:
            relax.append(candidate)
    return relax


def _qualifies_for_add(
    rule: str,
    entry: Dict[str, Any],
    delta: Optional[int],
    new_rules: Any,
) -> bool:
    return (
        entry["total"] >= ADD_MIN_TOTAL
        or (delta is not None and delta >= ADD_MIN_DELTA)
        or (rule in new_rules and entry["total"] >= ADD_NEW_MIN_TOTAL)
    )


def _add_candidate(
    rule: str,
    entry: Dict[str, Any],
    delta: Optional[int],
    new_rules: Any,
) -> Dict[str, Any]:
    short = short_rule_id(rule)
    if is_dotnet_rule(rule):
        suggested = _suggested_severity(entry)
        handling = (
            f"add `dotnet_diagnostic.{short}.severity = {suggested}` "
            "to editorconfig-pack"
        )
    else:
        handling = (
            "not a .editorconfig diagnostic - handle via the "
            "Dockerfile/CI snippets in editorconfig-pack/README.md"
        )
        suggested = ""
    return {
        "rule": rule,
        "short_id": short,
        "name": entry.get("name", short),
        "open": entry["open"],
        "total": entry["total"],
        "total_delta": delta,
        "is_new": rule in new_rules,
        "suggested_severity": suggested,
        "handling": handling,
    }


def _still_firing_reason(
    has_previous: bool, delta: Optional[int], previous_date: Any
) -> str:
    if has_previous and delta is not None and delta > 0:
        return (
            f"{delta:+d} new hits since {previous_date} despite "
            "local error severity - pack not adopted or profile drift - investigate"
        )
    if has_previous:
        return (
            "open backlog remains but no new hits since "
            f"{previous_date} - may be pre-pack legacy; "
            "pack not adopted or profile drift - investigate"
        )
    return (
        "open issues exist despite local error severity - may be "
        "pre-pack legacy; pack not adopted or profile drift - investigate"
    )


def _still_firing_candidate(
    rule: str,
    entry: Dict[str, Any],
    severity: str,
    delta: Optional[int],
    has_previous: bool,
    previous_date: Any,
) -> Dict[str, Any]:
    short = short_rule_id(rule)
    return {
        "rule": rule,
        "short_id": short,
        "name": entry.get("name", short),
        "severity": severity,
        "open": entry["open"],
        "total": entry["total"],
        "total_delta": delta,
        "reason": _still_firing_reason(has_previous, delta, previous_date),
    }


def _add_and_still_firing(
    per_rule: Dict[str, Dict[str, Any]],
    editorconfig_severities: Dict[str, str],
    deltas: Dict[str, Dict[str, int]],
    new_rules: Any,
    has_previous: bool,
    previous_date: Any,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    add: List[Dict[str, Any]] = []
    still_firing: List[Dict[str, Any]] = []
    for rule, entry in sorted(
        per_rule.items(), key=lambda kv: (-kv[1]["total"], kv[0])
    ):
        short = short_rule_id(rule)
        severity = editorconfig_severities.get(short)
        delta = deltas.get(rule, {}).get("total_delta")
        if severity is None:
            if _qualifies_for_add(rule, entry, delta, new_rules):
                add.append(_add_candidate(rule, entry, delta, new_rules))
        elif severity == "error" and entry["open"] > 0:
            still_firing.append(
                _still_firing_candidate(
                    rule, entry, severity, delta, has_previous, previous_date
                )
            )
    return add, still_firing


def make_suggestions(
    snapshot: Dict[str, Any],
    trend: Dict[str, Any],
    editorconfig_severities: Dict[str, str],
) -> Dict[str, List[Dict[str, Any]]]:
    """Severity-tuning suggestions. All output is advisory (suggestion only).

    * relax_candidates - rules the pack already governs at error/warning
      with zero new hits and no open issues remaining: with a previous
      snapshot that means total and open deltas <= 0 and open == 0 now; on
      the first snapshot it means the rule never fired at all in the mined
      set (weak signal, labelled provisional).
    * add_candidates - repeated rules the pack does not govern yet:
      total >= ADD_MIN_TOTAL, or rising by >= ADD_MIN_DELTA, or brand new
      with >= ADD_NEW_MIN_TOTAL hits. Non-.NET rules (docker, GitHub
      Actions, ...) get a handling note instead of an editorconfig severity.
    * still_firing - rules governed locally at *error* that still have
      open Sonar issues: "pack not adopted or profile drift - investigate".
    """
    per_rule = _per_rule(snapshot)
    deltas = trend.get("deltas", {})
    has_previous = trend.get("previous_date") is not None
    new_rules = set(trend.get("new_rules", []))
    previous_date = trend.get("previous_date")
    by_short = _index_by_short(per_rule)
    relax = _relax_candidates(
        editorconfig_severities, by_short, deltas, has_previous, previous_date
    )
    add, still_firing = _add_and_still_firing(
        per_rule,
        editorconfig_severities,
        deltas,
        new_rules,
        has_previous,
        previous_date,
    )
    return {
        "relax_candidates": relax,
        "add_candidates": add,
        "still_firing": still_firing,
    }

# --------------------------------------------------------------------------
# Report rendering
# --------------------------------------------------------------------------

def _md(text: Any) -> str:
    return str(text).replace("|", "\\|")


def _fmt_delta(value: Optional[int]) -> str:
    return "-" if value is None else f"{value:+d}"


def _report_header_lines(snapshot: Dict[str, Any]) -> List[str]:
    server = snapshot.get("server", {})
    generated = (
        f"Generated {snapshot.get('generated_at_utc', '')} - server "
        f"{server.get('base_url', BASE_URL)} (version {server.get('version') or 'unknown'}, "
        f"status {server.get('status') or 'unknown'}) - method: "
        "`/api/issues/search?facets=rules`, open and resolved mined separately."
    )
    return [f"# SonarQube metrics - {snapshot['date']}", "", generated, ""]


def _headline_lines(
    snapshot: Dict[str, Any], totals: Dict[str, Any]
) -> List[str]:
    lines: List[str] = [
        "## Headline numbers",
        "",
        "| Project | Open | Resolved | Total | Distinct rules |",
        "|---|---:|---:|---:|---:|",
    ]
    for project, doc in snapshot["projects"].items():
        t = doc["totals"]
        lines.append(
            f"| {_md(project)} | {t['open']} | {t['resolved']} | {t['total']} | {t['distinct_rules']} |"
        )
    lines.append(
        f"| **All projects** | **{totals['open']}** | **{totals['resolved']}** | "
        f"**{totals['total']}** | **{totals['distinct_rules']}** |"
    )
    lines.append("")
    return lines


def _top_rules_lines(
    per_rule: Dict[str, Dict[str, Any]],
    severities: Dict[str, str],
    deltas: Dict[str, Dict[str, int]],
    has_previous: bool,
    top_n: int,
) -> List[str]:
    lines: List[str] = [
        f"## Top repeated rules (top {top_n} by total)",
        "",
        "| # | Rule | Name | Open | Resolved | Total | \u0394 total vs prev | editorconfig-pack | Projects |",
        "|---:|---|---|---:|---:|---:|---:|---|---|",
    ]
    ranked = sorted(per_rule.items(), key=lambda kv: (-kv[1]["total"], kv[0]))
    for idx, (rule, entry) in enumerate(ranked[:top_n], start=1):
        severity = severities.get(short_rule_id(rule), "-")
        projects = ", ".join(
            f"{name} ({p['open']}+{p['resolved']})"
            for name, p in sorted(entry["projects"].items())
        )
        delta = deltas.get(rule, {}).get("total_delta") if has_previous else None
        lines.append(
            f"| {idx} | {_md(rule)} | {_md(entry.get('name', ''))} | {entry['open']} | "
            f"{entry['resolved']} | {entry['total']} | {_fmt_delta(delta)} | {severity} | {_md(projects)} |"
        )
    lines.append("")
    return lines


def _trend_changed_lines(deltas: Dict[str, Dict[str, int]]) -> List[str]:
    changed = [
        (rule, deltas[rule])
        for rule in sorted(deltas, key=lambda r: (-abs(deltas[r]["total_delta"]), r))
        if deltas[rule]["total_delta"] != 0 or deltas[rule]["open_delta"] != 0
    ]
    if not changed:
        return ["No rule changed since the previous snapshot.", ""]
    lines: List[str] = [
        "| Rule | \u0394 open | \u0394 resolved | \u0394 total | Open now | Total now |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for rule, d in changed:
        lines.append(
            f"| {_md(rule)} | {_fmt_delta(d['open_delta'])} | {_fmt_delta(d['resolved_delta'])} | "
            f"{_fmt_delta(d['total_delta'])} | {d['current_open']} | {d['current_total']} |"
        )
    lines.append("")
    return lines


def _trend_new_rules_lines(
    trend: Dict[str, Any], per_rule: Dict[str, Dict[str, Any]]
) -> List[str]:
    lines: List[str] = ["### New rules appearing", ""]
    if trend["new_rules"]:
        for rule in trend["new_rules"]:
            e = per_rule[rule]
            lines.append(
                f"- `{rule}` - {_md(e.get('name', ''))}: {e['total']} hits "
                f"({e['open']} open, {e['resolved']} resolved)"
            )
    else:
        lines.append(NONE_BULLET)
    lines.append("")
    return lines


def _trend_gone_quiet_lines(
    trend: Dict[str, Any], deltas: Dict[str, Dict[str, int]]
) -> List[str]:
    lines: List[str] = ["### Rules gone quiet", ""]
    if trend["gone_quiet"]:
        for rule in trend["gone_quiet"]:
            d = deltas[rule]
            lines.append(
                f"- `{rule}` - open {d['previous_open']} -> 0 "
                f"(total {d['previous_total']} -> {d['current_total']})"
            )
    else:
        lines.append(NONE_BULLET)
    lines.append("")
    return lines


def _trend_disappeared_lines(
    trend: Dict[str, Any], deltas: Dict[str, Dict[str, int]]
) -> List[str]:
    if not trend["disappeared"]:
        return []
    lines: List[str] = ["### Rules no longer present at all", ""]
    for rule in trend["disappeared"]:
        lines.append(f"- `{rule}` (was {deltas[rule]['previous_total']} total)")
    lines.append("")
    return lines


def _trend_lines(
    trend: Dict[str, Any],
    per_rule: Dict[str, Dict[str, Any]],
    deltas: Dict[str, Dict[str, int]],
    has_previous: bool,
) -> List[str]:
    lines: List[str] = ["## Trend vs previous snapshot", ""]
    if not has_previous:
        lines.append(
            "No previous snapshot exists yet - this run is the baseline for "
            "future trend comparisons. Deltas, new-rule and gone-quiet "
            "sections start with the next run."
        )
        lines.append("")
        return lines
    lines.append(f"Previous snapshot: **{trend['previous_date']}**.")
    lines.append("")
    lines.extend(_trend_changed_lines(deltas))
    lines.extend(_trend_new_rules_lines(trend, per_rule))
    lines.extend(_trend_gone_quiet_lines(trend, deltas))
    lines.extend(_trend_disappeared_lines(trend, deltas))
    return lines


def _relax_table_lines(items: List[Dict[str, Any]]) -> List[str]:
    if not items:
        return [NONE_BULLET, ""]
    lines: List[str] = [
        "| Rule | Current severity | Open | Total | \u0394 total | Why |",
        "|---|---|---:|---:|---:|---|",
    ]
    for item in items:
        lines.append(
            f"| {item['rule']} | {item['severity']} | {item['open']} | {item['total']} | "
            f"{_fmt_delta(item['total_delta'])} | {_md(item['reason'])} |"
        )
    lines.append("")
    return lines


def _add_table_lines(items: List[Dict[str, Any]]) -> List[str]:
    if not items:
        return [NONE_BULLET, ""]
    lines: List[str] = [
        "| Rule | Name | Open | Total | \u0394 total | Suggested severity | Handling |",
        "|---|---|---:|---:|---:|---|---|",
    ]
    for item in items:
        lines.append(
            f"| {_md(item['rule'])} | {_md(item['name'])} | {item['open']} | {item['total']} | "
            f"{_fmt_delta(item['total_delta'])} | {item['suggested_severity'] or '-'} | {_md(item['handling'])} |"
        )
    lines.append("")
    return lines


def _still_firing_table_lines(items: List[Dict[str, Any]]) -> List[str]:
    if not items:
        return ["- None. No error-severity rule has open issues.", ""]
    lines: List[str] = [
        "| Rule | Name | Open | Total | \u0394 total | Assessment |",
        "|---|---|---:|---:|---:|---|",
    ]
    for item in items:
        lines.append(
            f"| {_md(item['rule'])} | {_md(item['name'])} | {item['open']} | {item['total']} | "
            f"{_fmt_delta(item['total_delta'])} | {_md(item['reason'])} |"
        )
    lines.append("")
    return lines


def _suggestions_lines(
    suggestions: Dict[str, List[Dict[str, Any]]]
) -> List[str]:
    lines: List[str] = [
        "## Severity-tuning suggestions",
        "",
        "Advisory only - nothing here changes severities automatically. "
        "Cross-reference: `editorconfig-pack/.editorconfig`.",
        "",
        "### Candidates to relax (zero new hits)",
        "",
    ]
    lines.extend(_relax_table_lines(suggestions["relax_candidates"]))
    lines.append(
        "### Candidates to add to editorconfig-pack (new/rising repeats not governed yet)"
    )
    lines.append("")
    lines.extend(_add_table_lines(suggestions["add_candidates"]))
    lines.append("### Still firing despite local error severity")
    lines.append("")
    lines.extend(_still_firing_table_lines(suggestions["still_firing"]))
    return lines


def _baseline_lines(per_rule: Dict[str, Dict[str, Any]]) -> List[str]:
    lines: List[str] = [
        f"## Vs original mining baseline ({BASELINE_DATE})",
        "",
        "Reference only: the original 2026-12-02 mining (open + resolved, "
        "editorconfig-pack/README.md) vs this snapshot, by short rule id. "
        "Differences can reflect fixes, re-analyses, or SonarQube purging "
        "closed issues - read alongside the trend section, not instead of it.",
        "",
    ]
    by_short: Dict[str, int] = defaultdict(int)
    for rule, entry in per_rule.items():
        short = short_rule_id(rule)
        if is_dotnet_rule(rule) or short in NON_DOTNET_BASELINE_SHORTS:
            by_short[short] += entry["total"]
    lines.append("| Rule | Baseline | Now | \u0394 |")
    lines.append("|---|---:|---:|---:|")
    for short in sorted(
        set(BASELINE_COUNTS) | set(by_short),
        key=lambda s: (-BASELINE_COUNTS.get(s, 0), s),
    ):
        base = BASELINE_COUNTS.get(short, 0)
        now = by_short.get(short, 0)
        lines.append(f"| {short} | {base} | {now} | {_fmt_delta(now - base)} |")
    lines.append("")
    return lines


def _method_lines(snapshot: Dict[str, Any]) -> List[str]:
    lines: List[str] = [
        "## Method & caveats",
        "",
        "- Counts come from `/api/issues/search` rule facets per project, "
        "`resolved=false` (open) and `resolved=true` mined separately; each "
        "facet sum is checked against the paging total and rebuilt by paging "
        "raw issues if they ever disagree.",
        "- Rule names/severities come from `/api/rules/show` per distinct rule.",
        "- `total` = open + resolved as SonarQube currently stores them. "
        "Closed issues can be purged after re-analysis, so totals are not a "
        "strictly cumulative lifetime counter; trend deltas are still the "
        "right signal for new hits between snapshots taken close together.",
        "- Relax/add suggestions are heuristics over these counts, not "
        "decisions: confirm against the style guide before editing the pack.",
    ]
    mining = snapshot.get("mining", {})
    for warning in mining.get("warnings", []):
        lines.append(f"- Mining warning: {_md(warning)}")
    lines.append("")
    return lines


def shareable_summary(
    snapshot: Dict[str, Any],
    trend: Dict[str, Any],
    suggestions: Dict[str, List[Dict[str, Any]]],
    tool_version: str = "",
    guide_version: str = "",
    top_n: int = 10,
) -> str:
    """Compact, paste-ready metrics summary for guide-feedback issues.

    Rule ids and counts only: no code, file paths, project keys, or
    server data, so adopters can paste it into a public issue safely.
    """
    totals = snapshot["totals"]
    per_rule = _per_rule(snapshot)
    ranked = sorted(
        per_rule.items(), key=lambda kv: (-kv[1]["total"], kv[0])
    )[:top_n]
    version_bits = []
    if tool_version:
        version_bits.append(f"slopthreshold {tool_version}")
    if guide_version:
        version_bits.append(f"guide v{guide_version}")
    version_bits.append(f"date {snapshot['date']}")
    lines = [
        "slopthreshold metrics - shareable summary",
        " | ".join(version_bits),
        (
            f"projects mined: {len(snapshot['projects'])} | issues: "
            f"open {totals['open']}, resolved {totals['resolved']}, "
            f"total {totals['total']} | distinct rules: {totals['distinct_rules']}"
        ),
        "top rules (rule: open/resolved/total):",
    ]
    for rule, entry in ranked:
        lines.append(
            f"  {rule}: {entry['open']}/{entry['resolved']}/{entry['total']}"
        )
    if trend.get("previous_date"):
        lines.append(
            f"trend vs {trend['previous_date']}: "
            f"new rules {len(trend['new_rules'])}, "
            f"gone quiet {len(trend['gone_quiet'])}"
        )
    else:
        lines.append("trend: first snapshot (no previous)")
    lines.append(
        f"suggestions: relax {len(suggestions['relax_candidates'])}, "
        f"add {len(suggestions['add_candidates'])}, "
        f"still-firing {len(suggestions['still_firing'])}"
    )
    lines.append(
        "(rule ids and counts only - no code, paths, project keys, or server data)"
    )
    return "\n".join(lines)


def _shareable_lines(
    snapshot: Dict[str, Any],
    trend: Dict[str, Any],
    suggestions: Dict[str, List[Dict[str, Any]]],
    tool_version: str = "",
    guide_version: str = "",
) -> List[str]:
    return [
        "## Shareable summary",
        "",
        "Safe to paste into a guide-feedback issue: rule ids and counts",
        "only, no code, paths, project keys, or server data.",
        "",
        "```text",
        shareable_summary(
            snapshot, trend, suggestions,
            tool_version=tool_version, guide_version=guide_version,
        ),
        "```",
        "",
    ]


def _read_version_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _guide_version(guide_path: Path) -> str:
    try:
        head = "\n".join(
            guide_path.read_text(encoding="utf-8").splitlines()[:8]
        )
    except OSError:
        return ""
    match = re.search(r"\bv(\d+\.\d+)\b", head)
    return match.group(1) if match else ""


def render_report(
    snapshot: Dict[str, Any],
    trend: Dict[str, Any],
    suggestions: Dict[str, List[Dict[str, Any]]],
    top_n: int = 25,
    tool_version: str = "",
    guide_version: str = "",
) -> str:
    per_rule = _per_rule(snapshot)
    severities = snapshot.get("editorconfig", {}).get("severities", {})
    deltas = trend.get("deltas", {})
    has_previous = trend.get("previous_date") is not None
    totals = snapshot["totals"]
    lines: List[str] = []
    lines.extend(_report_header_lines(snapshot))
    lines.extend(_headline_lines(snapshot, totals))
    lines.extend(_top_rules_lines(per_rule, severities, deltas, has_previous, top_n))
    lines.extend(_trend_lines(trend, per_rule, deltas, has_previous))
    lines.extend(_suggestions_lines(suggestions))
    lines.extend(_baseline_lines(per_rule))
    lines.extend(_method_lines(snapshot))
    lines.extend(
        _shareable_lines(snapshot, trend, suggestions, tool_version, guide_version)
    )
    return "\n".join(lines)

# --------------------------------------------------------------------------
# Snapshot file handling
# --------------------------------------------------------------------------

_SNAPSHOT_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.json$")


def find_previous_snapshot(snapshot_dir: Path, current_date: str) -> Optional[Path]:
    """Latest snapshot file dated strictly before current_date, if any."""
    candidates = []
    if snapshot_dir.is_dir():
        for path in snapshot_dir.iterdir():
            match = _SNAPSHOT_RE.match(path.name)
            if match and match.group(1) < current_date:
                candidates.append((match.group(1), path))
    if not candidates:
        return None
    return max(candidates)[1]


def load_snapshot(path: Path) -> Dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


# --------------------------------------------------------------------------
# Live SonarQube access (lazy credential import; never prints secrets)
# --------------------------------------------------------------------------

def _sonar_call(path: str) -> Dict[str, Any]:
    import urllib.request

    try:
        sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
        from dynamic_credentials import add_surrogate_to_request, read_json_response
    except ImportError:  # CI: no Muse credential helper; SONAR_TOKEN env is used
        add_surrogate_to_request = None

        def read_json_response(resp):
            import json as _json
            return _json.loads(resp.read().decode("utf-8"))

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):  # noqa: D102
            raise RuntimeError("redirect refused, verify the endpoint")

    # Cloudflare bans Python-urllib's default UA (Error 1010); send a browser UA.
    headers = {"Accept": "application/json", "User-Agent": BROWSER_UA}
    request_hook = None
    token = os.environ.get("SONAR_TOKEN", "")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif add_surrogate_to_request is not None:
        def request_hook(request):
            add_surrogate_to_request(
                request, CONNECTOR_NAME, allowed_hosts=["sonar.hassanragai.dev"]
            )
    else:
        raise RuntimeError("no Sonar auth: set SONAR_TOKEN or run where the Muse credential helper exists")
    opener = urllib.request.build_opener(NoRedirect())
    with open_https(BASE_URL + path, headers=headers, timeout=30,
                    opener=opener, request_hook=request_hook) as resp:
        return read_json_response(resp)


def fetch_project_counts(
    project_key: str,
) -> Tuple[Dict[str, Dict[str, int]], Dict[str, Any]]:
    """Mine open+resolved rule counts for one project via rule facets.

    Falls back to paging raw issues (ps=500) if a facet sum disagrees with
    the paging total. Returns ({"open": {...}, "resolved": {...}}, meta).
    """
    import urllib.parse

    result: Dict[str, Dict[str, int]] = {}
    meta: Dict[str, Any] = {"facet_checks": [], "fallback_used": False, "warnings": []}
    quoted = urllib.parse.quote(project_key)
    for state, resolved in (("open", "false"), ("resolved", "true")):
        payload = _sonar_call(
            f"/api/issues/search?componentKeys={quoted}&ps=1&facets=rules&resolved={resolved}"
        )
        counts, paging_total, facet_sum = parse_facet_rules(payload)
        check = {
            "state": state,
            "paging_total": paging_total,
            "facet_sum": facet_sum,
            "ok": paging_total == facet_sum,
        }
        meta["facet_checks"].append(check)
        if paging_total != facet_sum:
            meta["fallback_used"] = True
            meta["warnings"].append(
                f"{project_key} {state}: facet sum {facet_sum} != paging total "
                f"{paging_total}; rebuilt counts by paging raw issues"
            )
            issues: List[Dict[str, Any]] = []
            page = 1
            while True:
                page_payload = _sonar_call(
                    f"/api/issues/search?componentKeys={quoted}&ps=500&p={page}&resolved={resolved}"
                )
                batch = page_payload.get("issues", [])
                issues.extend(batch)
                total = int(page_payload.get("paging", {}).get("total", 0))
                if len(issues) >= total or not batch:
                    break
                page += 1
            counts = count_rules_from_issues(issues)
        result[state] = counts
    return result, meta


def fetch_rule_metadata(rule_keys: Iterable[str]) -> Tuple[Dict[str, Dict[str, str]], List[str]]:
    """Rule name/severity/type per distinct rule via /api/rules/show."""
    import urllib.parse

    metadata: Dict[str, Dict[str, str]] = {}
    warnings: List[str] = []
    for rule in sorted(set(rule_keys)):
        try:
            payload = _sonar_call(f"/api/rules/show?key={urllib.parse.quote(rule)}")
            doc = payload.get("rule", {})
            metadata[rule] = {
                "name": doc.get("name", short_rule_id(rule)),
                "severity": doc.get("severity", ""),
                "type": doc.get("type", ""),
            }
        except Exception as exc:  # keep mining; name falls back to the id
            metadata[rule] = {"name": short_rule_id(rule), "severity": "", "type": ""}
            warnings.append(f"rules/show failed for {rule}: {type(exc).__name__}")
    return metadata, warnings


def fetch_server_status() -> Dict[str, str]:
    try:
        payload = _sonar_call("/api/system/status")
        return {
            "base_url": BASE_URL,
            "version": str(payload.get("version", "")),
            "status": str(payload.get("status", "")),
        }
    except Exception:
        return {"base_url": BASE_URL, "version": "", "status": ""}


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _prepare_out_dirs(
    args: argparse.Namespace,
) -> Tuple[Path, Path, Path]:
    script_dir = Path(__file__).resolve().parent
    out_dir = resolve_under(args.out_dir, Path.cwd()) if args.out_dir else script_dir
    snapshot_dir = out_dir / "snapshots"
    report_dir = out_dir / "reports"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)
    return script_dir, snapshot_dir, report_dir


def _load_severities(
    args: argparse.Namespace, script_dir: Path
) -> Tuple[Path, Dict[str, str]]:
    editorconfig_path = (
        Path(args.editorconfig)
        if args.editorconfig
        else script_dir.parent / "editorconfig-pack" / ".editorconfig"
    )
    if editorconfig_path.is_file():
        severities = parse_editorconfig_severities(
            read_text_under(editorconfig_path, Path.cwd())
        )
        return editorconfig_path, severities
    print(f"warning: editorconfig not found at {editorconfig_path}", file=sys.stderr)
    return editorconfig_path, {}


def _load_offline_raw(
    args: argparse.Namespace, mining_meta: Dict[str, Any]
) -> Tuple[
    Dict[str, Dict[str, Dict[str, int]]],
    Dict[str, Dict[str, str]],
    Dict[str, str],
    Dict[str, str],
]:
    raw = json.loads(read_text_under(args.offline_raw, Path.cwd()))
    per_project = raw["per_project"]
    rule_metadata = raw.get("rule_metadata", {})
    server = raw.get(
        "server", {"base_url": BASE_URL, "version": "", "status": ""}
    )
    mining_meta["offline_raw"] = str(args.offline_raw)
    project_keys = {name: PROJECTS.get(name, "") for name in per_project}
    return per_project, rule_metadata, server, project_keys


def _mine_live(
    args: argparse.Namespace, mining_meta: Dict[str, Any]
) -> Optional[
    Tuple[
        Dict[str, Dict[str, Dict[str, int]]],
        Dict[str, Dict[str, str]],
        Dict[str, str],
        Dict[str, str],
    ]
]:
    project_names = (
        [p.strip() for p in args.projects.split(",") if p.strip()]
        if args.projects
        else list(PROJECTS)
    )
    unknown = [p for p in project_names if p not in PROJECTS]
    if unknown:
        print(f"error: unknown project(s): {', '.join(unknown)}", file=sys.stderr)
        return None
    project_keys = {name: PROJECTS[name] for name in project_names}
    server = fetch_server_status()
    per_project: Dict[str, Dict[str, Dict[str, int]]] = {}
    for name in project_names:
        counts, meta = fetch_project_counts(project_keys[name])
        per_project[name] = counts
        mining_meta["projects"][name] = meta
        mining_meta["warnings"].extend(meta.get("warnings", []))
    all_rules = [
        rule
        for split in per_project.values()
        for state_counts in split.values()
        for rule in state_counts
    ]
    rule_metadata, meta_warnings = fetch_rule_metadata(all_rules)
    mining_meta["warnings"].extend(meta_warnings)
    return per_project, rule_metadata, server, project_keys


def _write_outputs(
    snapshot_dir: Path,
    report_dir: Path,
    date: str,
    snapshot: Dict[str, Any],
    report: str,
) -> Tuple[Path, Path]:
    snapshot_path = snapshot_dir / f"{date}.json"
    report_path = report_dir / f"{date}.md"
    snapshot_path.write_text(
        json.dumps(snapshot, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report_path.write_text(report, encoding="utf-8")
    return snapshot_path, report_path


def _print_summary(
    snapshot_path: Path,
    report_path: Path,
    per_project: Dict[str, Dict[str, Dict[str, int]]],
    snapshot: Dict[str, Any],
    trend: Dict[str, Any],
    suggestions: Dict[str, List[Dict[str, Any]]],
) -> None:
    totals = snapshot["totals"]
    print(f"snapshot: {snapshot_path}")
    print(f"report:   {report_path}")
    print(
        f"projects={len(per_project)} open={totals['open']} "
        f"resolved={totals['resolved']} total={totals['total']} "
        f"distinct_rules={totals['distinct_rules']}"
    )
    print(
        f"previous_snapshot={trend['previous_date'] or 'none'} "
        f"new_rules={len(trend['new_rules'])} gone_quiet={len(trend['gone_quiet'])} "
        f"relax={len(suggestions['relax_candidates'])} "
        f"add={len(suggestions['add_candidates'])} "
        f"still_firing={len(suggestions['still_firing'])}"
    )


def run(args: argparse.Namespace) -> int:
    script_dir, snapshot_dir, report_dir = _prepare_out_dirs(args)
    date = args.date or datetime.now().astimezone().strftime("%Y-%m-%d")
    editorconfig_path, severities = _load_severities(args, script_dir)
    mining_meta: Dict[str, Any] = {"warnings": [], "projects": {}}
    if args.offline_raw:
        per_project, rule_metadata, server, project_keys = _load_offline_raw(
            args, mining_meta
        )
    else:
        live = _mine_live(args, mining_meta)
        if live is None:
            return 2
        per_project, rule_metadata, server, project_keys = live
    snapshot = build_snapshot(
        date,
        SnapshotData(
            per_project=per_project,
            project_keys=project_keys,
            rule_metadata=rule_metadata,
            editorconfig_severities=severities,
        ),
        SnapshotMeta(
            editorconfig_path=str(editorconfig_path),
            server=server,
            mining_meta=mining_meta,
        ),
    )
    previous_path = find_previous_snapshot(snapshot_dir, date)
    previous = load_snapshot(previous_path) if previous_path else None
    trend = compute_trend(snapshot, previous)
    suggestions = make_suggestions(snapshot, trend, severities)
    tool_version = _read_version_file(script_dir.parent / "VERSION")
    guide_version = _guide_version(script_dir.parent / "docs" / "style-guide.md")
    report = render_report(
        snapshot, trend, suggestions, top_n=args.top,
        tool_version=tool_version, guide_version=guide_version,
    )
    snapshot_path, report_path = _write_outputs(
        snapshot_dir, report_dir, date, snapshot, report
    )
    _print_summary(snapshot_path, report_path, per_project, snapshot, trend, suggestions)
    print()
    print(
        shareable_summary(
            snapshot, trend, suggestions,
            tool_version=tool_version, guide_version=guide_version,
        )
    )
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--date", help="snapshot date YYYY-MM-DD (default: today, local)")
    parser.add_argument("--out-dir", help="output root (default: this script's folder)")
    parser.add_argument(
        "--editorconfig",
        help="path to editorconfig-pack/.editorconfig (default: ../editorconfig-pack/.editorconfig)",
    )
    parser.add_argument(
        "--projects",
        help="comma-separated project names (default: all house projects)",
    )
    parser.add_argument("--top", type=int, default=25, help="rows in the top-rules table")
    parser.add_argument(
        "--offline-raw",
        help="JSON file with per_project/rule_metadata; skip network (testing/demo)",
    )
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
