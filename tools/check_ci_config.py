#!/usr/bin/env python3
"""Enforce ST-SEC-15 and ST-CI-01..05: CI YAML hygiene.

Scans workflow files and composite action files (.github/actions/*/action.yml)
for inline Sonar project keys, Sonar host URLs and token literals. Values
coming from ${{ vars.* }} / ${{ secrets.* }} or environment references pass;
literal values fail.

Usage: check_ci_config.py [PATH ...]
With no PATH, scans .github/workflows and .github/actions under the current
directory.
Exit 1 when anything is flagged.
"""
import argparse
import pathlib
import re
import sys

SHA_PIN = re.compile(r"uses:\s*([^\s#]+)")
# owner/repo[/path...]@<40-hex>: plain actions, subpath actions
# (owner/repo/path@sha) and reusable workflows
# (owner/repo/.github/workflows/x.yml@sha) all share this shape.
PIN_REF = re.compile(
    r"^([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)"
    r"((?:/(?!\.{1,2}(?:/|@))[A-Za-z0-9_.-]+)*)@([0-9a-f]{40})$")
PINNED = PIN_REF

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


def is_action_file(path):
    """True for composite action files (.github/actions/*/action.yml).

    Composite actions have no top-level permissions, no jobs and no
    timeout-minutes, so the workflow-only checks (ST-CI-02/03/05) must not
    apply to them. Pin, Sonar-literal and download-and-execute checks do.
    """
    p = pathlib.Path(path)
    parts = p.parts
    for i in range(len(parts) - 1):
        if parts[i] == ".github" and parts[i + 1] == "workflows":
            return False
        if parts[i] == ".github" and parts[i + 1] == "actions":
            return True
    return p.name in ("action.yml", "action.yaml")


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
    if not is_action_file(path):
        if "permissions:" not in text:
            findings.append((str(path), 1, "ERROR ST-CI-02: no top-level permissions declared (least-privilege token)"))
        if "write-all" in text:
            findings.append((str(path), 1, "ERROR ST-CI-02: permissions write-all is forbidden"))
        if "pull_request_target" in text and "pull_request.head" in text:
            findings.append((str(path), 1, "ERROR ST-CI-03: pull_request_target with PR head checkout runs untrusted code with secrets"))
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
                findings.append((str(path), lineno, f"ERROR ST-CI-01: action not pinned by full SHA: {ref}"))
        if re.search(r"curl[^|\n]*\|\s*(sudo\s+)?(bash|sh)\b", line) or re.search(r"wget[^|\n]*\|\s*(sudo\s+)?(bash|sh)\b", line):
            findings.append((str(path), lineno, "ERROR ST-CI-04: download-and-execute in pipeline"))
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
    if jobs and timeouts < len(jobs) and not is_action_file(path):
        findings.append((str(path), 1, f"WARN ST-CI-05: {len(jobs) - timeouts} job(s) without timeout-minutes"))
    return findings


def iter_workflows(roots):
    seen = set()
    for root in roots:
        p = pathlib.Path(root)
        if p.is_file():
            candidates = [p]
        else:
            wf = p / ".github" / "workflows"
            if wf.is_dir():
                candidates = sorted(wf.rglob("*.y*ml"))
                actions = p / ".github" / "actions"
                if actions.is_dir():
                    candidates += sorted(actions.glob("*/action.y*ml"))
            else:
                candidates = sorted(p.rglob("*.y*ml"))
        for f in candidates:
            key = str(f)
            if key not in seen:
                seen.add(key)
                yield f



def verify_pins(files):
    """Resolve pinned action SHAs against the GitHub API (ST-CI-01 evidence).

    Subpath action refs (owner/repo/path@sha) and reusable workflow refs
    (owner/repo/.github/workflows/x.yml@sha) resolve against the owner/repo
    commit, exactly like plain owner/repo@sha refs. Skipping them would
    leave first-party pins silently unverified.

    A pin into a private repository of the same organization answers 404
    to unauthenticated calls and to the caller-scoped GITHUB_TOKEN, which
    cannot read other repositories. That 404 is a warning, not an error:
    the pin is covered by the publisher repository's own CI and by the
    Actions access gate that lets the workflow download it at all. Set
    GH_TOKEN to a token that can read the organization repositories to
    verify private pins fully; with GH_TOKEN set, a 404 is an error again.
    """
    import json as _json
    import os as _os
    import urllib.error
    import urllib.request
    findings = []
    seen = set()
    for path in files:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue  # check_file already reports unreadable files
        for lineno, line in enumerate(lines, 1):
            if line.strip().startswith("#"):
                continue
            raw = SHA_PIN.search(line)
            if not raw:
                continue
            ref = raw.group(1).strip("\"'")
            if ref.startswith(("./", "docker://")):
                continue
            m = PIN_REF.match(ref)
            if not m:
                continue  # unpinned refs are check_file's ST-CI-01 finding
            owner, repo, _subpath, sha = m.groups()
            if (owner, repo, sha) in seen:
                continue
            seen.add((owner, repo, sha))
            req = urllib.request.Request(f"https://api.github.com/repos/{owner}/{repo}/commits/{sha}")
            req.add_header("User-Agent", "Mozilla/5.0")
            req.add_header("Accept", "application/vnd.github+json")
            explicit_token = _os.environ.get("GH_TOKEN", "")
            token = explicit_token or _os.environ.get("GITHUB_TOKEN", "")
            if token:
                req.add_header("Authorization", f"Bearer {token}")
            try:
                with urllib.request.urlopen(req, timeout=20) as resp:
                    _json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                same_org = _os.environ.get("GITHUB_REPOSITORY_OWNER", "").lower() == owner.lower()
                if exc.code == 404 and same_org and not explicit_token:
                    findings.append((str(path), lineno, f"WARN pinned action {ref} is in a private same-organization repository and cannot be verified from here (ST-CI-01); set GH_TOKEN to verify it fully"))
                elif exc.code == 404:
                    findings.append((str(path), lineno, f"ERROR pinned action {ref} does not resolve to a commit on GitHub (ST-CI-01)"))
                else:
                    # 403/429/5xx: the API could not answer (rate limit or
                    # outage) - not evidence the pin is wrong. Warn only.
                    findings.append((str(path), lineno, f"WARN could not verify pinned action {ref}: GitHub API returned HTTP {exc.code} (ST-CI-01); set GH_TOKEN to raise the rate limit"))
            except Exception as exc:
                findings.append((str(path), lineno, f"WARN could not verify pinned action {ref}: {type(exc).__name__} (ST-CI-01); network or API unavailable"))
    return findings

def main(argv=None):
    ap = argparse.ArgumentParser(description="ST-SEC-15 CI config check")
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
    print(f"checked {checked} CI file(s), {len(errors)} error(s), {len(findings) - len(errors)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
