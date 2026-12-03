#!/usr/bin/env python3
"""Check drift between the SonarQube C# quality profile and the local
editorconfig pack.

Compares, per C# quality profile actually used by the house projects:

* SonarQube active rules (``/api/qualityprofiles/search`` to discover the
  profile per project, then ``/api/rules/search`` with ``qprofile`` +
  ``activation=true`` + ``f=...,actives`` for the profile severities), with
* ``dotnet_diagnostic.Sxxxx.severity`` lines in
  ``editorconfig-pack/.editorconfig`` (SonarAnalyzer.CSharp diagnostics).

Presence/absence is the primary drift; severity-class mismatch is
secondary. Exit code 1 means drift, 0 means clean, 2 means the check
itself failed (auth, network, bad input). See README.md for the severity
mapping, the mirrorability rules (server-only / taint) and CI usage.

Auth follows the custom.sonarqube connector pattern: inside Muse the
stored credential is attached as a surrogate (never printed); in CI set
SONAR_TOKEN and it is sent as a Bearer header. Use --auth to force a mode.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from safe_paths import read_text_under, resolve_under, write_text_under  # noqa: E402

DEFAULT_SONAR_URL = "https://sonar.hassanragai.dev"
DEFAULT_LANGUAGE = "cs"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# House projects whose C# profile is checked by default: name -> project key.
DEFAULT_PROJECTS = {
    "Essentials": "ZHEAISNSAABN_ZhEaIsNsAaBn.Essentials_46150f9b-9ffd-49a9-96d1-3241c6e39fd0",
    "Libraries.V1": "ZHEAISNSAABN_ZhEaIsNsAaBn.Libraries.V1_0acb29d0-de5a-4470-8561-ba6218da007b",
    "MarketPulse": "ZHEAISNSAABN_ZhEaIsNsAaBn.MarketPulse_294a1803-0b28-4363-bd29-bb25f32f9158",
    "Sql": "ZHEAISNSAABN_ZhEaIsNsAaBn.Sql_706d02f9-2a15-4408-a166-5278b47aaaf7",
}

# ---------------------------------------------------------------------------
# Severity mapping
# ---------------------------------------------------------------------------

# Sonar profile severity -> expected editorconfig severity.
SONAR_TO_LOCAL = {
    "BLOCKER": "error",
    "CRITICAL": "error",
    "MAJOR": "warning",
    "MINOR": "suggestion",
    "INFO": "suggestion",
}
SONAR_SEVERITY_ORDER = {"BLOCKER": 0, "CRITICAL": 1, "MAJOR": 2, "MINOR": 3, "INFO": 4}
LOCAL_RANK = {"error": 3, "warning": 2, "suggestion": 1, "none": 0}
# Build-gate classes. Under TreatWarningsAsErrors (the pack sets it),
# error and warning both fail the build, so they share the blocking class.
LOCAL_CLASS = {"error": "blocking", "warning": "blocking", "suggestion": "advisory", "none": "off"}
VALID_LOCAL_SEVERITIES = {"error", "warning", "suggestion", "none", "silent", "default"}

# Repositories whose rules have no SonarAnalyzer.CSharp Roslyn diagnostic
# and therefore cannot be mirrored in .editorconfig. Reported as
# informational, excluded from drift and from the exit code.
SERVER_ONLY_REPOS = {"csharparchitecture"}
# Taint/security rules: diagnostic IDs exist and severities are
# configurable, but full taint evaluation needs the Sonar scanner.
# Counted as mirrorable drift (tagged kind=security_taint) unless
# --exclude-taint moves them to informational.
TAINT_REPOS = {"roslyn.sonaranalyzer.security.cs"}

S_RULE_RE = re.compile(r"^S\d+$")
DIAGNOSTIC_RE = re.compile(r"^dotnet_diagnostic\.([^.]+)\.severity$")


def map_sonar_severity(sonar_severity: str) -> str:
    """Map a Sonar severity to the expected editorconfig severity."""
    try:
        return SONAR_TO_LOCAL[sonar_severity.strip().upper()]
    except KeyError:
        raise ValueError(f"unknown Sonar severity: {sonar_severity!r}") from None


def rule_sort_key(rule_id: str) -> tuple[int, str]:
    """Sort S-ids numerically (S101 before S1006), others last."""
    if S_RULE_RE.match(rule_id):
        return (int(rule_id[1:]), rule_id)
    return (10**9, rule_id)


def sonar_sort_key(entry: dict) -> tuple[int, int, str]:
    sev = entry.get("sonar_severity") or entry.get("severity") or ""
    return (SONAR_SEVERITY_ORDER.get(sev, 99), *rule_sort_key(entry.get("id", "")))


# ---------------------------------------------------------------------------
# Editorconfig parsing
# ---------------------------------------------------------------------------


@dataclass
class LocalRule:
    id: str
    severity: str | None  # normalized: error/warning/suggestion/none, None = unspecified ("default")
    raw_severity: str
    line: int
    section: str

    @property
    def enabled(self) -> bool:
        return self.severity in ("error", "warning", "suggestion")


@dataclass
class EditorconfigParse:
    rules: dict[str, LocalRule] = field(default_factory=dict)
    duplicates: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    non_s_diagnostics: int = 0


def parse_editorconfig_text(text: str) -> EditorconfigParse:
    """Parse dotnet_diagnostic.Sxxxx.severity lines from editorconfig text.

    Last occurrence wins (editorconfig semantics). Comments (# / ; at line
    start), blank lines and non-diagnostic keys are ignored. Keys and
    values are case-insensitive. ``silent`` normalizes to ``none``;
    ``default`` means unspecified (severity None). Non-S diagnostics
    (IDE*, CA*, MA*, ...) are counted but not returned as rules.
    """
    result = EditorconfigParse()
    section = ""
    seen: dict[str, list[int]] = {}
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip().lower()
        value = value.strip().lower()
        m = DIAGNOSTIC_RE.match(key)
        if not m:
            continue
        diag_id = m.group(1).upper()
        # A severity value is a single token; ignore anything after it.
        token = value.split()[0] if value.split() else ""
        if not S_RULE_RE.match(diag_id):
            result.non_s_diagnostics += 1
            continue
        if token not in VALID_LOCAL_SEVERITIES:
            result.warnings.append(
                f"line {lineno}: {diag_id} has unrecognized severity {token!r}; treated as unspecified"
            )
            token = "default"
        normalized: str | None
        if token == "silent":
            normalized = "none"
        elif token == "default":
            normalized = None
        else:
            normalized = token
        seen.setdefault(diag_id, []).append(lineno)
        result.rules[diag_id] = LocalRule(
            id=diag_id, severity=normalized, raw_severity=token, line=lineno, section=section
        )
    for diag_id, lines in sorted(seen.items(), key=lambda kv: rule_sort_key(kv[0])):
        if len(lines) > 1:
            result.duplicates.append({"id": diag_id, "lines": lines, "kept_line": lines[-1]})
    return result


def parse_editorconfig(path: Path) -> EditorconfigParse:
    return parse_editorconfig_text(read_text_under(path, Path.cwd(), encoding="utf-8-sig"))


# ---------------------------------------------------------------------------
# Sonar data model + payload parsing
# ---------------------------------------------------------------------------


@dataclass
class SonarRule:
    key: str  # e.g. "csharpsquid:S2306"
    id: str  # e.g. "S2306"
    repo: str
    name: str
    type: str
    status: str
    scope: str
    default_severity: str
    profile_severity: str | None = None  # from actives; None when not active
    params: list = field(default_factory=list)
    is_external: bool = False

    @property
    def severity(self) -> str:
        return self.profile_severity or self.default_severity

    @property
    def kind(self) -> str:
        if self.repo in SERVER_ONLY_REPOS:
            return "server_only"
        if self.repo in TAINT_REPOS:
            return "security_taint"
        return "mirrorable"


def split_rule_key(key: str) -> tuple[str, str]:
    repo, _, rule_id = key.rpartition(":")
    return (repo or "unknown", rule_id or key)


def parse_rules_search_payload(payload: dict, profile_key: str | None = None) -> list[SonarRule]:
    """Parse one /api/rules/search page. Profile severities come from the
    top-level ``actives`` map (requested with f=...,actives); the rule's
    own ``severity`` field is only the default."""
    actives = payload.get("actives") or {}
    rules: list[SonarRule] = []
    for raw in payload.get("rules", []):
        key = raw.get("key", "")
        repo, rule_id = split_rule_key(key)
        profile_severity = None
        params: list = []
        for active in actives.get(key, []):
            if profile_key is None or active.get("qProfile") == profile_key:
                profile_severity = active.get("severity")
                params = active.get("params") or []
                break
        rules.append(
            SonarRule(
                key=key,
                id=rule_id,
                repo=raw.get("repo") or repo,
                name=raw.get("name", ""),
                type=raw.get("type", ""),
                status=raw.get("status", ""),
                scope=raw.get("scope", ""),
                default_severity=raw.get("severity", ""),
                profile_severity=profile_severity,
                params=params,
                is_external=bool(raw.get("isExternal")),
            )
        )
    return rules


def merge_rule_pages(pages: list[dict], profile_key: str | None = None) -> list[SonarRule]:
    merged: dict[str, SonarRule] = {}
    for page in pages:
        for rule in parse_rules_search_payload(page, profile_key=profile_key):
            merged[rule.key] = rule
    return list(merged.values())


# ---------------------------------------------------------------------------
# Sonar API client
# ---------------------------------------------------------------------------


class SonarError(RuntimeError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):  # noqa: D102 - refuse redirects on authed calls
        raise SonarError("redirect refused; verify the Sonar endpoint")


class SonarClient:
    """Minimal SonarQube REST client following the connector pattern.

    auth="auto": SONAR_TOKEN env (Bearer) if set, else the Muse
    surrogate credential if importable, else unauthenticated.
    Secrets are never logged or included in errors.
    """

    def __init__(
        self,
        base_url: str = DEFAULT_SONAR_URL,
        auth: str = "auto",
        token_env: str = "SONAR_TOKEN",
        timeout: int = 30,
        page_size: int = 500,
    ):
        self.base_url = base_url.rstrip("/")
        self.host = urllib.parse.urlparse(self.base_url).netloc
        self.timeout = timeout
        self.page_size = page_size
        self.auth_mode = self._resolve_auth(auth, token_env)
        self._token = os.environ.get(token_env) if self.auth_mode == "env" else None

    def _resolve_auth(self, auth: str, token_env: str) -> str:
        if auth == "env":
            if not os.environ.get(token_env):
                raise SonarError(f"--auth env requires ${token_env} to be set")
            return "env"
        if auth in ("surrogate", "none"):
            return auth
        if auth == "auto":
            if os.environ.get(token_env):
                return "env"
            try:
                sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
                import dynamic_credentials  # noqa: F401

                return "surrogate"
            except Exception:
                return "none"
        raise SonarError(f"unknown auth mode: {auth!r}")

    def _get_json(self, path: str, params: dict | None = None) -> dict:
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url)
        req.add_header("Accept", "application/json")
        # Cloudflare in front of sonar.hassanragai.dev bans the default
        # Python-urllib UA (Error 1010); send a browser UA (connector note).
        req.add_header("User-Agent", BROWSER_UA)
        if self.auth_mode == "env":
            req.add_header("Authorization", f"Bearer {self._token}")
        elif self.auth_mode == "surrogate":
            sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
            from dynamic_credentials import add_surrogate_to_request

            add_surrogate_to_request(req, "custom.sonarqube", allowed_hosts=[self.host])
        opener = urllib.request.build_opener(_NoRedirect())
        try:
            with opener.open(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:500]
            except Exception:
                pass
            hint = ""
            if exc.code in (401, 403):
                hint = " (check token/auth mode; a Cloudflare 1010 body means the UA was rejected, not the token)"
            raise SonarError(f"GET {path} failed: HTTP {exc.code}{hint} {detail}".strip()) from None
        except Exception as exc:  # network, timeout, redirect refusal
            raise SonarError(f"GET {path} failed: {exc}") from None
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            raise SonarError(f"GET {path} returned non-JSON output") from None

    def get_project_profiles(self, project_key: str, language: str = DEFAULT_LANGUAGE) -> list[dict]:
        payload = self._get_json(
            "/api/qualityprofiles/search", {"project": project_key, "language": language}
        )
        return [p for p in payload.get("profiles", []) if p.get("language") == language]

    def get_profiles(self, language: str = DEFAULT_LANGUAGE) -> list[dict]:
        payload = self._get_json("/api/qualityprofiles/search", {"language": language})
        return payload.get("profiles", [])

    def _search_rules(self, params: dict, profile_key: str | None = None) -> list[SonarRule]:
        pages: list[dict] = []
        page = 1
        total: int | None = None
        while True:
            page_params = dict(params, ps=self.page_size, p=page)
            payload = self._get_json("/api/rules/search", page_params)
            pages.append(payload)
            paging = payload.get("paging") or {}
            total = paging.get("total", payload.get("total"))
            collected = sum(len(p.get("rules", [])) for p in pages)
            if total is None or collected >= total or not payload.get("rules"):
                break
            page += 1
        return merge_rule_pages(pages, profile_key=profile_key)

    def get_active_rules(self, profile_key: str, language: str = DEFAULT_LANGUAGE) -> list[SonarRule]:
        return self._search_rules(
            {
                "languages": language,
                "qprofile": profile_key,
                "activation": "true",
                "f": "name,severity,status,actives,repo,scope,isExternal",
            },
            profile_key=profile_key,
        )

    def get_all_rules(self, language: str = DEFAULT_LANGUAGE) -> list[SonarRule]:
        return self._search_rules(
            {"languages": language, "f": "name,severity,status,repo,scope,isExternal"}
        )


# ---------------------------------------------------------------------------
# Allowlist
# ---------------------------------------------------------------------------


def load_allowlist(path: Path | None) -> dict[str, str]:
    """Load intentional-drift allowlist: JSON {id: reason} or text lines
    ``S1234 reason`` / ``S1234 # reason``. Returns id -> reason."""
    if path is None:
        return {}
    text = read_text_under(path, Path.cwd(), encoding="utf-8-sig").strip()
    if not text:
        return {}
    if text.startswith("{"):
        data = json.loads(text)
        return {str(k).upper(): str(v) for k, v in data.items()}
    allow: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.replace("#", " ", 1).split(None, 1)
        rule_id = parts[0].upper()
        if S_RULE_RE.match(rule_id):
            allow[rule_id] = parts[1].strip() if len(parts) > 1 else ""
    return allow


# ---------------------------------------------------------------------------
# Drift classification
# ---------------------------------------------------------------------------


def classify_severity_mismatch(
    sonar_severity: str, local_severity: str, severity_mode: str = "exact"
) -> dict | None:
    """Return mismatch detail, or None when severities agree.

    exact mode: mismatch when local != mapped Sonar severity.
    class mode: mismatch only when the build-gate class differs
    (blocking = error/warning, advisory = suggestion, off = none).
    ``material`` always means the class differs.
    """
    expected = map_sonar_severity(sonar_severity)
    exact_mismatch = local_severity != expected
    class_mismatch = LOCAL_CLASS[local_severity] != LOCAL_CLASS[expected]
    is_mismatch = class_mismatch if severity_mode == "class" else exact_mismatch
    if not is_mismatch:
        return None
    delta = LOCAL_RANK[local_severity] - LOCAL_RANK[expected]
    return {
        "sonar_severity": sonar_severity,
        "expected_local": expected,
        "actual_local": local_severity,
        "direction": "local_stricter" if delta > 0 else "local_looser",
        "rank_delta": delta,
        "exact_mismatch": exact_mismatch,
        "class_mismatch": class_mismatch,
        "material": class_mismatch,
    }


def _rule_entry(rule: SonarRule, **extra) -> dict:
    entry = {
        "id": rule.id,
        "key": rule.key,
        "repo": rule.repo,
        "kind": rule.kind,
        "name": rule.name,
        "type": rule.type,
        "status": rule.status,
        "scope": rule.scope,
        "sonar_severity": rule.severity,
        "expected_local": map_sonar_severity(rule.severity) if rule.severity in SONAR_TO_LOCAL else None,
    }
    if rule.params:
        entry["params"] = rule.params
    entry.update(extra)
    return entry


def classify_drift(
    active_rules: list[SonarRule],
    all_rules: list[SonarRule],
    local: EditorconfigParse,
    allowlist: dict[str, str] | None = None,
    severity_mode: str = "exact",
    exclude_taint: bool = False,
) -> dict:
    """Classify drift for one profile. Pure function (unit-testable)."""
    allowlist = allowlist or {}
    # Index Sonar rules by S-id. S-ids are unique across repos today; if a
    # future server duplicates one, keep the most severe and flag it.
    collisions: list[dict] = []

    def index_by_id(rules: list[SonarRule]) -> dict[str, SonarRule]:
        by_id: dict[str, SonarRule] = {}
        for rule in rules:
            if not S_RULE_RE.match(rule.id):
                continue
            existing = by_id.get(rule.id)
            if existing is None:
                by_id[rule.id] = rule
            else:
                collisions.append({"id": rule.id, "keys": [existing.key, rule.key]})
                if SONAR_SEVERITY_ORDER.get(rule.severity, 99) < SONAR_SEVERITY_ORDER.get(
                    existing.severity, 99
                ):
                    by_id[rule.id] = rule
        return by_id

    active_by_id = index_by_id(active_rules)
    all_by_id = index_by_id(all_rules)

    def is_drift_relevant(rule: SonarRule) -> bool:
        if rule.kind == "server_only":
            return False
        if exclude_taint and rule.kind == "security_taint":
            return False
        return True

    missing: list[dict] = []
    disabled_locally: list[dict] = []
    mismatches: list[dict] = []
    server_only: list[dict] = []
    informational_taint: list[dict] = []
    allowlisted: list[dict] = []
    matched: list[str] = []

    for rule_id in sorted(active_by_id, key=rule_sort_key):
        rule = active_by_id[rule_id]
        if not is_drift_relevant(rule):
            target = informational_taint if rule.kind == "security_taint" else server_only
            target.append(_rule_entry(rule, reason="excluded_from_drift"))
            continue
        local_rule = local.rules.get(rule_id)
        if local_rule is None:
            entry = _rule_entry(rule, local_state="absent")
            (allowlisted if rule_id in allowlist else missing).append(
                {**entry, "allowlist_reason": allowlist[rule_id]} if rule_id in allowlist else entry
            )
        elif local_rule.severity is None:
            entry = _rule_entry(
                rule, local_state="unspecified_default", local_line=local_rule.line
            )
            (allowlisted if rule_id in allowlist else missing).append(
                {**entry, "allowlist_reason": allowlist[rule_id]} if rule_id in allowlist else entry
            )
        elif local_rule.severity == "none":
            entry = _rule_entry(
                rule,
                local_state="disabled",
                actual_local="none",
                local_line=local_rule.line,
            )
            (allowlisted if rule_id in allowlist else disabled_locally).append(
                {**entry, "allowlist_reason": allowlist[rule_id]} if rule_id in allowlist else entry
            )
        else:
            mismatch = classify_severity_mismatch(rule.severity, local_rule.severity, severity_mode)
            if mismatch is None:
                matched.append(rule_id)
            else:
                entry = _rule_entry(rule, local_line=local_rule.line, **mismatch)
                if rule_id in allowlist:
                    allowlisted.append({**entry, "allowlist_reason": allowlist[rule_id]})
                else:
                    mismatches.append(entry)

    local_not_active: list[dict] = []
    for rule_id in sorted(local.rules, key=rule_sort_key):
        local_rule = local.rules[rule_id]
        if not local_rule.enabled:
            continue  # disabled/unspecified locally: drift only if Sonar activates it (handled above)
        if rule_id in active_by_id and is_drift_relevant(active_by_id[rule_id]):
            continue
        known = all_by_id.get(rule_id)
        if rule_id in active_by_id:
            # Active but server-only/taint-excluded: a local line cannot mirror it.
            state = "active_server_only" if active_by_id[rule_id].kind == "server_only" else "active_excluded_taint"
            entry = {
                "id": rule_id,
                "state": state,
                "actual_local": local_rule.severity,
                "local_line": local_rule.line,
                "key": active_by_id[rule_id].key,
                "name": active_by_id[rule_id].name,
            }
        elif known is not None:
            state = "inactive_deprecated" if known.status == "DEPRECATED" else "inactive"
            entry = {
                "id": rule_id,
                "state": state,
                "actual_local": local_rule.severity,
                "local_line": local_rule.line,
                "key": known.key,
                "name": known.name,
                "sonar_severity": known.default_severity,
                "status": known.status,
            }
        else:
            entry = {
                "id": rule_id,
                "state": "unknown_absent",
                "actual_local": local_rule.severity,
                "local_line": local_rule.line,
            }
        if rule_id in allowlist:
            allowlisted.append({**entry, "allowlist_reason": allowlist[rule_id]})
        else:
            local_not_active.append(entry)

    missing.sort(key=sonar_sort_key)
    disabled_locally.sort(key=sonar_sort_key)
    mismatches.sort(key=sonar_sort_key)
    server_only.sort(key=sonar_sort_key)
    informational_taint.sort(key=sonar_sort_key)

    counts = {
        "sonar_active": len(active_by_id),
        "sonar_active_mirrorable": sum(1 for r in active_by_id.values() if is_drift_relevant(r)),
        "server_only_active": len(server_only),
        "taint_excluded": len(informational_taint),
        "local_s_rules": len(local.rules),
        "local_enabled": sum(1 for r in local.rules.values() if r.enabled),
        "matched": len(matched),
        "missing_locally": len(missing),
        "disabled_locally": len(disabled_locally),
        "local_not_active": len(local_not_active),
        "severity_mismatch": len(mismatches),
        "severity_mismatch_material": sum(1 for m in mismatches if m["material"]),
        "allowlisted": len(allowlisted),
    }
    return {
        "counts": counts,
        "missing_locally": missing,
        "disabled_locally": disabled_locally,
        "local_not_active": local_not_active,
        "severity_mismatches": mismatches,
        "server_only_active": server_only,
        "informational_taint": informational_taint,
        "allowlisted": allowlisted,
        "matched": sorted(matched, key=rule_sort_key),
        "id_collisions": collisions,
    }


def has_drift(classified: dict, fail_on: str = "any") -> bool:
    counts = classified["counts"]
    presence = counts["missing_locally"] + counts["disabled_locally"] + counts["local_not_active"]
    if fail_on == "never":
        return False
    if fail_on == "presence":
        return presence > 0
    if fail_on == "material":
        return presence > 0 or counts["severity_mismatch_material"] > 0
    return presence > 0 or counts["severity_mismatch"] > 0  # any


# ---------------------------------------------------------------------------
# Orchestration + reporting
# ---------------------------------------------------------------------------


def discover_profiles(client, projects: dict[str, str], language: str) -> list[dict]:
    """Group projects by the C# profile each one actually uses."""
    by_key: dict[str, dict] = {}
    for name, project_key in projects.items():
        profiles = client.get_project_profiles(project_key, language)
        if not profiles:
            raise SonarError(f"no {language} quality profile found for project {name} ({project_key})")
        profile = profiles[0]
        group = by_key.setdefault(profile["key"], {"profile": profile, "projects": []})
        group["projects"].append({"name": name, "key": project_key})
    return list(by_key.values())


def run_check(
    client,
    editorconfig_path: Path,
    projects: dict[str, str] | None = None,
    profile_key: str | None = None,
    language: str = DEFAULT_LANGUAGE,
    allowlist: dict[str, str] | None = None,
    severity_mode: str = "exact",
    fail_on: str = "any",
    exclude_taint: bool = False,
    sonar_url: str = DEFAULT_SONAR_URL,
) -> dict:
    local = parse_editorconfig(editorconfig_path)
    if profile_key:
        matches = [p for p in client.get_profiles(language) if p.get("key") == profile_key]
        if not matches:
            raise SonarError(f"quality profile {profile_key} not found for language {language}")
        groups = [{"profile": matches[0], "projects": []}]
    else:
        groups = discover_profiles(client, projects or DEFAULT_PROJECTS, language)

    all_rules = client.get_all_rules(language)
    profile_reports: list[dict] = []
    any_drift = False
    for group in groups:
        profile = group["profile"]
        active_rules = client.get_active_rules(profile["key"], language)
        classified = classify_drift(
            active_rules,
            all_rules,
            local,
            allowlist=allowlist,
            severity_mode=severity_mode,
            exclude_taint=exclude_taint,
        )
        drift = has_drift(classified, fail_on)
        any_drift = any_drift or drift
        warnings: list[str] = []
        expected_count = profile.get("activeRuleCount")
        if expected_count is not None and expected_count != len(active_rules):
            warnings.append(
                f"profile activeRuleCount={expected_count} but rules/search returned {len(active_rules)} active rules"
            )
        profile_reports.append(
            {
                "profile": {
                    "key": profile.get("key"),
                    "name": profile.get("name"),
                    "language": profile.get("language"),
                    "languageName": profile.get("languageName"),
                    "isDefault": profile.get("isDefault"),
                    "isBuiltIn": profile.get("isBuiltIn"),
                    "activeRuleCount": expected_count,
                    "projects": group["projects"],
                },
                "drift": drift,
                "warnings": warnings,
                **classified,
            }
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sonar_url": sonar_url,
        "editorconfig": str(editorconfig_path),
        "language": language,
        "severity_mode": severity_mode,
        "fail_on": fail_on,
        "exclude_taint": exclude_taint,
        "mapping": SONAR_TO_LOCAL,
        "local": {
            "total_s_rules": len(local.rules),
            "enabled": sum(1 for r in local.rules.values() if r.enabled),
            "disabled": sum(1 for r in local.rules.values() if r.severity == "none"),
            "unspecified": sum(1 for r in local.rules.values() if r.severity is None),
            "non_s_diagnostics": local.non_s_diagnostics,
            "duplicates": local.duplicates,
            "warnings": local.warnings,
            "rules": {
                rid: {"severity": r.severity, "raw_severity": r.raw_severity, "line": r.line, "section": r.section}
                for rid, r in sorted(local.rules.items(), key=lambda kv: rule_sort_key(kv[0]))
            },
        },
        "profiles": profile_reports,
        "drift": any_drift,
    }


def _fmt_rule_line(entry: dict) -> str:
    params = ""
    if entry.get("params"):
        params = " params=" + ",".join(f"{p.get('key')}={p.get('value')}" for p in entry["params"])
    return (
        f"  {entry['id']:<8} {entry.get('sonar_severity', ''):<9} "
        f"{entry.get('type', ''):<14} {entry.get('key', '')} - {entry.get('name', '')}{params}"
    )


def render_text(report: dict, summary_only: bool = False) -> str:
    lines: list[str] = []
    lines.append("Sonar drift check - quality profile vs editorconfig pack")
    lines.append(f"Generated: {report['generated_at']}")
    lines.append(f"Sonar: {report['sonar_url']}  Language: {report['language']}")
    lines.append(f"Editorconfig: {report['editorconfig']}")
    lines.append(
        "Mapping: BLOCKER/CRITICAL->error, MAJOR->warning, MINOR->suggestion, INFO->suggestion"
        f"  (severity-mode={report['severity_mode']}, fail-on={report['fail_on']})"
    )
    local = report["local"]
    lines.append(
        f"Local S-rules: {local['total_s_rules']} "
        f"({local['enabled']} enabled, {local['disabled']} disabled, {local['unspecified']} unspecified; "
        f"{local['non_s_diagnostics']} non-S diagnostics ignored)"
    )
    for dup in local["duplicates"]:
        lines.append(f"  duplicate {dup['id']} on lines {dup['lines']}; kept line {dup['kept_line']}")
    for warning in local["warnings"]:
        lines.append(f"  warning: {warning}")

    for prof in report["profiles"]:
        p = prof["profile"]
        c = prof["counts"]
        project_names = ", ".join(pr["name"] for pr in p["projects"]) or "(explicit profile)"
        lines.append("")
        lines.append(f"Profile: {p['name']} [{p['key']}] language={p['language']} default={p['isDefault']}")
        lines.append(f"Projects: {project_names}")
        lines.append(
            f"Sonar active: {c['sonar_active']} ({c['sonar_active_mirrorable']} mirrorable, "
            f"{c['server_only_active']} server-only, {c['taint_excluded']} taint-excluded)"
        )
        lines.append(
            f"Matched: {c['matched']}  Missing locally: {c['missing_locally']}  "
            f"Disabled locally: {c['disabled_locally']}  Local-not-active: {c['local_not_active']}  "
            f"Severity mismatches: {c['severity_mismatch']} ({c['severity_mismatch_material']} material)  "
            f"Allowlisted: {c['allowlisted']}"
        )
        for warning in prof["warnings"]:
            lines.append(f"  warning: {warning}")
        if summary_only:
            continue
        if prof["missing_locally"]:
            lines.append(f"\n(a) Active in Sonar, missing locally ({len(prof['missing_locally'])}):")
            lines.extend(_fmt_rule_line(e) for e in prof["missing_locally"])
        if prof["disabled_locally"]:
            lines.append(f"\n(a2) Active in Sonar, disabled locally (none/silent) ({len(prof['disabled_locally'])}):")
            lines.extend(_fmt_rule_line(e) for e in prof["disabled_locally"])
        if prof["local_not_active"]:
            lines.append(f"\n(b) Local but inactive/absent in Sonar ({len(prof['local_not_active'])}):")
            for e in prof["local_not_active"]:
                lines.append(
                    f"  {e['id']:<8} local={e['actual_local']:<11} state={e['state']:<22} "
                    f"line={e['local_line']} {e.get('key', '')} {e.get('name', '')}".rstrip()
                )
        if prof["severity_mismatches"]:
            lines.append(f"\n(c) Severity mismatches ({len(prof['severity_mismatches'])}):")
            for e in prof["severity_mismatches"]:
                material = "material" if e["material"] else "non-material (same build-gate class)"
                lines.append(
                    f"  {e['id']:<8} sonar={e['sonar_severity']:<9} expected={e['expected_local']:<11} "
                    f"actual={e['actual_local']:<11} {e['direction']:<16} {material} - {e['name']}"
                )
        if prof["server_only_active"]:
            lines.append(
                f"\nServer-only active rules, excluded from drift ({len(prof['server_only_active'])}):"
            )
            lines.extend(_fmt_rule_line(e) for e in prof["server_only_active"])
        if prof["informational_taint"]:
            lines.append(
                f"\nTaint rules excluded by --exclude-taint ({len(prof['informational_taint'])}):"
            )
            lines.extend(_fmt_rule_line(e) for e in prof["informational_taint"])
        if prof["allowlisted"]:
            lines.append(f"\nAllowlisted intentional drift ({len(prof['allowlisted'])}):")
            for e in prof["allowlisted"]:
                lines.append(f"  {e['id']:<8} {e.get('allowlist_reason', '')} ({e.get('name', e.get('state', ''))})")
        if prof["matched"]:
            lines.append(f"\nMatched ({len(prof['matched'])}): {', '.join(prof['matched'])}")

    lines.append("")
    lines.append("VERDICT: DRIFT" if report["drift"] else "VERDICT: CLEAN")
    lines.append(
        "Note: 'missing locally' means the severity is unpinned in .editorconfig; "
        "SonarAnalyzer.CSharp defaults may still fire in build. Pinning makes intent explicit."
    )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def default_editorconfig_path() -> Path:
    here = Path(__file__).resolve().parent
    candidate = here.parent / "editorconfig-pack" / ".editorconfig"
    if candidate.exists():
        return candidate
    return Path("editorconfig-pack/.editorconfig")


def parse_projects(values: list[str] | None) -> dict[str, str]:
    if not values:
        return dict(DEFAULT_PROJECTS)
    projects: dict[str, str] = {}
    for value in values:
        for item in value.split(","):
            item = item.strip()
            if not item:
                continue
            if "=" in item:
                name, _, key = item.partition("=")
                projects[name.strip()] = key.strip()
            else:
                projects[item] = item
    return projects


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Compare SonarQube C# quality profile severities with editorconfig-pack/.editorconfig."
    )
    parser.add_argument("--sonar-url", default=DEFAULT_SONAR_URL, help=f"Sonar base URL (default {DEFAULT_SONAR_URL})")
    parser.add_argument("--editorconfig", default=None, help="Path to .editorconfig (default ../editorconfig-pack/.editorconfig)")
    parser.add_argument(
        "--projects",
        action="append",
        default=None,
        help="Project keys, comma-separated, optionally NAME=KEY. Repeatable. Default: Essentials, Libraries.V1, MarketPulse, Sql.",
    )
    parser.add_argument("--profile-key", default=None, help="Check this profile key directly instead of discovering per project")
    parser.add_argument("--language", default=DEFAULT_LANGUAGE, help="Sonar language key (default cs)")
    parser.add_argument("--json", action="store_true", help="Print JSON report to stdout instead of text")
    parser.add_argument("--output-json", default=None, help="Also write the JSON report to this path")
    parser.add_argument("--output-text", default=None, help="Also write the text report to this path")
    parser.add_argument("--summary-only", action="store_true", help="Text output: counts only, no rule lists")
    parser.add_argument("--allowlist", default=None, help="Allowlist file (JSON {id: reason} or text lines) of intentional drift")
    parser.add_argument(
        "--severity-mode",
        choices=["exact", "class"],
        default="exact",
        help="exact: local must equal mapped severity. class: error/warning count as one blocking class (TreatWarningsAsErrors).",
    )
    parser.add_argument(
        "--fail-on",
        choices=["any", "presence", "material", "never"],
        default="any",
        help="What counts as drift for exit 1 (default any)",
    )
    parser.add_argument("--exclude-taint", action="store_true", help="Treat taint/security rules as informational, not drift")
    parser.add_argument("--auth", choices=["auto", "surrogate", "env", "none"], default="auto", help="Auth mode (default auto)")
    parser.add_argument("--token-env", default="SONAR_TOKEN", help="Env var holding the Sonar token for --auth env/auto (default SONAR_TOKEN)")
    parser.add_argument("--timeout", type=int, default=30, help="HTTP timeout seconds (default 30)")
    return parser


def main(argv: list[str] | None = None, client=None) -> int:
    args = build_arg_parser().parse_args(argv)
    editorconfig_path = Path(args.editorconfig) if args.editorconfig else default_editorconfig_path()
    try:
        if not editorconfig_path.exists():
            raise SonarError(f"editorconfig not found: {editorconfig_path}")
        allowlist = load_allowlist(Path(args.allowlist)) if args.allowlist else {}
        if client is None:
            client = SonarClient(
                base_url=args.sonar_url, auth=args.auth, token_env=args.token_env, timeout=args.timeout
            )
        report = run_check(
            client,
            editorconfig_path,
            projects=parse_projects(args.projects),
            profile_key=args.profile_key,
            language=args.language,
            allowlist=allowlist,
            severity_mode=args.severity_mode,
            fail_on=args.fail_on,
            exclude_taint=args.exclude_taint,
            sonar_url=args.sonar_url,
        )
    except (SonarError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    text = render_text(report, summary_only=args.summary_only)
    if args.output_text:
        write_text_under(args.output_text, Path.cwd(), text)
    if args.output_json:
        write_text_under(args.output_json, Path.cwd(), json.dumps(report, indent=2) + "\n")
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(text, end="")
    return 1 if report["drift"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
