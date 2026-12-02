#!/usr/bin/env python3
"""Validate OVERRIDE / BYPASS / BYPASS-LIB tags in a project style guide
against the Generalized Style Guide.

Rules enforced (guide section "Rule tiers and bypass tags"):
- OVERRIDE targets a DEFAULT rule and carries replacement + reason.
- BYPASS targets a REQUIRED rule and carries reason, approver and an
  unexpired review date at most 12 months out.
- BYPASS-LIB names a package from the guide's package map and carries a
  reason plus the alternative that replaces it.
- Tags inside fenced code blocks or HTML comments are examples, ignored.
- Tags belong under "## Generalized guide overrides"; elsewhere warns.
- A valid bypass of a security rule (ST-SEC/ST-FE-SEC) is reported as
  INFO so it stays visible in reviews.

Validator v2 adds:
- (a) Adoption line: the project guide must state it adopts the
  Generalized Style Guide with a version (for example "adopts the
  Generalized Style Guide v1.1"). Missing adoption line (or adoption
  without a version) is an ERROR. A version differing from the
  generalized guide's version is a WARN (stale adoption). If the
  generalized version cannot be parsed, the comparison is skipped
  with an INFO.
- (b) BYPASS-LIB targeting a Planned or Held package is a WARN:
  build behind an interface instead (ST-LIB-02/ST-LIB-03). Statuses
  come from the generalized guide's package-map tables.
- (c) Scope globs: with --repo-root, each tag's [scope: glob] must
  match at least one real file under the repo root, else WARN.
  Globs are repo-relative; * stays within one path segment, **
  crosses segments, and a wildcard-free scope names a file or a
  directory prefix.
- (d) ST-DEP-03 decision lines: any line matching "decision:"
  (case-insensitive, outside fenced code and HTML comments) must
  carry "review: YYYY-MM-DD" within 6 months from today, else ERROR.

Exit code 1 when any ERROR is found (warnings fail too under --strict).
Exit code 2 on usage problems (guide not found, bad --repo-root).
"""
import argparse
import datetime
import json
import pathlib
import re
import sys

RULE_RE = re.compile(r"\*\*((?:ST|SG)-[A-Z0-9-]+-\d+) \[(REQUIRED|DEFAULT)\]\*\*")
LEGACY_PREFIX = "SG-"
CANONICAL_PREFIX = "ST-"


def canonical_rule_id(rule_id):
    """Guide v2.0 renamed the SG- prefix to ST- (SlopThreshold); numbers are
    unchanged. Legacy SG- IDs normalize to their ST- form so project guides
    written against v1.x keep validating during the migration."""
    if rule_id.startswith(LEGACY_PREFIX):
        return CANONICAL_PREFIX + rule_id[len(LEGACY_PREFIX):]
    return rule_id
PKG_RE = re.compile(r"`((?:ZhEaIsNsAaBn\.[A-Za-z0-9.]+)|(?:@zheaisnsaabn/[a-z0-9-]+))`")
TAG_RE = re.compile(r"^\s*[-*]\s+(OVERRIDE|BYPASS-LIB|BYPASS)\s+(\S+):\s*(.*)$")
SCOPE_RE = re.compile(r"\[scope:\s*([^\]]*)\]\s*$")
APPROVED_RE = re.compile(r"approved:\s*([^,]+)", re.IGNORECASE)
REVIEW_RE = re.compile(r"review:\s*(\d{4}-\d{2}-\d{2})", re.IGNORECASE)
SECURITY_PREFIXES = ("ST-SEC-", "ST-FE-SEC-")

# v2 patterns
GEN_VERSION_RE = re.compile(r"\*\*Version:\*\*\s*v?(\d+(?:\.\d+)+)", re.IGNORECASE)
GEN_TITLE_VERSION_RE = re.compile(r"Generalized Style Guide\s+v(\d+(?:\.\d+)+)", re.IGNORECASE)
ADOPTION_RE = re.compile(
    r"adopts\s+the\s+Generalized\s+Style\s+Guide\s+v(\d+(?:\.\d+)+)", re.IGNORECASE)
ADOPTION_NO_VERSION_RE = re.compile(
    r"adopts\s+the\s+Generalized\s+Style\s+Guide\b", re.IGNORECASE)
STATUS_RE = re.compile(r"^(Available|Planned|Held)\b")
DECISION_RE = re.compile(r"\bdecision\s*:", re.IGNORECASE)
STATUS_SEVERITY = {"Available": 0, "Planned": 1, "Held": 2}

DEFAULT_GENERALIZED_CANDIDATES = [
    "docs/GENERALIZED_STYLE_GUIDE.md",
    "GENERALIZED_STYLE_GUIDE.md",
    "tools/STYLE_GUIDE.generalized.md",
    "docs/style-guide.md",
    "~/workspace/stack-code-review-install/generalized-style-guide/STYLE_GUIDE.md",
]

# Sentinel for validate(): callers that predate v2 and pass no
# generalized_version keep the old behaviour (no adoption check).
# The CLI always passes a version string, or None when the
# generalized version could not be parsed.
_UNSET = object()


def parse_generalized(text):
    rules = {canonical_rule_id(m.group(1)): m.group(2) for m in RULE_RE.finditer(text)}
    packages = set(PKG_RE.findall(text))
    return rules, packages


def parse_generalized_version(text):
    """Return the generalized guide version (for example '1.1') or None."""
    m = GEN_VERSION_RE.search(text)
    if m:
        return m.group(1)
    m = GEN_TITLE_VERSION_RE.search(text)
    if m:
        return m.group(1)
    return None


def parse_package_statuses(text):
    """Map package ID -> Available/Planned/Held from package-map tables.

    A table row contributes its status (the last cell, starting with
    Available, Planned or Held) to every backticked package ID in the
    row. When a package appears with several statuses, the most
    restrictive one wins (Held over Planned over Available).
    """
    statuses = {}
    for line in text.splitlines():
        if "|" not in line:
            continue
        pkgs = PKG_RE.findall(line)
        if not pkgs:
            continue
        cells = [c.strip() for c in line.split("|")]
        status = None
        for cell in reversed(cells):
            if not cell:
                continue
            m = STATUS_RE.match(cell)
            if m:
                status = m.group(1)
            break
        if status is None:
            continue
        for pkg in pkgs:
            current = statuses.get(pkg)
            if current is None or STATUS_SEVERITY[status] > STATUS_SEVERITY[current]:
                statuses[pkg] = status
    return statuses


def strip_ignored(text):
    """Blank out fenced code blocks and HTML comments, keeping line numbers."""
    out = []
    in_fence = False
    in_comment = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            out.append("")
            continue
        if in_fence:
            out.append("")
            continue
        # HTML comments (may span lines)
        result = ""
        rest = line
        while rest:
            if in_comment:
                end = rest.find("-->")
                if end == -1:
                    rest = ""
                else:
                    in_comment = False
                    rest = rest[end + 3:]
            else:
                start = rest.find("<!--")
                if start == -1:
                    result += rest
                    rest = ""
                else:
                    result += rest[:start]
                    end = rest.find("-->", start + 4)
                    if end == -1:
                        in_comment = True
                        rest = ""
                    else:
                        rest = rest[end + 3:]
        out.append(result)
    return out


def split_reason(body):
    """Return (before, after) split on an em dash or double hyphen."""
    for sep in ("\u2014", "--"):
        if sep in body:
            before, _, after = body.partition(sep)
            return before.strip(), after.strip()
    return body.strip(), ""


def add_months(day, months):
    """Return day shifted by whole calendar months, clamping month-end."""
    month_index = (day.year * 12 + (day.month - 1)) + months
    year, month = divmod(month_index, 12)
    month += 1
    # Last day of the target month.
    if month == 12:
        next_month = datetime.date(year + 1, 1, 1)
    else:
        next_month = datetime.date(year, month + 1, 1)
    last_day = (next_month - datetime.timedelta(days=1)).day
    return datetime.date(year, month, min(day.day, last_day))


def _parse_review_date(raw):
    """Parse YYYY-MM-DD, returning a date or None when not a real date."""
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        return None


def _glob_regex(pattern):
    """Compile a repo-relative glob to an anchored regex.

    * matches within one path segment, ** crosses segments, ? matches
    one non-separator character, and [...] is a character class.
    """
    pattern = pattern.replace("\\", "/").strip()
    if pattern.startswith("./"):
        pattern = pattern[2:]
    if pattern.startswith("/"):
        pattern = pattern[1:]
    out = "^"
    i = 0
    n = len(pattern)
    while i < n:
        if pattern.startswith("**/", i):
            out += r"(?:.*/)?"
            i += 3
        elif pattern.startswith("/**", i) and i + 3 == n:
            out += r"(?:/.*)?"
            i += 3
        elif pattern.startswith("**", i):
            out += r".*"
            i += 2
        elif pattern[i] == "*":
            out += r"[^/]*"
            i += 1
        elif pattern[i] == "?":
            out += r"[^/]"
            i += 1
        elif pattern[i] == "[":
            j = i + 1
            if j < n and pattern[j] in "!^":
                j += 1
            if j < n and pattern[j] == "]":
                j += 1
            while j < n and pattern[j] != "]":
                j += 1
            if j >= n:
                out += re.escape("[")
                i += 1
            else:
                body = pattern[i + 1:j]
                if body.startswith("!"):
                    body = "^" + body[1:]
                out += "[" + body.replace("\\", "\\\\") + "]"
                i = j + 1
        else:
            out += re.escape(pattern[i])
            i += 1
    out += "$"
    return re.compile(out)


def scope_matches(scope, rel_paths):
    """True when scope matches at least one repo-relative file path."""
    scope = scope.replace("\\", "/").strip()
    if scope.startswith("./"):
        scope = scope[2:]
    if scope.startswith("/"):
        scope = scope[1:]
    if not any(ch in scope for ch in "*?["):
        prefix = scope.rstrip("/") + "/"
        return any(rel == scope or rel.startswith(prefix) for rel in rel_paths)
    regex = _glob_regex(scope)
    return any(regex.match(rel) for rel in rel_paths)


def collect_repo_files(repo_root):
    """Sorted repo-relative POSIX paths of real files under repo_root.

    Paths inside a .git directory are skipped so version-control
    internals cannot satisfy a scope by accident.
    """
    root = pathlib.Path(repo_root).expanduser()
    files = []
    for path in root.rglob("*"):
        if ".git" in path.parts:
            continue
        if path.is_file():
            files.append(path.relative_to(root).as_posix())
    return sorted(files)


def _check_adoption(lines, generalized_version, findings):
    """(a) Adoption-line check over stripped project-guide lines."""
    joined = " ".join(lines)
    match = ADOPTION_RE.search(joined)
    adoption_line = 1
    for idx, line in enumerate(lines, start=1):
        if "adopts" in line.lower():
            adoption_line = idx
            break
    if match is None:
        if ADOPTION_NO_VERSION_RE.search(joined):
            findings.append((
                "ERROR", adoption_line,
                "adoption line names the Generalized Style Guide without a "
                "version; state the adopted version (for example "
                "'adopts the Generalized Style Guide v1.1')"))
        else:
            findings.append((
                "ERROR", 1,
                "missing adoption line; the project guide must state it "
                "adopts the Generalized Style Guide with a version (for "
                "example 'adopts the Generalized Style Guide v1.1')"))
        return
    adopted = match.group(1)
    if generalized_version is None:
        findings.append((
            "INFO", adoption_line,
            "generalized guide version could not be parsed; adoption "
            "version comparison skipped"))
    elif adopted != generalized_version:
        findings.append((
            "WARN", adoption_line,
            f"stale adoption: project adopts Generalized Style Guide "
            f"v{adopted}, generalized guide is v{generalized_version}"))


def _check_decision_line(line, idx, today, findings):
    """(d) ST-DEP-03: decision lines need a review date within 6 months."""
    if not DECISION_RE.search(line):
        return
    rm = REVIEW_RE.search(line)
    if not rm:
        findings.append((
            "ERROR", idx,
            "decision line needs review date within 6 months (ST-DEP-03)"))
        return
    review = _parse_review_date(rm.group(1))
    if review is None:
        findings.append((
            "ERROR", idx,
            f"decision line review date {rm.group(1)} is not a real date; "
            "needs review date within 6 months (ST-DEP-03)"))
    elif review < today:
        findings.append((
            "ERROR", idx,
            f"decision line review date {review} has expired; needs "
            "review date within 6 months (ST-DEP-03)"))
    elif review > add_months(today, 6):
        findings.append((
            "ERROR", idx,
            f"decision line review date {review} is more than 6 months "
            "out; needs review date within 6 months (ST-DEP-03)"))


def validate(project_text, rules, packages, today, *,
             generalized_version=_UNSET, package_statuses=None, repo_root=None):
    """Return findings as (level, line_no, message) tuples.

    generalized_version: pass the generalized guide's version string
    to enable the adoption check, or None when it could not be
    parsed (presence still enforced, comparison skipped with INFO).
    Omitting it keeps the pre-v2 behaviour for direct callers; the
    CLI always passes it. package_statuses maps package IDs to
    Available/Planned/Held. repo_root enables scope-glob matching
    against real files.
    """
    findings = []  # (level, line_no, message)
    lines = strip_ignored(project_text)
    statuses = package_statuses or {}
    repo_files = None
    if repo_root is not None:
        root = pathlib.Path(repo_root).expanduser()
        if root.is_dir():
            repo_files = collect_repo_files(root)
        else:
            findings.append((
                "ERROR", 1, f"repo root {repo_root} is not a directory"))
            repo_files = []
    if generalized_version is not _UNSET:
        _check_adoption(lines, generalized_version, findings)
    in_overrides = False
    seen = {}
    for idx, line in enumerate(lines, start=1):
        _check_decision_line(line, idx, today, findings)
        if line.startswith("## "):
            in_overrides = line.strip().lower() == "## generalized guide overrides"
            continue
        m = TAG_RE.match(line)
        if not m:
            continue
        kind, target, body = m.group(1), m.group(2), m.group(3).strip()
        if kind in ("OVERRIDE", "BYPASS") and target.startswith(LEGACY_PREFIX):
            findings.append((
                "WARN", idx,
                f"{kind} {target}: legacy SG- prefix; rename to "
                f"{canonical_rule_id(target)} (guide v2.0)"))
            target = canonical_rule_id(target)
        if not in_overrides:
            findings.append(("WARN", idx, f"{kind} {target}: tag outside the 'Generalized guide overrides' section"))
        scope = ""
        sm = SCOPE_RE.search(body)
        if sm:
            scope = sm.group(1).strip()
            body = body[:sm.start()].strip()
            if not scope:
                findings.append(("ERROR", idx, f"{kind} {target}: empty scope"))
            elif repo_files is not None and not scope_matches(scope, repo_files):
                findings.append((
                    "WARN", idx,
                    f"{kind} {target}: scope '{scope}' matches no files "
                    "under repo root"))
        key = (kind, target, scope)
        if key in seen:
            findings.append(("WARN", idx, f"{kind} {target}: duplicate tag (first on line {seen[key]})"))
        else:
            seen[key] = idx

        if kind == "OVERRIDE":
            if target not in rules:
                findings.append(("ERROR", idx, f"OVERRIDE {target}: unknown rule ID"))
                continue
            if rules[target] == "REQUIRED":
                findings.append(("ERROR", idx, f"OVERRIDE {target}: rule is REQUIRED; use BYPASS with approver and review date"))
            replacement, reason = split_reason(body)
            if not replacement or not reason:
                findings.append(("ERROR", idx, f"OVERRIDE {target}: needs '<replacement> - <reason>'"))
        elif kind == "BYPASS":
            if target not in rules:
                findings.append(("ERROR", idx, f"BYPASS {target}: unknown rule ID"))
                continue
            if rules[target] == "DEFAULT":
                findings.append(("ERROR", idx, f"BYPASS {target}: rule is DEFAULT; use OVERRIDE"))
            reason, _ = split_reason(body)
            if not reason:
                findings.append(("ERROR", idx, f"BYPASS {target}: missing reason"))
            am = APPROVED_RE.search(body)
            if not am or not am.group(1).strip():
                findings.append(("ERROR", idx, f"BYPASS {target}: missing 'approved: <name>'"))
            rm = REVIEW_RE.search(body)
            if not rm:
                findings.append(("ERROR", idx, f"BYPASS {target}: missing 'review: YYYY-MM-DD'"))
            else:
                review = _parse_review_date(rm.group(1))
                if review is None:
                    findings.append(("ERROR", idx, f"BYPASS {target}: review date {rm.group(1)} is not a real date"))
                elif review < today:
                    findings.append(("ERROR", idx, f"BYPASS {target}: review date {review} has expired"))
                elif (review - today).days > 366:
                    findings.append(("WARN", idx, f"BYPASS {target}: review date {review} is more than 12 months out"))
            if target.startswith(SECURITY_PREFIXES):
                findings.append(("INFO", idx, f"BYPASS {target}: security rule bypassed; reviews report this as a HIGH visibility finding"))
        else:  # BYPASS-LIB
            if target not in packages:
                findings.append(("ERROR", idx, f"BYPASS-LIB {target}: package not in the generalized guide's package map"))
                continue
            status = statuses.get(target)
            if status in ("Planned", "Held"):
                findings.append((
                    "WARN", idx,
                    f"BYPASS-LIB {target}: package is {status}; build "
                    "behind an interface instead (ST-LIB-02/ST-LIB-03)"))
            if "alternative:" not in body.lower():
                findings.append(("ERROR", idx, f"BYPASS-LIB {target}: missing 'alternative: <what replaces it>'"))
            else:
                reason_part, _, alt_part = body.lower().partition("alternative:")
                reason = reason_part.strip().rstrip("\u2014-").strip()
                if not reason:
                    findings.append(("ERROR", idx, f"BYPASS-LIB {target}: missing reason"))
                if not alt_part.strip():
                    findings.append(("ERROR", idx, f"BYPASS-LIB {target}: empty alternative"))
    findings.sort(key=lambda f: f[1])
    return findings


def find_generalized(arg):
    candidates = [arg] if arg else DEFAULT_GENERALIZED_CANDIDATES
    for c in candidates:
        if not c:
            continue
        p = pathlib.Path(c).expanduser()
        if p.is_file():
            return p
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate style-guide override/bypass tags.")
    ap.add_argument("project_guide", help="path to the project STYLE_GUIDE.md")
    ap.add_argument("--generalized", help="path to the Generalized Style Guide")
    ap.add_argument("--repo-root",
                    help="repo root directory; each tag scope glob must "
                         "match at least one real file under it")
    ap.add_argument("--today", help="override today's date (YYYY-MM-DD), for tests")
    ap.add_argument("--strict", action="store_true", help="warnings also fail")
    ap.add_argument("--json", action="store_true", help="emit JSON findings")
    args = ap.parse_args(argv)

    gen_path = find_generalized(args.generalized)
    if gen_path is None:
        print("ERROR: generalized guide not found; pass --generalized", file=sys.stderr)
        return 2
    gen_text = gen_path.read_text(encoding="utf-8")
    rules, packages = parse_generalized(gen_text)
    if not rules:
        print(f"ERROR: no rules parsed from {gen_path}", file=sys.stderr)
        return 2
    generalized_version = parse_generalized_version(gen_text)
    package_statuses = parse_package_statuses(gen_text)

    repo_root = None
    if args.repo_root:
        repo_root = pathlib.Path(args.repo_root).expanduser()
        if not repo_root.is_dir():
            print(f"ERROR: --repo-root {args.repo_root} is not a directory",
                  file=sys.stderr)
            return 2

    today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
    project_text = pathlib.Path(args.project_guide).expanduser().read_text(encoding="utf-8")
    findings = validate(
        project_text, rules, packages, today,
        generalized_version=generalized_version,
        package_statuses=package_statuses,
        repo_root=repo_root)

    errors = [f for f in findings if f[0] == "ERROR"]
    warnings = [f for f in findings if f[0] == "WARN"]
    if args.json:
        print(json.dumps([{"level": l, "line": n, "message": m} for l, n, m in findings], indent=1))
    else:
        for level, line_no, message in findings:
            print(f"{level} line {line_no}: {message}")
        print(f"{len(errors)} error(s), {len(warnings)} warning(s), "
              f"{len([f for f in findings if f[0] == 'INFO'])} info - "
              f"checked against {len(rules)} rules, {len(packages)} packages")
    if errors or (args.strict and warnings):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
