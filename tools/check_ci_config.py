#!/usr/bin/env python3
"""Enforce SG-SEC-15 and SG-CI-01..05: CI YAML hygiene.

Scans workflow files for inline Sonar project keys, Sonar host URLs and
token literals. Values coming from ${{ vars.* }} / ${{ secrets.* }} or
environment references pass; literal values fail.

Usage: check_ci_config.py [PATH ...]
With no PATH, scans .github/workflows under the current directory.
Exit 1 when anything is flagged.
"""
import argparse
import pathlib
import re
import sys

SHA_PIN = re.compile(r"uses:\s*([^\s#]+)")
PINNED = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}$")

PATTERNS = [
    (re.compile(r"sonar\.projectKey\s*=\s*(?!\$\{\{)([^\s\"']+)"),
     "hardcoded Sonar project key (use vars.SONAR_PROJECT_KEY)"),
    (re.compile(r"sonarscanner\s+begin[^#\n]*/k:\s*\"?(?!\$\{\{)([A-Za-z0-9_.-]+)"),
     "hardcoded Sonar project key in sonarscanner /k: (use vars.SONAR_PROJECT_KEY)"),
    (re.compile(r"sonar\.host\.url\s*=\s*\"?(https?://[^\s\"']+)"),
     "hardcoded Sonar host URL (use vars.SONAR_HOST_URL)"),
    (re.compile(r"sonar\.token\s*=\s*\"?(?!\$\{\{)([^\s\"']+)"),
     "hardcoded Sonar token (use secrets.SONAR_TOKEN)"),
    (re.compile(r"SONAR_TOKEN\s*:\s*(?!\$\{\{)([^\s\"']+)"),
     "hardcoded SONAR_TOKEN value (use secrets.SONAR_TOKEN)"),
    (re.compile(r"SONAR_HOST_URL\s*:\s*(https?://[^\s\"']+)"),
     "hardcoded SONAR_HOST_URL value (use vars.SONAR_HOST_URL)"),
]


def check_file(path):
    findings = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return [(str(path), 0, f"unreadable: {exc}")]
    text = "\n".join(lines)
    # duplicate keys within one mapping (GitHub rejects the workflow).
    # Track mapping contexts by indent; list items start a fresh context.
    stack = []  # (indent, {key: first_line})
    for lineno, line in enumerate(lines, 1):
        if not line.strip() or line.strip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        stripped = line.strip()
        if stripped.startswith("- "):
            indent += 2
            stripped = stripped[2:]
            stack = [(i, s) for i, s in stack if i < indent]
            stack.append((indent, {}))
        m = re.match(r"^([A-Za-z0-9_-]+):", stripped)
        if not m:
            continue
        stack = [(i, s) for i, s in stack if i <= indent]
        if not stack or stack[-1][0] < indent:
            stack.append((indent, {}))
        ctx = stack[-1][1]
        key = m.group(1)
        if key in ctx:
            findings.append((str(path), lineno, f"ERROR duplicate YAML key '{key}' (first at line {ctx[key]}) - GitHub rejects the workflow"))
        ctx[key] = lineno
    if "permissions:" not in text:
        findings.append((str(path), 1, "ERROR SG-CI-02: no top-level permissions declared (least-privilege token)"))
    if "write-all" in text:
        findings.append((str(path), 1, "ERROR SG-CI-02: permissions write-all is forbidden"))
    if "pull_request_target" in text and "pull_request.head" in text:
        findings.append((str(path), 1, "ERROR SG-CI-03: pull_request_target with PR head checkout runs untrusted code with secrets"))
    for lineno, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        for pattern, message in PATTERNS:
            if pattern.search(line):
                findings.append((str(path), lineno, "ERROR " + message))
        m = SHA_PIN.search(line)
        if m:
            ref = m.group(1).strip("\"'")
            if not ref.startswith(("./", "docker://")) and not PINNED.match(ref):
                findings.append((str(path), lineno, f"ERROR SG-CI-01: action not pinned by full SHA: {ref}"))
        if re.search(r"curl[^|\n]*\|\s*(sudo\s+)?(bash|sh)\b", line) or re.search(r"wget[^|\n]*\|\s*(sudo\s+)?(bash|sh)\b", line):
            findings.append((str(path), lineno, "ERROR SG-CI-04: download-and-execute in pipeline"))
    in_jobs = False
    jobs = []
    for i, ln in enumerate(lines, 1):
        if re.match(r"^jobs:\s*$", ln):
            in_jobs = True
            continue
        if in_jobs and re.match(r"^\S", ln):
            in_jobs = False
        if in_jobs and re.match(r"^  [A-Za-z0-9_-]+:\s*$", ln):
            jobs.append(i)
    timeouts = text.count("timeout-minutes:")
    if jobs and timeouts < len(jobs):
        findings.append((str(path), 1, f"WARN SG-CI-05: {len(jobs) - timeouts} job(s) without timeout-minutes"))
    return findings


def iter_workflows(roots):
    for root in roots:
        p = pathlib.Path(root)
        if p.is_file():
            yield p
            continue
        wf = p / ".github" / "workflows"
        search = wf if wf.is_dir() else p
        for f in sorted(search.rglob("*.y*ml")):
            yield f



def verify_pins(files):
    """Resolve pinned action SHAs against the GitHub API (SG-CI-01 evidence)."""
    import json as _json
    import urllib.request
    findings = []
    seen = set()
    for path in files:
        for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            m = re.search(r"uses:\s*([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)@([0-9a-f]{40})", line)
            if not m or (m.group(1), m.group(2), m.group(3)) in seen:
                continue
            seen.add((m.group(1), m.group(2), m.group(3)))
            owner, repo, sha = m.groups()
            req = urllib.request.Request(f"https://api.github.com/repos/{owner}/{repo}/commits/{sha}")
            req.add_header("User-Agent", "Mozilla/5.0")
            req.add_header("Accept", "application/vnd.github+json")
            try:
                with urllib.request.urlopen(req, timeout=20) as resp:
                    _json.loads(resp.read().decode("utf-8"))
            except Exception:
                findings.append((str(path), lineno, f"ERROR pinned action {owner}/{repo}@{sha[:10]} does not resolve to a commit on GitHub (SG-CI-01)"))
    return findings

def main(argv=None):
    ap = argparse.ArgumentParser(description="SG-SEC-15 CI config check")
    ap.add_argument("paths", nargs="*", default=["."])
    ap.add_argument("--verify-pins", action="store_true", help="Also verify each pinned action SHA resolves to a real commit on GitHub (network)")
    args = ap.parse_args(argv)
    findings = []
    checked = 0
    files = list(iter_workflows(args.paths))
    for f in files:
        checked += 1
        findings.extend(check_file(f))
    if args.verify_pins:
        findings.extend(verify_pins(files))
    for path, line, msg in findings:
        print(f"{path}:{line}: {msg}")
    errors = [f for f in findings if "ERROR" in f[2]]
    print(f"checked {checked} workflow file(s), {len(errors)} error(s), {len(findings) - len(errors)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
