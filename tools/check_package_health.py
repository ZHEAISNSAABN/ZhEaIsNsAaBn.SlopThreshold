#!/usr/bin/env python3
"""Grade third-party packages against the Generalized Style Guide health
gate (ST-DEP-01..05, ST-FE-DEP-01).

FAIL (ST-DEP-02, REQUIRED): latest stable release older than 18 months or
prerelease-only; no commit in 12 months or archived; unmaintained backlog;
unpatched vulnerability advisory on the pinned version; does not run on
the target frameworks; non-permissive licence on a shipped package
(ST-DEP-01).

WARN (ST-DEP-03, DEFAULT): release 12-18 months old; last commit 6-12
months; more than 50 open PRs or recent unanswered issues;
compatibility-only target framework; unknown licence. A warn needs one
decision line in the project guide with a review date within 6 months.

Usage:
  check_package_health.py --props Directory.Packages.props [--write-evidence]
  check_package_health.py --package Newtonsoft.Json@12.0.3
  check_package_health.py --npm package.json

Exit 1 when any package FAILs. GITHUB_TOKEN env raises GitHub rate limits.
Exemptions (build-time-only packages, recorded decisions) live in
health-gate.json beside the props file:
  {"exemptions": {"SonarAnalyzer.CSharp": {"buildOnly": true}}}
"""
import argparse
import contextlib
import datetime
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from safe_paths import read_text_under, resolve_under, write_text_under  # noqa: E402
from http_util import open_https  # noqa: E402

PERMISSIVE = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "0BSD"}
COMPAT_TFMS = {"netstandard2.0", "netstandard2.1"}
MODERN_TFM_RE = re.compile(r"^net([5-9]|10)\.0$")
MONTH_DAYS = 30.44


def months_between(earlier, later):
    return (later - earlier).days / MONTH_DAYS


def http_json(url, headers=None):
    merged = {"User-Agent": "health-gate-checker/1.0", **(headers or {})}
    with open_https(url, headers=merged, timeout=30) as resp:
        raw = resp.read()
        if raw[:2] == b"\x1f\x8b":  # NuGet registration5-gz endpoints
            import gzip
            raw = gzip.decompress(raw)
        return json.loads(raw.decode("utf-8")), resp.headers


def gh_headers():
    token = os.environ.get("GITHUB_TOKEN")
    return {"Authorization": f"Bearer {token}"} if token else {}


def parse_github_repo(url):
    if not url:
        return None
    m = re.search(r"github\.com[/:]([^/]+)/([^/#]+)", url)
    if not m:
        return None
    return m.group(1), m.group(2).removesuffix(".git")


def fetch_github(owner, repo):
    data = {"archived": None, "last_commit": None, "open_prs": None, "unanswered_recent": None}
    try:
        info, _ = http_json(f"https://api.github.com/repos/{owner}/{repo}", gh_headers())
        data["archived"] = bool(info.get("archived"))
    except Exception as e:
        data["error"] = f"github repo lookup failed: {e}"
        return data
    # Best-effort enrichment: a failed lookup leaves the field as None.
    with contextlib.suppress(Exception):
        commits, _ = http_json(f"https://api.github.com/repos/{owner}/{repo}/commits?per_page=1", gh_headers())
        if commits:
            data["last_commit"] = commits[0]["commit"]["committer"]["date"][:10]
    with contextlib.suppress(Exception):
        _, headers = http_json(f"https://api.github.com/repos/{owner}/{repo}/pulls?state=open&per_page=1", gh_headers())
        link = headers.get("Link", "")
        m = re.search(r'[?&]page=(\d+)>; rel="last"', link)
        data["open_prs"] = int(m.group(1)) if m else None
    with contextlib.suppress(Exception):
        issues, _ = http_json(
            f"https://api.github.com/repos/{owner}/{repo}/issues?state=open&sort=created&direction=desc&per_page=10",
            gh_headers())
        cutoff = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
        data["unanswered_recent"] = sum(
            1 for i in issues if "pull_request" not in i and i.get("comments", 0) == 0 and i["created_at"][:10] < cutoff)
    return data


class PackageNotFound(Exception):
    """The package has no registration on nuget.org (HTTP 404)."""


class LookupFailed(Exception):
    """A registry lookup failed; the verdict is unknown, never FAIL."""


def fetch_nuget(package_id):
    url = f"https://api.nuget.org/v3/registration5-gz-semver2/{package_id.lower()}/index.json"
    try:
        index, _ = http_json(url)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise PackageNotFound(package_id) from exc
        raise LookupFailed(f"nuget.org HTTP {exc.code}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise LookupFailed(f"nuget.org lookup failed: {exc}") from exc
    # Only the index 404 means "package not found"; a failed page or
    # a malformed payload is a lookup failure (unknown), never SKIP.
    try:
        if not isinstance(index, dict):
            raise LookupFailed("nuget.org index is not an object")
        entries = []
        for page in index.get("items", []):
            entries.extend(_nuget_page_entries(page))
        return entries
    except LookupFailed:
        raise
    except (OSError, KeyError, TypeError,
            AttributeError, json.JSONDecodeError) as exc:
        raise LookupFailed(f"nuget.org lookup failed: {exc}") from exc


def _nuget_page_entries(page):
    """Catalog entries from one registration page (inline or paged)."""
    items = page.get("items")
    if items is None:
        page_data, _ = http_json(page["@id"])
        items = page_data.get("items", [])
    entries = []
    for item in items:
        entry = item["catalogEntry"]
        if not isinstance(entry, dict) or "version" not in entry:
            raise LookupFailed("catalog entry without a version")
        entries.append(entry)
    return entries


def is_stable(version):
    return "-" not in version


def _osv_cve(vuln):
    return next((a for a in vuln.get("aliases", []) or [] if a.startswith("CVE-")), None)


def _osv_severity_from_list(vuln):
    for entry in vuln.get("severity", []) or []:
        score = entry.get("score", "")
        return "see advisory" if re.search(r"CVSS:3\.[01]/.*", score) else score
    return None


def _osv_severity(vuln):
    severity = (vuln.get("database_specific") or {}).get("severity")
    if severity:
        return severity
    return _osv_severity_from_list(vuln)


def _osv_fixed_in_events(events):
    for event in events or []:
        if event.get("fixed"):
            return event["fixed"]
    return None


def _osv_fixed_in_ranges(ranges):
    for rng in ranges or []:
        fixed = _osv_fixed_in_events(rng.get("events", []))
        if fixed:
            return fixed
    return None


def _osv_fixed(vuln):
    for affected in vuln.get("affected", []) or []:
        fixed = _osv_fixed_in_ranges(affected.get("ranges", []))
        if fixed:
            return fixed
    return None


def _osv_advisory(vuln):
    severity = _osv_severity(vuln)
    return {"id": vuln.get("id", "unknown"), "cve": _osv_cve(vuln),
            "severity": str(severity).lower() if severity else "unknown",
            "fixed": _osv_fixed(vuln),
            "summary": (vuln.get("summary") or "")[:120]}


def parse_osv_vulns(payload):
    """Normalize an OSV /v1/query payload into advisory dicts."""
    vulns = []
    for v in (payload or {}).get("vulns", []) or []:
        if v.get("withdrawn"):
            continue
        vulns.append(_osv_advisory(v))
    return vulns


def fetch_osv(ecosystem, name, version):
    """Known vulnerabilities affecting name@version via OSV (api.osv.dev).

    Returns a list of advisory dicts, or None when OSV is unreachable so
    callers can fall back instead of silently passing.
    """
    body = json.dumps({"version": version, "package": {"name": name, "ecosystem": ecosystem}}).encode()
    headers = {"User-Agent": "health-gate-checker/1.1", "Content-Type": "application/json"}
    for _ in range(2):
        try:
            with open_https("https://api.osv.dev/v1/query", data=body, headers=headers, timeout=30) as resp:
                return parse_osv_vulns(json.loads(resp.read().decode("utf-8")))
        except Exception:  # noqa: S112 - retry-then-fallback is the documented contract
            # One retry, then None: callers fall back to nuget.org WARN,
            # never a silent pass, so the failure detail adds nothing here.
            continue
    return None


def grade_vulns(vulns, version, fails, facts):
    facts["vulns"] = len(vulns)
    for v in vulns:
        label = v["id"] + (f" / {v['cve']}" if v.get("cve") else "")
        fixed = f"fixed in {v['fixed']}" if v.get("fixed") else "no fix published"
        fails.append(f"vulnerability {label} (severity {v['severity']}) affects {version}; {fixed} (ST-DEP-02)")


def _grade_release_age(subject, published, today, fails, warns):
    age = months_between(published, today)
    if age > 18:
        fails.append(f"{subject} is {age:.0f} months old (ST-DEP-02)")
    elif age > 12:
        warns.append(f"{subject} is {age:.0f} months old (ST-DEP-03)")


def _resolve_pinned(entries, pinned_version, latest, warns):
    if not pinned_version:
        return latest
    pinned = next((e for e in entries if e["version"] == pinned_version), None)
    if pinned is None:
        warns.append(f"pinned version {pinned_version} not found in registration data")
        return latest
    return pinned


def _grade_nuget_vulns(vulns, pinned, fails, warns):
    if vulns is not None:
        grade_vulns(vulns, pinned["version"], fails, {})
        return
    warns.append("vulnerability check via OSV unavailable; fell back to nuget.org advisory data (ST-DEP-03)")
    for vuln in pinned.get("vulnerabilities", []) or []:
        fails.append(f"unpatched advisory on {pinned['version']}: {vuln.get('advisoryUrl', 'see nuget.org')} (ST-DEP-02)")


def _licence_is_permissive(licence):
    normalized = " ".join(licence.split())
    parts = [p.strip("() ") for p in re.split(r" (?:AND|OR) ", normalized)]
    return all(p in PERMISSIVE for p in parts)


def _grade_nuget_licence(latest, build_only, fails, warns):
    licence = (latest.get("licenseExpression") or "").strip()
    if not licence:
        warns.append("no licence expression on nuget.org (ST-DEP-03)")
        return licence
    if _licence_is_permissive(licence):
        return licence
    if build_only:
        warns.append(f"licence {licence} accepted as build-time-only tooling (ST-DEP-01 exemption)")
        return licence
    fails.append(f"licence {licence} is not MIT/Apache-2.0/BSD (ST-DEP-01)")
    return licence


def _nuget_tfms(latest, build_only):
    tfms = [g.get("targetFramework", "").lower().lstrip(".") for g in latest.get("dependencyGroups", []) or []]
    tfms = [t for t in tfms if t]
    if build_only:
        return []  # analyzers/tooling target netstandard2.0 by design; app TFM does not apply
    return tfms


def _grade_nuget_tfms(latest, build_only, fails, warns):
    tfms = _nuget_tfms(latest, build_only)
    if not tfms:
        return
    if any(MODERN_TFM_RE.match(t) for t in tfms):
        return
    if any(t in COMPAT_TFMS for t in tfms):
        warns.append(f"compatibility-only target frameworks {tfms} (ST-DEP-03)")
        return
    fails.append(f"does not run on target frameworks {tfms} (ST-DEP-02)")


def _verdict(fails, warns):
    if fails:
        return "FAIL"
    if warns:
        return "WARN"
    return "PASS"


def grade_nuget(pinned_version, entries, github, today, build_only=False, vulns=None):
    fails, warns = [], []
    stable = [e for e in entries if is_stable(e["version"])]
    if not stable:
        return "FAIL", ["prerelease-only (ST-DEP-02)"], {}
    latest = stable[-1]
    published = datetime.date.fromisoformat(latest["published"][:10])
    _grade_release_age(f"latest stable {latest['version']}", published, today, fails, warns)
    if latest.get("deprecation"):
        fails.append("package is deprecated on nuget.org (ST-DEP-02)")
    pinned = _resolve_pinned(entries, pinned_version, latest, warns)
    _grade_nuget_vulns(vulns, pinned, fails, warns)
    licence = _grade_nuget_licence(latest, build_only, fails, warns)
    _grade_nuget_tfms(latest, build_only, fails, warns)
    facts = {"last_release": published.isoformat(), "latest": latest["version"], "licence": licence or "unknown",
             "vulns": len(vulns) if vulns is not None else "unchecked"}
    grade_github(github, today, fails, warns, facts)
    return _verdict(fails, warns), fails + warns, facts


def grade_github(github, today, fails, warns, facts):
    if not github:
        warns.append("no GitHub repository found; commit activity unchecked (ST-DEP-03)")
        return
    if github.get("error"):
        warns.append(github["error"])
        return
    if github.get("archived"):
        fails.append("repository archived (ST-DEP-02)")
    if github.get("last_commit"):
        commit = datetime.date.fromisoformat(github["last_commit"])
        facts["last_commit"] = github["last_commit"]
        age = months_between(commit, today)
        if age > 12:
            fails.append(f"no commit in {age:.0f} months (ST-DEP-02)")
        elif age > 6:
            warns.append(f"last commit {age:.0f} months ago (ST-DEP-03)")
    if github.get("open_prs") is not None and github["open_prs"] > 50:
        warns.append(f"{github['open_prs']} open PRs (ST-DEP-03)")
    if github.get("unanswered_recent"):
        warns.append(f"{github['unanswered_recent']} recent issues without any reply (ST-DEP-03)")


def _npm_published(registry, latest_version):
    if not latest_version:
        return None
    raw = registry.get("time", {}).get(latest_version)
    if not raw:
        return None
    return datetime.date.fromisoformat(raw[:10])


def _npm_licence(registry, latest_version):
    return registry.get("license") or (registry.get("versions", {}).get(latest_version, {}) or {}).get("license", "")


def _grade_npm_licence(licence, fails, warns):
    if not licence:
        warns.append("no licence in registry metadata (ST-DEP-03)")
        return
    if licence not in PERMISSIVE:
        fails.append(f"licence {licence} is not MIT/Apache-2.0/BSD (ST-FE-DEP-01)")


def _grade_npm_vulns(vulns, pinned_version, latest_version, fails, warns, facts):
    if vulns is None:
        warns.append("vulnerability check via OSV unavailable; verdict does not cover advisories (ST-DEP-03)")
        return
    grade_vulns(vulns, pinned_version or latest_version, fails, facts)


def grade_npm(registry, github, today, pinned_version=None, vulns=None):
    fails, warns = [], []
    latest_version = registry.get("dist-tags", {}).get("latest")
    facts = {"latest": latest_version}
    published = _npm_published(registry, latest_version)
    if published:
        facts["last_release"] = published.isoformat()
        _grade_release_age(f"latest release {latest_version}", published, today, fails, warns)
    licence = _npm_licence(registry, latest_version)
    facts["licence"] = licence or "unknown"
    _grade_npm_licence(licence, fails, warns)
    _grade_npm_vulns(vulns, pinned_version, latest_version, fails, warns, facts)
    grade_github(github, today, fails, warns, facts)
    return _verdict(fails, warns), fails + warns, facts


def _localname(tag):
    return tag.rsplit("}", 1)[-1]


def _parse_xml_root(text):
    """Root element for csproj/props text, or None when malformed.

    Bare element fragments (no single root) retry wrapped in a
    Project element; text that still does not parse yields None so
    callers report no refs rather than wrong ones."""
    import xml.etree.ElementTree as ET
    data = text.encode("utf-8")
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        try:
            return ET.fromstring(b"<Project>" + data + b"</Project>")
        except ET.ParseError:
            return None


def _element_version(el, version_names):
    """First non-empty version for an element: attribute form wins
    per name, then the element form (<Version>..</Version>)."""
    for version_name in version_names:
        version = el.get(version_name)
        if version:
            return version
        for child in el:
            if _localname(child.tag) == version_name and child.text:
                version = child.text.strip()
                break
        if version:
            return version
    return None


def _xml_refs(text, element, version_names):
    """(package, version) pairs from XML elements, parsed properly.

    Regex parsing missed valid forms: attribute order, single
    quotes, element-form versions, Update= references. ElementTree
    handles all of them; malformed XML yields no refs rather than
    wrong ones."""
    root_el = _parse_xml_root(text)
    if root_el is None:
        return []
    refs = []
    for el in root_el.iter():
        if _localname(el.tag) != element:
            continue
        name = el.get("Include") or el.get("Update")
        if not name:
            continue
        version = _element_version(el, version_names)
        if version:
            refs.append((name, version))
    return refs


def parse_props(text):
    return _xml_refs(text, "PackageVersion", ("Version",))


CSPROJ_SKIP_DIRS = {"bin", "obj", ".git", ".venv-tools", "node_modules"}


def parse_csproj_refs(text):
    """(package, version) pairs from inline PackageReference versions.

    Repos without central package management carry versions in the
    project files; a props-only scan is blind to them. The graded
    version is the effective one: VersionOverride wins over Version,
    because that is what restore resolves."""
    return _xml_refs(text, "PackageReference", ("VersionOverride", "Version"))


def collect_csproj_pins(root):
    """{package: {versions}} across every .csproj under root.
    Skip dirs match on parts relative to root; NuGet IDs group
    case-insensitively under the first-seen casing."""
    pins, display = {}, {}
    root_path = pathlib.Path(root)
    for csproj in sorted(root_path.rglob("*.csproj")):
        try:
            parts = csproj.relative_to(root_path).parts
        except ValueError:
            parts = csproj.parts
        if any(part in CSPROJ_SKIP_DIRS for part in parts):
            continue
        for package_id, version in parse_csproj_refs(
                csproj.read_text(encoding="utf-8-sig", errors="ignore")):
            name = display.setdefault(package_id.lower(), package_id)
            pins.setdefault(name, set()).add(version)
    return pins


def write_evidence(props_path, results, today):
    text = read_text_under(props_path, pathlib.Path.cwd())
    for package_id, _version, verdict, facts in results:
        comment = (f"<!-- checked {today.isoformat()} | last release {facts.get('last_release', '?')} "
                   f"| last commit {facts.get('last_commit', '?')} | licence {facts.get('licence', '?')} "
                   f"| verdict {verdict} -->")
        # Tempered token in the comment body: it cannot consume the -->
        # delimiter, so matching stays linear (no [^>]* / --> overlap).
        pattern = re.compile(
            r'(?P<indent>[ \t]*)(<!-- checked (?:[^>-]|-(?!->))*-->\n[ \t]*)?(?P<tag><PackageVersion\s+Include="'
            + re.escape(package_id) + r'"\s+Version="[^"]+"\s*/>)')
        text, n = pattern.subn(lambda m, comment=comment: f"{m.group('indent')}{comment}\n{m.group('indent')}{m.group('tag')}", text, count=1)
        if n == 0:
            print(f"WARN: could not place evidence comment for {package_id}", file=sys.stderr)
    write_text_under(props_path, pathlib.Path.cwd(), text)


def load_exemptions(props_path):
    base = pathlib.Path(props_path).expanduser().parent if props_path else pathlib.Path.cwd()
    candidate = resolve_under("health-gate.json", base)
    if candidate.is_file():
        return json.loads(candidate.read_text(encoding="utf-8")).get("exemptions", {})
    return {}


def _exemption_for(exemptions, package_id):
    """Case-insensitive exemption lookup (NuGet IDs ignore case)."""
    if package_id in exemptions:
        return exemptions[package_id]
    lowered = package_id.lower()
    for key, value in exemptions.items():
        if key.lower() == lowered:
            return value
    return {}


def apply_bypass(package_id, verdict, reasons, exemptions, today):
    """A recorded ST-DEP-02 bypass (approver + unexpired review date) downgrades FAIL to WARN."""
    entry = _exemption_for(exemptions, package_id)
    bypass = entry.get("bypass")
    if verdict != "FAIL" or not bypass:
        return verdict, reasons
    review = bypass.get("review", "")
    approver = bypass.get("approved", "")
    try:
        review_date = datetime.date.fromisoformat(review)
    except ValueError:
        return verdict, reasons + [f"bypass for {package_id} has no valid review date; FAIL stands"]
    if not approver:
        return verdict, reasons + [f"bypass for {package_id} has no approver; FAIL stands"]
    if review_date < today:
        return verdict, reasons + [f"bypass for {package_id} expired {review}; FAIL stands"]
    return "WARN", reasons + [f"FAIL downgraded by recorded bypass (approved: {approver}, review: {review})"]


def fetch_nuspec_facts(package_id, version):
    """Repository URL and licence from the nuspec (catalog often lacks both)."""
    url = f"https://api.nuget.org/v3-flatcontainer/{package_id.lower()}/{version.lower()}/{package_id.lower()}.nuspec"
    try:
        with open_https(url, headers={"User-Agent": "health-gate-checker/1.0"}, timeout=30) as resp:
            xml = resp.read().decode("utf-8", "replace")
    except Exception:
        return {}
    facts = {}
    # Tempered token: the prefix cannot consume whitespace starting the
    # url attribute, so the partition is forced and matching stays linear
    # (no [^>]* / url= overlap). The whitespace requirement also keeps
    # url=" inside a longer attribute name (e.g. x-url=) from matching.
    m = re.search(r'<repository(?:[^>\s]|\s(?!url="))*\surl="([^"]+)"', xml)
    if m:
        facts["repository"] = m.group(1)
    m = re.search(r'<license type="expression">([^<]+)</license>', xml)
    if m:
        facts["licence"] = m.group(1).strip()
    elif "<license type=" in xml:
        facts["licence"] = "file"
    return facts


_NUGET_ORG_HOSTS = {"api.nuget.org", "www.nuget.org", "nuget.org"}


def _nuget_config_sources(path):
    """Enabled packageSource values from one nuget.config (XML).

    Honors <clear/> (drops inherited sources) and
    disabledPackageSources entries with value="true"."""
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(path.read_bytes())
    except (OSError, ET.ParseError):
        return None  # unreadable config: unknown, not "no sources"
    disabled = set()
    sources = []
    cleared = False
    for section in root.iter():
        tag = section.tag.rsplit("}", 1)[-1]
        if tag == "disabledPackageSources":
            disabled = {child.get("key") for child in section
                        if (child.get("value") or "").lower() == "true"}
        elif tag == "packageSources":
            for child in section:
                child_tag = child.tag.rsplit("}", 1)[-1]
                if child_tag == "clear":
                    cleared = True
                    sources = []
                elif child_tag == "add":
                    sources.append((child.get("key"), child.get("value")))
    values = [value for key, value in sources
              if value and key not in disabled]
    return values, cleared


def _is_private_source(value):
    """A source is private unless its host is nuget.org."""
    host = urllib.parse.urlparse(value).hostname
    if host:
        return host.lower() not in _NUGET_ORG_HOSTS
    return True  # local folder / UNC path source


def _has_private_nuget_source():
    """True when any nuget.config from cwd up to the root declares
    an enabled non-nuget.org package source (NuGet merges configs
    up the hierarchy; a <clear/> stops the inheritance)."""
    here = pathlib.Path.cwd()
    for directory in (here, *here.parents):
        for name in ("nuget.config", "NuGet.Config"):
            candidate = directory / name
            if not candidate.is_file():
                continue
            parsed = _nuget_config_sources(candidate)
            if parsed is None:
                continue
            sources, cleared = parsed
            if any(_is_private_source(value) for value in sources):
                return True
            if cleared:
                return False
    return False


def check_nuget_package(package_id, version, today, exemptions):
    try:
        entries = fetch_nuget(package_id)
    except PackageNotFound:
        if _has_private_nuget_source():
            return (package_id, version, "SKIP",
                    ["not on nuget.org; repo declares private sources - "
                     "private/unlisted pin, not checked"], {})
        return (package_id, version, "WARN",
                ["not found on nuget.org and the repo declares no "
                 "private source - typo, deleted package, or "
                 "undeclared private feed"], {})
    except LookupFailed as exc:
        return (package_id, version, "WARN",
                [f"registry lookup failed ({exc}) - verdict unknown, "
                 "not graded"], {})
    if not entries:
        return (package_id, version, "WARN",
                ["registration returned no versions - verdict "
                 "unknown, not graded"], {})
    stable = [e for e in entries if is_stable(e["version"])]
    if not stable:
        return (package_id, version, "FAIL",
                ["prerelease-only (ST-DEP-02)"], {})
    latest = stable[-1]
    nuspec = fetch_nuspec_facts(package_id, latest["version"])
    if nuspec.get("licence") and not latest.get("licenseExpression"):
        latest["licenseExpression"] = "" if nuspec["licence"] == "file" else nuspec["licence"]
    repo = parse_github_repo(nuspec.get("repository") or (latest.get("repository") or {}).get("url") or latest.get("projectUrl"))
    github = fetch_github(*repo) if repo else None
    build_only = bool(_exemption_for(exemptions, package_id).get("buildOnly"))
    vulns = fetch_osv("NuGet", package_id, version or latest["version"])
    verdict, reasons, facts = grade_nuget(version, entries, github, today, build_only, vulns=vulns)
    verdict, reasons = apply_bypass(package_id, verdict, reasons, exemptions, today)
    return package_id, version or facts.get("latest"), verdict, reasons, facts


def _parse_args(argv):
    ap = argparse.ArgumentParser(description="Grade packages against the style-guide health gate.")
    ap.add_argument("--props", help="Directory.Packages.props to check")
    ap.add_argument("--scan-csproj", help="directory to scan for inline PackageReference versions")
    ap.add_argument("--package", action="append", default=[], help="NuGet package, optionally Name@Version")
    ap.add_argument("--npm", help="package.json to check")
    ap.add_argument("--write-evidence", action="store_true", help="write checked-date evidence comments into the props file")
    ap.add_argument("--today", help="override today's date (YYYY-MM-DD)")
    return ap.parse_args(argv)


def _collect_props_results(args, today, exemptions, results):
    if not args.props:
        return
    text = pathlib.Path(args.props).expanduser().read_text(encoding="utf-8")
    for package_id, version in parse_props(text):
        if package_id.lower().startswith("zheaisnsaabn."):
            print(f"SKIP {package_id} (house package)")
            continue
        results.append(check_nuget_package(package_id, version, today, exemptions))


def _collect_csproj_results(args, today, exemptions, results):
    if not args.scan_csproj:
        return
    covered = {(package_id.lower(), version)
               for package_id, version, *_ in results}
    for package_id, versions in sorted(collect_csproj_pins(args.scan_csproj).items()):
        if package_id.lower().startswith("zheaisnsaabn."):
            continue
        if len(versions) > 1:
            results.append((package_id, "drift", "WARN",
                            [f"{len(versions)} inline versions "
                             f"({', '.join(sorted(versions))}) - version drift; "
                             "centralize with zh adopt --migrate-cpm"], {}))
        for version in sorted(versions):
            if (package_id.lower(), version) not in covered:
                results.append(check_nuget_package(package_id, version, today, exemptions))


def _collect_package_results(args, today, exemptions, results):
    for spec in args.package:
        package_id, _, version = spec.partition("@")
        results.append(check_nuget_package(package_id, version or None, today, exemptions))


def _npm_pinned_version(spec):
    return re.sub(r"^[\^~>=<\s]+", "", str(spec)).split(" ")[0] or None


def _npm_vulns(name, pinned):
    if pinned and re.match(r"^\d+\.\d+\.\d+", pinned):
        return fetch_osv("npm", name, pinned)
    return None


def _check_npm_dependency(name, spec, today, exemptions):
    try:
        registry, _ = http_json(f"https://registry.npmjs.org/{name.replace('/', '%2F')}")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return (name, _npm_pinned_version(spec), "WARN",
                    ["not found on npm - typo, deleted package, or "
                     "undeclared private registry"], {})
        return (name, _npm_pinned_version(spec), "WARN",
                [f"registry lookup failed (HTTP {exc.code}) - verdict "
                 "unknown, not graded"], {})
    except (OSError, json.JSONDecodeError) as exc:
        return (name, _npm_pinned_version(spec), "WARN",
                [f"registry lookup failed ({exc}) - verdict unknown, "
                 "not graded"], {})
    repo = parse_github_repo((registry.get("repository") or {}).get("url", ""))
    github = fetch_github(*repo) if repo else None
    pinned = _npm_pinned_version(spec)
    vulns = _npm_vulns(name, pinned)
    verdict, reasons, facts = grade_npm(registry, github, today, pinned_version=pinned, vulns=vulns)
    verdict, reasons = apply_bypass(name, verdict, reasons, exemptions, today)
    return name, facts.get("latest"), verdict, reasons, facts


def _collect_npm_results(args, today, exemptions, results):
    if not args.npm:
        return
    pkg = json.loads(pathlib.Path(args.npm).expanduser().read_text(encoding="utf-8"))
    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    for name, spec in deps.items():
        results.append(_check_npm_dependency(name, spec, today, exemptions))


def _print_result(package_id, version, verdict, reasons, facts):
    print(f"{verdict:4} {package_id} {version} (latest {facts.get('latest')}, released {facts.get('last_release')}, "
          f"last commit {facts.get('last_commit', '?')}, licence {facts.get('licence')}, vulns {facts.get('vulns', '?')})")
    for reason in reasons:
        print(f"     - {reason}")


def _report_results(results):
    any_fail = False
    evidence = []
    for package_id, version, verdict, reasons, facts in results:
        any_fail = any_fail or verdict == "FAIL"
        _print_result(package_id, version, verdict, reasons, facts)
        evidence.append((package_id, version, verdict, facts))
    return any_fail, evidence


def _write_evidence_if_requested(args, evidence, today):
    if not args.write_evidence:
        return
    if not args.props:
        return
    write_evidence(args.props, evidence, today)
    print(f"Evidence comments written to {args.props}")


def main(argv=None):
    args = _parse_args(argv)
    today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
    exemptions = load_exemptions(args.props or args.npm)
    results = []
    _collect_props_results(args, today, exemptions, results)
    _collect_csproj_results(args, today, exemptions, results)
    _collect_package_results(args, today, exemptions, results)
    _collect_npm_results(args, today, exemptions, results)
    any_fail, evidence = _report_results(results)
    _write_evidence_if_requested(args, evidence, today)
    return 1 if any_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
