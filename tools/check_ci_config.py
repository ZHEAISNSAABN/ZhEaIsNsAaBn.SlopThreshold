#!/usr/bin/env python3
"""Enforce SG-SEC-15: no hardcoded environment identifiers in CI YAML.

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
    for lineno, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        for pattern, message in PATTERNS:
            if pattern.search(line):
                findings.append((str(path), lineno, message))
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


def main(argv=None):
    ap = argparse.ArgumentParser(description="SG-SEC-15 CI config check")
    ap.add_argument("paths", nargs="*", default=["."])
    args = ap.parse_args(argv)
    findings = []
    checked = 0
    for f in iter_workflows(args.paths):
        checked += 1
        findings.extend(check_file(f))
    for path, line, msg in findings:
        print(f"{path}:{line}: {msg}")
    print(f"checked {checked} workflow file(s), {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
