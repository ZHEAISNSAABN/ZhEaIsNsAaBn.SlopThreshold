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
from dataclasses import dataclass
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
# Package names are extracted by splitting on backticks and validating each
# span with plain string checks: linear by construction, no regex for Sonar
# S8786 (super-linear backtracking) to flag.
_PKG_DOTNET_PREFIX = "ZhEaIsNsAaBn."
_PKG_NPM_PREFIX = "@zheaisnsaabn/"


def _is_package_span(span):
    if span.startswith(_PKG_DOTNET_PREFIX):
        rest = span[len(_PKG_DOTNET_PREFIX):]
        return bool(rest) and all(part.isalnum() for part in rest.split("."))
    if span.startswith(_PKG_NPM_PREFIX):
        rest = span[len(_PKG_NPM_PREFIX):]
        return bool(rest) and all(ch.islower() or ch.isdigit() or ch == "-" for ch in rest)
    return False


def find_packages(text):
    """Backtick-quoted house package names in text, in order of appearance."""
    spans = text.split("`")[1::2]
    return [span for span in spans if _is_package_span(span)]
TAG_RE = re.compile(r"^\s*[-*]\s+(OVERRIDE|BYPASS-LIB|BYPASS)\s+(\S+):\s*(.*)$")
# Linear forms: the capture's first character excludes whitespace, so it
# cannot compete with the leading \s* for the same characters (the old
# \s*([^\]]*) / \s*([^,]+) shapes backtrack quadratically on failing
# input). Captures are unchanged: group 1 still holds the scope text
# (empty for "[scope:]" / "[scope:  ]") and the approver text.
SCOPE_RE = re.compile(r"\[scope:\s*([^\s\]][^\]]*|)\]\s*$")
APPROVED_RE = re.compile(r"approved:\s*([^\s,][^,]*|\s)", re.IGNORECASE)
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
    packages = set(find_packages(text))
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


def _row_status(line):
    """Status named by a table row's last non-empty cell, or None."""
    cells = [c.strip() for c in line.split("|")]
    for cell in reversed(cells):
        if not cell:
            continue
        m = STATUS_RE.match(cell)
        if m:
            return m.group(1)
        return None
    return None


def _merge_status(statuses, pkg, status):
    """Keep the most restrictive status seen for one package."""
    current = statuses.get(pkg)
    if current is None or STATUS_SEVERITY[status] > STATUS_SEVERITY[current]:
        statuses[pkg] = status


def _apply_status_row(statuses, line):
    """Fold one table row's status into the package-status map."""
    if "|" not in line:
        return
    pkgs = find_packages(line)
    if not pkgs:
        return
    status = _row_status(line)
    if status is None:
        return
    for pkg in pkgs:
        _merge_status(statuses, pkg, status)


def parse_package_statuses(text):
    """Map package ID -> Available/Planned/Held from package-map tables.

    A table row contributes its status (the last cell, starting with
    Available, Planned or Held) to every backticked package ID in the
    row. When a package appears with several statuses, the most
    restrictive one wins (Held over Planned over Available).
    """
    statuses = {}
    for line in text.splitlines():
        _apply_status_row(statuses, line)
    return statuses


def _consume_in_comment(rest):
    """Consume text up to a comment end; return (rest, in_comment, kept)."""
    end = rest.find("-->")
    if end == -1:
        return "", True, ""
    return rest[end + 3:], False, ""


def _consume_outside_comment(rest):
    """Consume text up to a comment start; return (rest, in_comment, kept)."""
    start = rest.find("<!--")
    if start == -1:
        return "", False, rest
    prefix = rest[:start]
    end = rest.find("-->", start + 4)
    if end == -1:
        return "", True, prefix
    return rest[end + 3:], False, prefix


def _consume_comment_chunk(rest, in_comment):
    """Consume one comment-state chunk; return (rest, in_comment, kept)."""
    if in_comment:
        return _consume_in_comment(rest)
    return _consume_outside_comment(rest)


def _strip_comments_in_line(line, in_comment):
    """Remove HTML comments from one line; return (result, in_comment)."""
    result = ""
    rest = line
    while rest:
        rest, in_comment, kept = _consume_comment_chunk(rest, in_comment)
        result += kept
    return result, in_comment


def _strip_ignored_line(line, in_fence, in_comment):
    """Strip one line; return (result, in_fence, in_comment)."""
    if line.strip().startswith("```"):
        return "", not in_fence, in_comment
    if in_fence:
        return "", in_fence, in_comment
    result, in_comment = _strip_comments_in_line(line, in_comment)
    return result, in_fence, in_comment


def strip_ignored(text):
    """Blank out fenced code blocks and HTML comments, keeping line numbers."""
    out = []
    in_fence = False
    in_comment = False
    for line in text.splitlines():
        stripped, in_fence, in_comment = _strip_ignored_line(
            line, in_fence, in_comment)
        out.append(stripped)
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
    next_month = datetime.date(year + 1, 1, 1) if month == 12 else datetime.date(year, month + 1, 1)
    last_day = (next_month - datetime.timedelta(days=1)).day
    return datetime.date(year, month, min(day.day, last_day))


def _parse_review_date(raw):
    """Parse YYYY-MM-DD, returning a date or None when not a real date."""
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        return None


def _normalize_glob_pattern(pattern):
    """Normalize separators and strip a leading ./ or / from a glob."""
    pattern = pattern.replace("\\", "/").strip()
    if pattern.startswith("./"):
        pattern = pattern[2:]
    if pattern.startswith("/"):
        pattern = pattern[1:]
    return pattern


def _glob_class_end(pattern, i):
    """Index of the ] closing the class at i, or len(pattern)."""
    n = len(pattern)
    j = i + 1
    if j < n and pattern[j] in "!^":
        j += 1
    if j < n and pattern[j] == "]":
        j += 1
    while j < n and pattern[j] != "]":
        j += 1
    return j


def _glob_class_fragment(pattern, i, j):
    """Regex fragment for the class at i ending at j; return (frag, next)."""
    if j >= len(pattern):
        return re.escape("["), i + 1
    body = pattern[i + 1:j]
    if body.startswith("!"):
        body = "^" + body[1:]
    return "[" + body.replace("\\", "\\\\") + "]", j + 1


def _glob_class(pattern, i):
    """Regex fragment for the [...] class at i; return (frag, next)."""
    return _glob_class_fragment(pattern, i, _glob_class_end(pattern, i))


def _glob_double_star_token(pattern, i):
    """Fragment for a ** token at i, or None; return (frag, next)."""
    if pattern.startswith("**/", i):
        return r"(?:.*/)?", i + 3
    if pattern.startswith("/**", i) and i + 3 == len(pattern):
        return r"(?:/.*)?", i + 3
    if pattern.startswith("**", i):
        return r".*", i + 2
    return None


def _glob_single_token(pattern, i):
    """Fragment for a single-character token at i; return (frag, next)."""
    ch = pattern[i]
    if ch == "*":
        return r"[^/]*", i + 1
    if ch == "?":
        return r"[^/]", i + 1
    if ch == "[":
        return _glob_class(pattern, i)
    return re.escape(ch), i + 1


def _glob_token(pattern, i):
    """Regex fragment for the glob token at i; return (frag, next)."""
    token = _glob_double_star_token(pattern, i)
    if token is not None:
        return token
    return _glob_single_token(pattern, i)


def _glob_regex(pattern):
    """Compile a repo-relative glob to an anchored regex.

    * matches within one path segment, ** crosses segments, ? matches
    one non-separator character, and [...] is a character class.
    """
    pattern = _normalize_glob_pattern(pattern)
    out = "^"
    i = 0
    n = len(pattern)
    while i < n:
        fragment, i = _glob_token(pattern, i)
        out += fragment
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


def _resolve_repo_files(repo_root, findings):
    """Repo file list for scope checks, or None when not requested."""
    if repo_root is None:
        return None
    root = pathlib.Path(repo_root).expanduser()
    if root.is_dir():
        return collect_repo_files(root)
    findings.append((
        "ERROR", 1, f"repo root {repo_root} is not a directory"))
    return []


def _canonicalize_tag_target(kind, target, idx, findings):
    """Warn on a legacy SG- tag target; return its canonical form."""
    if kind not in ("OVERRIDE", "BYPASS"):
        return target
    if not target.startswith(LEGACY_PREFIX):
        return target
    findings.append((
        "WARN", idx,
        f"{kind} {target}: legacy SG- prefix; rename to "
        f"{canonical_rule_id(target)} (guide v2.0)"))
    return canonical_rule_id(target)


def _check_scope_value(scope, kind, target, idx, repo_files, findings):
    """Check one extracted scope value for emptiness and file matches."""
    if not scope:
        findings.append(("ERROR", idx, f"{kind} {target}: empty scope"))
        return
    if repo_files is None:
        return
    if not scope_matches(scope, repo_files):
        findings.append((
            "WARN", idx,
            f"{kind} {target}: scope '{scope}' matches no files "
            "under repo root"))


def _extract_scope(body, kind, target, idx, repo_files, findings):
    """Split a trailing [scope: ...] off body; return (scope, body)."""
    sm = SCOPE_RE.search(body)
    if not sm:
        return "", body
    scope = sm.group(1).strip()
    body = body[:sm.start()].strip()
    _check_scope_value(scope, kind, target, idx, repo_files, findings)
    return scope, body


def _check_duplicate(seen, kind, target, scope, idx, findings):
    """Warn when the same (kind, target, scope) tag repeats."""
    key = (kind, target, scope)
    if key in seen:
        findings.append(("WARN", idx, f"{kind} {target}: duplicate tag (first on line {seen[key]})"))
        return
    seen[key] = idx


def _validate_override(target, body, idx, rules, findings):
    """OVERRIDE checks: known DEFAULT rule with replacement and reason."""
    if target not in rules:
        findings.append(("ERROR", idx, f"OVERRIDE {target}: unknown rule ID"))
        return
    if rules[target] == "REQUIRED":
        findings.append(("ERROR", idx, f"OVERRIDE {target}: rule is REQUIRED; use BYPASS with approver and review date"))
    replacement, reason = split_reason(body)
    if not replacement or not reason:
        findings.append(("ERROR", idx, f"OVERRIDE {target}: needs '<replacement> - <reason>'"))


def _check_bypass_reason(body, target, idx, findings):
    """BYPASS check: a reason must be present."""
    reason, _ = split_reason(body)
    if not reason:
        findings.append(("ERROR", idx, f"BYPASS {target}: missing reason"))


def _check_bypass_approver(body, target, idx, findings):
    """BYPASS check: an 'approved: <name>' approver must be present."""
    am = APPROVED_RE.search(body)
    if not am or not am.group(1).strip():
        findings.append(("ERROR", idx, f"BYPASS {target}: missing 'approved: <name>'"))


def _check_bypass_review(body, target, idx, today, findings):
    """BYPASS check: review date present, real, unexpired, within 12 months."""
    rm = REVIEW_RE.search(body)
    if not rm:
        findings.append(("ERROR", idx, f"BYPASS {target}: missing 'review: YYYY-MM-DD'"))
        return
    review = _parse_review_date(rm.group(1))
    if review is None:
        findings.append(("ERROR", idx, f"BYPASS {target}: review date {rm.group(1)} is not a real date"))
        return
    if review < today:
        findings.append(("ERROR", idx, f"BYPASS {target}: review date {review} has expired"))
        return
    if (review - today).days > 366:
        findings.append(("WARN", idx, f"BYPASS {target}: review date {review} is more than 12 months out"))


def _check_bypass_security(target, idx, findings):
    """Report a security-rule bypass as INFO so it stays visible."""
    if target.startswith(SECURITY_PREFIXES):
        findings.append(("INFO", idx, f"BYPASS {target}: security rule bypassed; reviews report this as a HIGH visibility finding"))


def _validate_bypass(target, body, idx, rules, today, findings):
    """BYPASS checks: known REQUIRED rule with reason, approver, review."""
    if target not in rules:
        findings.append(("ERROR", idx, f"BYPASS {target}: unknown rule ID"))
        return
    if rules[target] == "DEFAULT":
        findings.append(("ERROR", idx, f"BYPASS {target}: rule is DEFAULT; use OVERRIDE"))
    _check_bypass_reason(body, target, idx, findings)
    _check_bypass_approver(body, target, idx, findings)
    _check_bypass_review(body, target, idx, today, findings)
    _check_bypass_security(target, idx, findings)


def _check_bypass_lib_status(target, idx, statuses, findings):
    """Warn when a bypassed package is Planned or Held."""
    status = statuses.get(target)
    if status in ("Planned", "Held"):
        findings.append((
            "WARN", idx,
            f"BYPASS-LIB {target}: package is {status}; build "
            "behind an interface instead (ST-LIB-02/ST-LIB-03)"))


def _check_bypass_lib_alternative(body, target, idx, findings):
    """BYPASS-LIB check: reason plus a non-empty alternative."""
    if "alternative:" not in body.lower():
        findings.append(("ERROR", idx, f"BYPASS-LIB {target}: missing 'alternative: <what replaces it>'"))
        return
    reason_part, _, alt_part = body.lower().partition("alternative:")
    reason = reason_part.strip().rstrip("\u2014-").strip()
    if not reason:
        findings.append(("ERROR", idx, f"BYPASS-LIB {target}: missing reason"))
    if not alt_part.strip():
        findings.append(("ERROR", idx, f"BYPASS-LIB {target}: empty alternative"))


def _validate_bypass_lib(target, body, idx, packages, statuses, findings):
    """BYPASS-LIB checks: known package with reason and alternative."""
    if target not in packages:
        findings.append(("ERROR", idx, f"BYPASS-LIB {target}: package not in the generalized guide's package map"))
        return
    _check_bypass_lib_status(target, idx, statuses, findings)
    _check_bypass_lib_alternative(body, target, idx, findings)


@dataclass
class _ValidationContext:
    """Shared validation state threaded through the per-line checks."""

    rules: dict
    packages: dict
    statuses: dict
    today: datetime.date
    repo_files: list
    findings: list
    seen: dict


def _validate_tag_kind(kind, target, body, idx, ctx):
    """Dispatch to the checks for one tag kind."""
    if kind == "OVERRIDE":
        _validate_override(target, body, idx, ctx.rules, ctx.findings)
        return
    if kind == "BYPASS":
        _validate_bypass(target, body, idx, ctx.rules, ctx.today, ctx.findings)
        return
    _validate_bypass_lib(target, body, idx, ctx.packages, ctx.statuses, ctx.findings)


def _process_tag_line(line, idx, in_overrides, ctx):
    """Run all tag checks for one line when it carries a tag."""
    m = TAG_RE.match(line)
    if not m:
        return
    kind, target, body = m.group(1), m.group(2), m.group(3).strip()
    target = _canonicalize_tag_target(kind, target, idx, ctx.findings)
    if not in_overrides:
        ctx.findings.append(("WARN", idx, f"{kind} {target}: tag outside the 'Generalized guide overrides' section"))
    scope, body = _extract_scope(
        body, kind, target, idx, ctx.repo_files, ctx.findings)
    _check_duplicate(ctx.seen, kind, target, scope, idx, ctx.findings)
    _validate_tag_kind(kind, target, body, idx, ctx)


def _process_line(line, idx, in_overrides, ctx):
    """Process one project-guide line; return the overrides-section flag."""
    _check_decision_line(line, idx, ctx.today, ctx.findings)
    if line.startswith("## "):
        return line.strip().lower() == "## generalized guide overrides"
    _process_tag_line(line, idx, in_overrides, ctx)
    return in_overrides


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
    repo_files = _resolve_repo_files(repo_root, findings)
    if generalized_version is not _UNSET:
        _check_adoption(lines, generalized_version, findings)
    in_overrides = False
    ctx = _ValidationContext(
        rules=rules, packages=packages, statuses=statuses, today=today,
        repo_files=repo_files, findings=findings, seen={})
    for idx, line in enumerate(lines, start=1):
        in_overrides = _process_line(line, idx, in_overrides, ctx)
    findings.sort(key=lambda f: f[1])
    return findings


def find_generalized(arg):
    candidates = [arg] if arg else list(DEFAULT_GENERALIZED_CANDIDATES)
    if not arg:
        # Pip layout: the guide ships inside the package next to tools/.
        # It outranks the legacy workspace copy (last candidate) so a
        # migrated repo validates against its pinned guide.
        packaged = pathlib.Path(__file__).resolve().parent.parent / "guide" / "STYLE_GUIDE.md"
        candidates = candidates[:-1] + [str(packaged), candidates[-1]]
    for c in candidates:
        if not c:
            continue
        p = pathlib.Path(c).expanduser()
        if p.is_file():
            return p
    return None


def _build_arg_parser():
    """Build the command-line argument parser."""
    ap = argparse.ArgumentParser(description="Validate style-guide override/bypass tags.")
    ap.add_argument("project_guide", help="path to the project STYLE_GUIDE.md")
    ap.add_argument("--generalized", help="path to the Generalized Style Guide")
    ap.add_argument("--repo-root",
                    help="repo root directory; each tag scope glob must "
                         "match at least one real file under it")
    ap.add_argument("--today", help="override today's date (YYYY-MM-DD), for tests")
    ap.add_argument("--strict", action="store_true", help="warnings also fail")
    ap.add_argument("--json", action="store_true", help="emit JSON findings")
    return ap


def _load_generalized_guide(generalized_arg):
    """Load the generalized guide; return (text, rules, packages) or None."""
    gen_path = find_generalized(generalized_arg)
    if gen_path is None:
        print("ERROR: generalized guide not found; pass --generalized", file=sys.stderr)
        return None
    gen_text = gen_path.read_text(encoding="utf-8")
    rules, packages = parse_generalized(gen_text)
    if not rules:
        print(f"ERROR: no rules parsed from {gen_path}", file=sys.stderr)
        return None
    return gen_text, rules, packages


def _resolve_cli_repo_root(repo_root_arg):
    """Resolve --repo-root; return (repo_root, ok)."""
    if not repo_root_arg:
        return None, True
    repo_root = pathlib.Path(repo_root_arg).expanduser()
    if repo_root.is_dir():
        return repo_root, True
    print(f"ERROR: --repo-root {repo_root_arg} is not a directory",
          file=sys.stderr)
    return None, False


def _resolve_today(today_arg):
    """Return the --today override date, or today's date."""
    if today_arg:
        return datetime.date.fromisoformat(today_arg)
    return datetime.date.today()


def _findings_at_level(findings, level):
    """Findings at one severity level."""
    return [f for f in findings if f[0] == level]


def _emit_text_findings(findings, rules, packages):
    """Print findings as text lines plus a summary line."""
    for level, line_no, message in findings:
        print(f"{level} line {line_no}: {message}")
    print(f"{len(_findings_at_level(findings, 'ERROR'))} error(s), "
          f"{len(_findings_at_level(findings, 'WARN'))} warning(s), "
          f"{len(_findings_at_level(findings, 'INFO'))} info - "
          f"checked against {len(rules)} rules, {len(packages)} packages")


def _emit_findings(findings, rules, packages, as_json):
    """Print findings as JSON or as text, per the --json flag."""
    if as_json:
        print(json.dumps([{"level": l, "line": n, "message": m} for l, n, m in findings], indent=1))
        return
    _emit_text_findings(findings, rules, packages)


def _exit_code(findings, strict):
    """Exit code for a finding set: 1 on errors (or warnings if strict)."""
    if _findings_at_level(findings, "ERROR"):
        return 1
    if strict and _findings_at_level(findings, "WARN"):
        return 1
    return 0


def main(argv=None):
    args = _build_arg_parser().parse_args(argv)

    loaded = _load_generalized_guide(args.generalized)
    if loaded is None:
        return 2
    gen_text, rules, packages = loaded
    generalized_version = parse_generalized_version(gen_text)
    package_statuses = parse_package_statuses(gen_text)

    repo_root, repo_ok = _resolve_cli_repo_root(args.repo_root)
    if not repo_ok:
        return 2

    today = _resolve_today(args.today)
    project_text = pathlib.Path(args.project_guide).expanduser().read_text(encoding="utf-8")
    findings = validate(
        project_text, rules, packages, today,
        generalized_version=generalized_version,
        package_statuses=package_statuses,
        repo_root=repo_root)

    _emit_findings(findings, rules, packages, args.json)
    return _exit_code(findings, args.strict)


if __name__ == "__main__":
    raise SystemExit(main())
