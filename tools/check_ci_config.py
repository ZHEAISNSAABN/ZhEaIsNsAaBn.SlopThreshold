#!/usr/bin/env python3
"""Enforce ST-SEC-15, ST-CI-01..05, ST-CI-08/09 and ST-DEP-12: CI YAML hygiene.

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
import json
import os
import pathlib
import re
import sys
import urllib.error

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from http_util import open_https

SHA_PIN = re.compile(r"uses:\s*([^\s#]+)")
# owner/repo[/path...]@<40-hex>: plain actions, subpath actions
# (owner/repo/path@sha) and reusable workflows
# (owner/repo/.github/workflows/x.yml@sha) all share this shape.
PIN_REF = re.compile(
    r"^([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)"
    r"((?:/(?!\.{1,2}(?:/|@))[A-Za-z0-9_.-]+)*)@([0-9a-f]{40})$")
PINNED = PIN_REF

GITHUB_DIR = ".github"
JOBS_RE = re.compile(r"^jobs:\s*$")

PATTERNS = [
    (re.compile(r"sonar\.projectKey\s*=\s*(?!\$)([^\s\"']+)"),
     "hardcoded Sonar project key (use vars.SONAR_PROJECT_KEY)"),
    (re.compile(r"sonarscanner\s+begin[^#\n]*/k:\s*\"?(?!\$)([A-Za-z0-9_.-]+)"),
     "hardcoded Sonar project key in sonarscanner /k: (use vars.SONAR_PROJECT_KEY)"),
    (re.compile(r"sonar\.host\.url\s*=\s*\"?(https?://[^\s\"']+)"),
     "hardcoded Sonar host URL (use vars.SONAR_HOST_URL)"),
    (re.compile(r"sonar\.token\s*=\s*\"?(?!\$)([^\s\"']+)"),
     "hardcoded Sonar token (use secrets.SONAR_TOKEN)"),
    (re.compile(r"SONAR_TOKEN\s*:\s*(?!\$)([^\s\"']+)"),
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
        if parts[i] == GITHUB_DIR and parts[i + 1] == "workflows":
            return False
        if parts[i] == GITHUB_DIR and parts[i + 1] == "actions":
            return True
    return p.name in ("action.yml", "action.yaml")


def _normalized_key_line(line):
    """Return (indent, stripped, is_list_item), or None to skip the line.

    Blank lines and comment lines carry no mapping key and are skipped.
    A list item ("- ...") counts as two extra columns of indent and its
    marker is removed, matching how the nested mapping aligns.
    """
    if not line.strip():
        return None
    if line.strip().startswith("#"):
        return None
    indent = len(line) - len(line.lstrip())
    stripped = line.strip()
    if stripped.startswith("- "):
        return (indent + 2, stripped[2:], True)
    return (indent, stripped, False)


def _reset_for_list_item(stack, indent, is_list_item):
    """Start a fresh mapping context for a list item, in place.

    Runs before the key test, exactly like the original inline code: a
    list item opens a new context even when its text holds no key.
    """
    if not is_list_item:
        return
    stack[:] = [(i, s) for i, s in stack if i < indent]
    stack.append((indent, {}))


def _key_context(stack, indent):
    """Return the mapping context dict for a key at this indent.

    Contexts deeper than the key are closed; a new context opens when
    the key sits deeper than every open context. Runs only for lines
    that actually hold a key.
    """
    stack[:] = [(i, s) for i, s in stack if i <= indent]
    if not stack or stack[-1][0] < indent:
        stack.append((indent, {}))
    return stack[-1][1]


_BLOCK_SCALAR_RE = re.compile(r"^[A-Za-z0-9_-]+:\s*[|>][+-]?\d*\s*(#.*)?$")


def _structure_lines(lines):
    """Yield (lineno, normalized) for YAML structure lines only.

    Block scalar content (run: | scripts) is literal text, not YAML
    structure: repeated shell flags like -d: are not mapping keys.
    """
    block_indent = None  # key indent of the open block scalar, if any
    for lineno, line in enumerate(lines, 1):
        if block_indent is not None:
            if not line.strip() or len(line) - len(line.lstrip()) > block_indent:
                continue
            block_indent = None
        normalized = _normalized_key_line(line)
        if normalized is None:
            continue
        if _BLOCK_SCALAR_RE.match(normalized[1]):
            block_indent = normalized[0]
        yield lineno, normalized


def _duplicate_key_findings(path, lines):
    """Flag duplicate keys within one mapping (GitHub rejects the workflow).

    Mapping contexts are tracked by indent; list items start a fresh
    context.
    """
    findings = []
    stack = []  # (indent, {key: first_line})
    for lineno, (indent, stripped, is_list_item) in _structure_lines(lines):
        _reset_for_list_item(stack, indent, is_list_item)
        m = re.match(r"^([A-Za-z0-9_-]+):", stripped)
        if not m:
            continue
        ctx = _key_context(stack, indent)
        key = m.group(1)
        if key in ctx:
            findings.append((str(path), lineno, f"ERROR duplicate YAML key '{key}' (first at line {ctx[key]}) - GitHub rejects the workflow"))
        ctx[key] = lineno
    return findings


def _workflow_only_findings(path, text):
    """ST-CI-02/03 checks; composite action files are exempt."""
    if is_action_file(path):
        return []
    findings = []
    if "permissions:" not in text:
        findings.append((str(path), 1, "ERROR ST-CI-02: no top-level permissions declared (least-privilege token)"))
    if "write-all" in text:
        findings.append((str(path), 1, "ERROR ST-CI-02: permissions write-all is forbidden"))
    if "pull_request_target" in text and "pull_request.head" in text:
        findings.append((str(path), 1, "ERROR ST-CI-03: pull_request_target with PR head checkout runs untrusted code with secrets"))
    return findings


def _pattern_findings(path, lineno, line):
    """Sonar literal findings (ST-SEC-15) for one line, in PATTERNS order."""
    findings = []
    for pattern, message in PATTERNS:
        if pattern.search(line):
            findings.append((str(path), lineno, "ERROR " + message))
    return findings


def _pin_finding(path, lineno, line):
    """ST-CI-01 finding when a uses: ref is not pinned by full SHA."""
    m = SHA_PIN.search(line)
    if not m:
        return None
    ref = m.group(1).strip("\"'")
    if ref.startswith(("./", "$/", "docker://")):
        # Local composite actions and self-repository reusable
        # workflows ($/ is the zizmor-preferred same-repo syntax)
        # carry no external ref to pin.
        return None
    if PINNED.match(ref):
        return None
    return (str(path), lineno, f"ERROR ST-CI-01: action not pinned by full SHA: {ref}")


def _is_download_execute(line):
    """True when the line pipes a curl/wget download into a shell."""
    if re.search(r"curl[^|\n]*\|\s*(sudo\s+)?(bash|sh)\b", line):
        return True
    return re.search(r"wget[^|\n]*\|\s*(sudo\s+)?(bash|sh)\b", line) is not None


def _line_findings(path, lines):
    """Per-line findings: Sonar literals, pin check, download-and-execute."""
    findings = []
    for lineno, line in enumerate(lines, 1):
        if line.strip().startswith("#"):
            continue
        findings.extend(_pattern_findings(path, lineno, line))
        pin = _pin_finding(path, lineno, line)
        if pin is not None:
            findings.append(pin)
        if _is_download_execute(line):
            findings.append((str(path), lineno, "ERROR ST-CI-04: download-and-execute in pipeline"))
    return findings


CHECKOUT_RE = re.compile(r"uses:\s*actions/checkout@")
PERSIST_RE = re.compile(r"persist-credentials:\s*(\S+)")
def _run_key(line):
    """Rest of a run: line after the key, or None. Manual parse.

    The old regex backtracked super-linearly where its two
    whitespace runs met (S8786); scanning does not.
    """
    i = 0
    n = len(line)
    while i < n and line[i] in " \t":
        i += 1
    if i < n and line[i] == "-":
        j = i + 1
        if j < n and line[j] in " \t":
            while j < n and line[j] in " \t":
                j += 1
            i = j
    if not line.startswith("run:", i):
        return None
    i += 4
    while i < n and line[i] in " \t":
        i += 1
    return line[i:]
def _expressions(text):
    """Inner text of each ${{ ... }} span, found by linear scan.

    A lazy-quantifier regex backtracks super-linearly on input
    with an unterminated ${{ (S8786); str.find does not.
    """
    spans = []
    i = 0
    while True:
        start = text.find("${{", i)
        if start < 0:
            return spans
        end = text.find("}}", start + 3)
        if end < 0:
            return spans
        spans.append(text[start + 3:end])
        i = end + 2
UNTRUSTED_CONTEXTS = ("github.event", "github.head_ref", "github.ref", "inputs.", "secrets.")
PERSIST_OK_MARKER = "zh-persist-credentials-ok"


def _step_block(lines, start):
    """Lines of the step whose uses: line is at index start (0-based)."""
    first = lines[start]
    step_indent = len(first) - len(first.lstrip())
    block = [first]
    for line in lines[start + 1:]:
        if not line.strip():
            block.append(line)
            continue
        indent = len(line) - len(line.lstrip())
        if indent <= step_indent and line.lstrip().startswith("- "):
            break
        if indent < step_indent:
            break
        block.append(line)
    return block


def _persist_finding(path, lineno, block):
    """ST-CI-08 finding for one checkout step, or None when compliant."""
    for line in block:
        m = PERSIST_RE.search(line)
        if not m:
            continue
        if m.group(1).strip("\"'").lower() == "false":
            return None
        if any(PERSIST_OK_MARKER in ln for ln in block):
            return None
        return (str(path), lineno, "ERROR ST-CI-08: checkout persists credentials; set persist-credentials: false (jobs that push authenticate explicitly and mark the step zh-persist-credentials-ok)")
    return (str(path), lineno, "ERROR ST-CI-08: checkout does not set persist-credentials: false (the token would persist in git config and leak into artifacts)")


def _checkout_findings(path, lines):
    """ST-CI-08: every actions/checkout step sets persist-credentials: false."""
    findings = []
    for i, line in enumerate(lines):
        if line.strip().startswith("#"):
            continue
        if CHECKOUT_RE.search(line):
            finding = _persist_finding(path, i + 1, _step_block(lines, i))
            if finding is not None:
                findings.append(finding)
    return findings


def _run_script_lines(lines):
    """(lineno, text) pairs that are shell script content of run: steps."""
    script = []
    block_indent = None
    for i, line in enumerate(lines, 1):
        if block_indent is not None:
            if not line.strip():
                script.append((i, line))
                continue
            indent = len(line) - len(line.lstrip())
            if indent > block_indent:
                script.append((i, line))
                continue
            block_indent = None
        rest = _run_key(line)
        if rest is None:
            continue
        rest = rest.strip()
        if rest in ("|", ">", "|-", ">-", "|+", ">+"):
            block_indent = len(line) - len(line.lstrip())
        elif rest:
            script.append((i, rest))
    return script


def _injection_findings(path, lines):
    """ST-CI-09: run: scripts never interpolate untrusted contexts."""
    findings = []
    for lineno, text in _run_script_lines(lines):
        for expr in _expressions(text):
            bad = [ctx for ctx in UNTRUSTED_CONTEXTS if ctx in expr]
            if bad:
                findings.append((str(path), lineno, f"ERROR ST-CI-09: template injection: ${{{{ {expr.strip()} }}}} interpolates {bad[0]} into a run: script; pass it through env: instead"))
    return findings


def _props_findings(path):
    """ST-DEP-12: VersionOverride is forbidden under central package management."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return [(str(path), 0, f"unreadable: {exc}")]
    findings = []
    for lineno, line in enumerate(lines, 1):
        if re.search(r"VersionOverride\s*=", line) or "<VersionOverride" in line:
            findings.append((str(path), lineno, "ERROR ST-DEP-12: VersionOverride bypasses central package management; move the version into Directory.Packages.props"))
    return findings


PROPS_NAMES = ("Directory.Packages.props", "Directory.Build.props", "Directory.Build.targets")


# Directories a repo scan never descends into: VCS, build output, and the
# pip-model tools venv (its bundled packs carry their own props/workflows).
SKIP_PARTS = (".git", "bin", "obj", "node_modules", ".venv", ".venv-tools")


def _skipped(path):
    return any(part in SKIP_PARTS for part in path.parts)



def _props_candidates(p):
    """CPM files under one root path, before dedupe and skip filters."""
    if p.is_file() and p.suffix == ".props":
        return [p]
    if not p.is_dir():
        return []
    candidates = []
    for name in PROPS_NAMES:
        candidates += sorted(p.rglob(name))
    return candidates


def iter_props(roots):
    """Central-package-management files under roots, skipping build output."""
    seen = set()
    for root in roots:
        for f in _props_candidates(pathlib.Path(root)):
            if _skipped(f):
                continue
            key = str(f)
            if key in seen:
                continue
            seen.add(key)
            yield f


def _job_start_lines(lines):
    """Line numbers where jobs start, inside the top-level jobs: mapping."""
    in_jobs = False
    jobs = []
    for i, ln in enumerate(lines, 1):
        if JOBS_RE.match(ln):
            in_jobs = True
            continue
        if in_jobs and re.match(r"^\S", ln):
            in_jobs = False
        if in_jobs and re.match(r"^ {2}[A-Za-z0-9_-]+:\s*$", ln):
            jobs.append(i)
    return jobs


def _timeout_finding(path, lines, text):
    """ST-CI-05 warning when fewer timeout-minutes than jobs; else None."""
    jobs = _job_start_lines(lines)
    if not jobs:
        return None
    if is_action_file(path):
        return None
    timeouts = text.count("timeout-minutes:")
    if timeouts >= len(jobs):
        return None
    return (str(path), 1, f"WARN ST-CI-05: {len(jobs) - timeouts} job(s) without timeout-minutes")


def _concurrency_finding(path, lines, text):
    """ST-CI-05 warning when a workflow never cancels superseded runs.

    A newer run on the same pull request or branch should cancel the
    older one (concurrency group + cancel-in-progress), except release
    workflows, which queue instead of cancelling a publish."""
    if is_action_file(path):
        return None
    if not _job_start_lines(lines):
        return None
    if re.search(r"^concurrency:\s*$", text, re.MULTILINE):
        return None
    if re.search(r"^\s+concurrency:\s*$", text, re.MULTILINE):
        return None
    return (str(path), 1,
            "WARN ST-CI-05: no concurrency group - superseded runs on the "
            "same PR/branch are not cancelled")


def _has_top_key(lines, *keys):
    """True when a line starts (column 0) with one of the keys."""
    return any(re.match(rf"({'|'.join(keys)})\s*:", line)
               for line in lines)


def _has_item_key(lines, *keys):
    """True when a stripped line is a list item or mapping with key."""
    pattern = rf"-?\s*({'|'.join(keys)})\s*:"
    return any(re.match(pattern, line.lstrip()) for line in lines)


def classify_file(path, text):
    """github | azure | compose | other - rules follow the kind.

    Unknown systems get generic checks only; GitHub demands are
    never applied to a file that is not a GitHub workflow."""
    name = path.name.lower()
    parts = {p.lower() for p in path.parts}
    if ".github" in parts:
        return "github"
    lines = text.splitlines()
    has_on = _has_top_key(lines, "on")
    if _has_top_key(lines, "services") and not has_on:
        return "compose"
    if "gitlab" in name or (_has_top_key(lines, "stages")
                             and _has_item_key(lines, "script")):
        return "other"
    if name.startswith("azure-pipelines") or (
            _has_top_key(lines, "trigger", "pool") and not has_on) or \
            _has_item_key(lines, "task"):
        return "azure"
    if has_on or _has_item_key(lines, "uses", "runs-on") or \
            _has_top_key(lines, "permissions"):
        return "github"
    return "other"


SECRET_NAME_RE = re.compile(r"password|secret|token|api[_-]?key",
                            re.IGNORECASE)


def _inline_literal_value(raw):
    """The literal secret in a YAML value, or None for references."""
    value = raw.strip().strip("'\"")
    if not value or value.startswith(("$(", "$[")) \
            or value.lower() in ("true", "false"):
        return None
    return value


def _azure_persist_marked(lines, index):
    """True when the checkout step holding lines[index] carries the
    zh-persist-credentials-ok marker (same line, checkout line, or a
    comment directly above the step), mirroring the GitHub path."""
    persist_indent = len(lines[index]) - len(lines[index].lstrip())
    start = index
    for i in range(index - 1, -1, -1):
        line = lines[i]
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        if indent < persist_indent and line.lstrip().startswith("- "):
            start = i
            break
        if indent < persist_indent:
            break
    block = lines[start:index + 1]
    if start > 0 and lines[start - 1].strip().startswith("#"):
        block = [lines[start - 1], *block]
    return any(PERSIST_OK_MARKER in ln for ln in block)


def _azure_inline_findings(path, lines):
    findings = []
    pending_name = None
    for lineno, line in enumerate(lines, 1):
        if re.search(r"persistCredentials\s*:\s*true", line, re.IGNORECASE) \
                and not _azure_persist_marked(lines, lineno - 1):
            findings.append((str(path), lineno,
                             "ERROR ST-CI-08: checkout persists credentials "
                             "(persistCredentials: true); the token would "
                             "leak into artifacts (jobs that push mark "
                             "the step zh-persist-credentials-ok)"))
        stripped = line.lstrip()
        named = re.match(r"-?\s*name\s*:\s*(\S+)", stripped)
        if named:
            pending_name = named.group(1) if SECRET_NAME_RE.search(
                named.group(1)) else None
            continue
        pending_name, finding = _azure_value_finding(
            path, lineno, stripped, pending_name)
        if finding:
            findings.append(finding)
            continue
        pair = _yaml_pair(stripped)
        if pair and SECRET_NAME_RE.search(pair[0]) \
                and "isSecret" not in line \
                and _inline_literal_value(pair[1]):
            findings.append((str(path), lineno,
                             "ERROR ST-SEC-15: inline secret value in "
                             "pipeline YAML; use a secret variable "
                             "group or key vault reference"))
    return findings


def _yaml_pair(stripped):
    """(key, value) from a 'key: value' line, or None.

    Plain string parsing: the regex form backtracks on long
    lines (S8786), and YAML keys here are simple tokens."""
    text = stripped[2:].lstrip() if stripped.startswith("- ") else stripped
    key, sep, value = text.partition(":")
    key = key.strip()
    if not sep or not key or not value.strip():
        return None
    if not all(c.isalnum() or c in "_.-" for c in key):
        return None
    return key, value.strip()


def _azure_value_finding(path, lineno, stripped, pending_name):
    """Bind a name:/value: pair; only the immediate value: line binds."""
    if not pending_name:
        return None, None
    pair = _yaml_pair(stripped)
    if not pair or pair[0] != "value":
        return None, None
    finding = None
    if _inline_literal_value(pair[1]):
        # The variable name stays out of the message: findings are
        # printed, and secret-adjacent text does not belong in logs
        # (the file:line identifies the variable).
        finding = (str(path), lineno,
                   "ERROR ST-SEC-15: inline secret value in "
                   "pipeline YAML; use a secret variable "
                   "group or key vault reference")
    return None, finding


def _azure_findings(path, lines, text):
    """Azure Pipelines checks: no GitHub permissions-key demand."""
    findings = _azure_inline_findings(path, lines)
    jobs = len(re.findall(r"^\s*-\s*job\s*:", text, re.MULTILINE))
    timeouts = len(re.findall(r"timeoutInMinutes\s*:", text))
    if jobs and timeouts < jobs:
        findings.append((str(path), 1,
                         f"WARN ST-CI-05: {timeouts} timeoutInMinutes "
                         f"for {jobs} job(s) (Azure form of the job "
                         "timeout rule)"))
    elif not jobs and not timeouts:
        findings.append((str(path), 1,
                         "WARN ST-CI-05: no timeoutInMinutes declared "
                         "(Azure form of the job timeout rule)"))
    return findings


def _compose_image_finding(path, name, start, block):
    for offset, line in enumerate(block):
        image = re.match(r"\s*image\s*:\s*(\S+)", line)
        if not image:
            continue
        ref = image.group(1).strip("'\"")
        if ref.endswith(":latest") or (
                ":" not in ref.rsplit("/", 1)[-1]
                and "@sha256:" not in ref):
            return (str(path), start + 1 + offset,
                    f"WARN ST-COMPOSE-01: service {name} image "
                    f"{ref} is not pinned to a version")
        return None
    return None


def _env_pair(line):
    """(key, value) from a 'KEY: value' or 'KEY=value' line."""
    for sep in (":", "="):
        head, found, rest = line.partition(sep)
        if not found:
            continue
        tokens = head.split()
        values = rest.split()
        if tokens and values:
            return tokens[-1], values[0]
    return None


def _compose_inline_findings(path, name, start, block):
    findings = []
    for offset, line in enumerate(block):
        if line.lstrip().startswith("#"):
            continue
        pair = _env_pair(line)
        if not pair:
            continue
        key, value = pair
        if SECRET_NAME_RE.search(key) \
                and not key.upper().endswith("_FILE") \
                and not value.startswith(("${", "$")):
            # Key name stays out of the printed message (see the
            # Azure ST-SEC-15 note); file:line identifies it.
            findings.append((str(path), start + 1 + offset,
                             f"ERROR ST-COMPOSE-05: service {name} sets "
                             "a secret to a plaintext value; "
                             "use an env file or secret reference "
                             "(ST-SEC-01)"))
    return findings


def _compose_findings(path, lines):
    """ST-COMPOSE-01..05 deterministic checks (DEFAULT rules warn;
    plaintext secrets also violate REQUIRED ST-SEC-01)."""
    services = _compose_services(lines)
    if not services:
        return [(str(path), 1,
                 "ERROR compose: file declares services: but no "
                 "service could be parsed; refusing to pass unread "
                 "content")]
    findings = []
    for name, (start, block) in services.items():
        block_text = "\n".join(block)
        justified = any(re.search(r"#.*zh-compose-ok\s+\S", ln)
                        for ln in block)
        image_finding = _compose_image_finding(path, name, start, block)
        if image_finding:
            findings.append(image_finding)
        risky = _compose_risky_keys(block_text)
        if risky and not justified:
            findings.append((str(path), start,
                             f"WARN ST-COMPOSE-02: service {name} uses "
                             f"{', '.join(risky)} without a zh-compose-ok "
                             "justification comment"))
        code_text = "\n".join(ln for ln in block
                              if not ln.lstrip().startswith("#"))
        one_shot = re.search(r"restart\s*:\s*\"?no\"?", code_text)
        has_healthcheck = "healthcheck:" in code_text and \
            not re.search(r"disable\s*:\s*true", code_text)
        if not has_healthcheck and not one_shot:
            findings.append((str(path), start,
                             f"WARN ST-COMPOSE-03: service {name} has no "
                             "healthcheck"))
        if "restart:" not in code_text:
            findings.append((str(path), start,
                             f"WARN ST-COMPOSE-04: service {name} has no "
                             "restart policy"))
        findings.extend(_compose_inline_findings(path, name, start, block))
    return findings


def _cap_add_nonempty(block_text, cap):
    """cap_add grants something: flow list, or block list items."""
    inline = cap.group(1).strip()
    if inline:
        return bool(inline.strip("[] "))
    rest = block_text[cap.end():]
    return any(line.lstrip().startswith("- ")
               for line in rest.splitlines()[:5])


def _compose_risky_keys(block_text):
    risky = []
    if re.search(r"privileged\s*:\s*\"?true\"?", block_text):
        risky.append("privileged")
    for key in ("network_mode", "pid", "ipc"):
        if re.search(key + r"\s*:\s*\"?host\"?", block_text):
            risky.append(f"{key}: host")
    cap = re.search(r"cap_add\s*:(.*)", block_text)
    if cap and _cap_add_nonempty(block_text, cap):
        risky.append("cap_add")
    if re.search(r"security_opt\s*:.*(seccomp=unconfined|"
                 r"apparmor=unconfined|label:disable)", block_text):
        risky.append("security_opt (weakening)")
    return risky


def _compose_services(lines):
    """{service: (start_line, [lines])} from the services: block.

    Service indent is learned from the first service header, so
    2-space, 4-space and commented headers all parse."""
    services = {}
    in_services = False
    current = None
    service_indent = None
    for lineno, line in enumerate(lines, 1):
        if re.match(r"^services\s*:", line):
            in_services = True
            continue
        if not in_services:
            continue
        if line and not line[0].isspace():
            break
        header = _service_header(line, service_indent)
        if header:
            service_indent, current, rest = header
            # Anchored/flow headers keep their inline content checkable.
            services[current] = (lineno, [line] if rest.startswith("{")
                                 else [])
            continue
        if current:
            services[current][1].append(line)
    return services


def _service_header(line, service_indent):
    """(indent, name, rest) for a service header line, or None."""
    stripped = line.lstrip()
    indent = len(line) - len(stripped)
    if not indent:
        return None
    name, sep, rest = stripped.partition(":")
    name = name.strip()
    if not sep or not name:
        return None
    if not all(c.isalnum() or c in "_.-" for c in name):
        return None
    if service_indent is not None and indent != service_indent:
        return None
    return indent, name, rest.strip()


def check_file(path):
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return [(str(path), 0, f"unreadable: {exc}")]
    text = "\n".join(lines)
    kind = classify_file(path, text)
    findings = []
    findings.extend(_duplicate_key_findings(path, lines))
    if kind == "compose":
        findings.extend(_compose_findings(path, lines))
        return findings
    if kind == "azure":
        findings.extend(_azure_findings(path, lines, text))
        findings.extend(_line_findings(path, lines))
        return findings
    if kind == "other":
        findings.extend(_line_findings(path, lines))
        return findings
    findings.extend(_workflow_only_findings(path, text))
    findings.extend(_line_findings(path, lines))
    findings.extend(_checkout_findings(path, lines))
    findings.extend(_injection_findings(path, lines))
    timeout = _timeout_finding(path, lines, text)
    if timeout is not None:
        findings.append(timeout)
    concurrency = _concurrency_finding(path, lines, text)
    if concurrency is not None:
        findings.append(concurrency)
    return findings


def _candidates_for_root(p):
    """Workflow and action files under one root path, in scan order."""
    if p.is_file():
        return [p]
    extra = []
    for pattern in ("azure-pipelines*.y*ml", "docker-compose*.y*ml",
                    "compose*.y*ml"):
        extra += [f for f in sorted(p.rglob(pattern)) if not _skipped(f)]
    wf = p / GITHUB_DIR / "workflows"
    if not wf.is_dir():
        return extra + [f for f in sorted(p.rglob("*.y*ml"))
                        if not _skipped(f) and f not in extra]
    candidates = extra + [f for f in sorted(wf.rglob("*.y*ml")) if not _skipped(f)]
    # Shipped pack workflow templates are held to the same rules as the
    # repo's own workflows (ST-CI-08 included): scan packs/*/.github too.
    candidates += [f for f in sorted(p.glob("packs/*/.github/workflows/*.y*ml")) if not _skipped(f)]
    actions = p / GITHUB_DIR / "actions"
    if actions.is_dir():
        candidates += sorted(actions.glob("*/action.y*ml"))
    return candidates


def iter_workflows(roots):
    seen = set()
    for root in roots:
        for f in _candidates_for_root(pathlib.Path(root)):
            key = str(f)
            if key in seen:
                continue
            seen.add(key)
            yield f


def _read_lines_replace(path):
    """File lines with undecodable bytes replaced, or None if unreadable."""
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None  # check_file already reports unreadable files


def _pin_ref_from_line(line):
    """Return (ref, PIN_REF match) for a verifiable pin, else None.

    Comment lines, lines without uses:, local/docker refs and unpinned
    refs yield None; unpinned refs are check_file's ST-CI-01 finding.
    """
    if line.strip().startswith("#"):
        return None
    raw = SHA_PIN.search(line)
    if not raw:
        return None
    ref = raw.group(1).strip("\"'")
    if ref.startswith(("./", "$/", "docker://")):
        return None
    m = PIN_REF.match(ref)
    if not m:
        return None
    return (ref, m)


def _build_pin_request(owner, repo, sha):
    """GitHub commit URL + headers for a pin, plus the explicit GH_TOKEN.

    GH_TOKEN wins over GITHUB_TOKEN; the explicit value is returned
    because a same-organization 404 is an error again when it is set.
    """
    url = f"https://api.github.com/repos/{owner}/{repo}/commits/{sha}"
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/vnd.github+json"}
    explicit_token = os.environ.get("GH_TOKEN", "")
    token = explicit_token or os.environ.get("GITHUB_TOKEN", "")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return (url, headers, explicit_token)


def _is_private_same_org_404(exc, owner, explicit_token):
    """True for a 404 that only means a private same-organization repo."""
    if exc.code != 404:
        return False
    if explicit_token:
        return False
    return os.environ.get("GITHUB_REPOSITORY_OWNER", "").lower() == owner.lower()


def _resolve_pin(path, lineno, ref, owner, repo, sha):
    """Finding when a pinned SHA does not resolve on GitHub, else None."""
    url, headers, explicit_token = _build_pin_request(owner, repo, sha)
    try:
        with open_https(url, headers=headers, timeout=20) as resp:
            json.loads(resp.read().decode("utf-8"))
        return None
    except urllib.error.HTTPError as exc:
        if _is_private_same_org_404(exc, owner, explicit_token):
            return (str(path), lineno, f"WARN pinned action {ref} is in a private same-organization repository and cannot be verified from here (ST-CI-01); set GH_TOKEN to verify it fully")
        if exc.code == 404:
            return (str(path), lineno, f"ERROR pinned action {ref} does not resolve to a commit on GitHub (ST-CI-01)")
        # 403/429/5xx: the API could not answer (rate limit or outage).
        # That is not evidence the pin is wrong; warn, do not fail.
        return (str(path), lineno, f"WARN could not verify pinned action {ref}: GitHub API returned HTTP {exc.code} (ST-CI-01); set GH_TOKEN to raise the rate limit")
    except Exception as exc:
        return (str(path), lineno, f"WARN could not verify pinned action {ref}: {type(exc).__name__} (ST-CI-01); network or API unavailable")


def _verify_pin_line(path, lineno, line, seen):
    """Finding for one line's pin, deduplicated through the seen set."""
    pin = _pin_ref_from_line(line)
    if pin is None:
        return None
    ref, m = pin
    owner, repo, _subpath, sha = m.groups()
    if (owner, repo, sha) in seen:
        return None
    seen.add((owner, repo, sha))
    return _resolve_pin(path, lineno, ref, owner, repo, sha)


def _verify_pins_in_file(path, seen):
    """Pin-resolution findings for one file; unreadable files yield none."""
    lines = _read_lines_replace(path)
    if lines is None:
        return []
    findings = []
    for lineno, line in enumerate(lines, 1):
        finding = _verify_pin_line(path, lineno, line, seen)
        if finding is not None:
            findings.append(finding)
    return findings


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
    findings = []
    seen = set()
    for path in files:
        findings.extend(_verify_pins_in_file(path, seen))
    return findings


# --- Gap slice D: cross-workflow trust + gate reality ---------------------
# Per-file lint cannot see these: a privileged trigger in one workflow
# executing artifacts/code produced by an unprivileged one, secrets
# inherited by an external reusable workflow, and a "required" check
# that can never fail or never report (renamed job, continue-on-error,
# paths-filtered pull_request trigger). Declared required checks live
# in zh.json: {"ci": {"required_checks": ["Job display name", ...]}}.

_PRIVILEGED_TRIGGERS = ("pull_request_target", "workflow_run")


def _trigger_block(lines, trigger):
    """True when the workflow triggers on `trigger` (top-level on:)."""
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if re.match(rf"on:\s*\[.*\b{trigger}\b", stripped):
            return True
        if re.match(rf"on:\s*{trigger}\s*$", stripped):
            return True
        if line[:1].isspace() and re.match(rf"{trigger}:", stripped):
            return True
    return False


def _pr_paths_filtered(lines):
    """True when pull_request trigger carries paths/paths-ignore.

    A required check on such a workflow never reports for PRs that
    touch only excluded paths, blocking merge forever (or training
    bypass). Only the pull_request block counts, not push paths."""
    in_pr = False
    pr_indent = None
    for line in lines:
        if not line.strip() or line.strip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        stripped = line.strip()
        if re.match(r"pull_request(_target)?:", stripped):
            in_pr = True
            pr_indent = indent
            continue
        if in_pr:
            if indent <= pr_indent:
                in_pr = False
            elif re.match(r"paths(-ignore)?:", stripped):
                return True
    return False


def _job_display_name(line):
    name = re.match(r"^ {4}name:\s*(\S.*)$", line)
    return name.group(1).strip("'\"") if name else None


def _jobs_section(line, in_jobs):
    if JOBS_RE.match(line):
        return True
    if in_jobs and re.match(r"^\S", line):
        return False
    return in_jobs


def _job_blocks(lines):
    """[(job_id, display_name, block_lines)] from the jobs: mapping."""
    jobs = []
    in_jobs = False
    current = None
    for line in lines:
        in_jobs = _jobs_section(line, in_jobs)
        if not in_jobs or JOBS_RE.match(line):
            continue
        m = re.match(r"^ {2}([A-Za-z0-9_-]+):\s*$", line)
        if m:
            current = [m.group(1), None, []]
            jobs.append(current)
            continue
        if current is not None:
            current[2].append(line)
            if current[1] is None:
                current[1] = _job_display_name(line)
    return [(j[0], j[1] or j[0], j[2]) for j in jobs]


def _job_never_fails(block):
    """continue-on-error / if: false at job level (4-space indent)."""
    for line in block:
        if re.match(r"^ {4}continue-on-error:\s*true\s*$", line):
            return "continue-on-error: true"
        if re.match(r"^ {4}if:\s*(false|\$\{\{\s*false\s*\}\})\s*$", line):
            return "if: false"
    return None


def _privileged_findings(path, lines, text):
    """ST-CI-03 cross-workflow: privileged trigger + untrusted input."""
    findings = []
    privileged = [t for t in _PRIVILEGED_TRIGGERS
                  if _trigger_block(lines, t)]
    if privileged:
        trig = privileged[0]
        executes = any("run:" in ln and any(
            tok in ln for tok in ("./", "bash ", "sh ", "python"))
            for ln in lines)
        if "download-artifact" in text and executes:
            findings.append((str(path), 1,
                f"ERROR ST-CI-03: {trig} workflow downloads an "
                "artifact and executes shell commands; artifacts "
                "from unprivileged runs are untrusted code with "
                "secrets - verify provenance/checksum first"))
        event_ref = any(ln.strip().startswith("ref:") and
                        ("head" in ln or "github.event" in ln)
                        for ln in lines)
        if "secrets." in text and event_ref:
            findings.append((str(path), 1,
                f"ERROR ST-CI-03: {trig} workflow checks out an "
                "event-derived ref while secrets are in scope"))
    findings.extend(_inherit_findings(path, lines))
    return findings


def _inherit_findings(path, lines):
    findings = []
    for lineno, line in enumerate(lines, 1):
        if not re.search(r"secrets:\s*inherit", line):
            continue
        uses = [ln for ln in lines[max(0, lineno - 6):lineno]
                if "uses:" in ln and "./" not in ln and "$/" not in ln]
        if uses:
            findings.append((str(path), lineno,
                "ERROR ST-CI-03: secrets: inherit passes every "
                "secret to an external reusable workflow; pass "
                "named secrets only"))
    return findings


def _pr_job_findings(path, lines, pr_jobs):
    """Gate-reality warnings for one pull_request workflow."""
    findings = []
    if _pr_paths_filtered(lines):
        findings.append((str(path), 1,
            "WARN ST-CI-06: pull_request paths filter - a required "
            "check from this workflow never reports on excluded "
            "PRs; use a paths-aware aggregator job instead"))
    for _job_id, display, block in _job_blocks(lines):
        pr_jobs.setdefault(display, []).append(str(path))
        never = _job_never_fails(block)
        if never:
            findings.append((str(path), 1,
                f"WARN ST-CI-06: job '{display}' has {never} - as a "
                "required check it can never block a merge"))
    return findings


def _cross_workflow_findings(files):
    """Trust-graph and gate-reality findings across all workflows."""
    findings = []
    pr_jobs = {}
    for path in files:
        lines = _read_lines_replace(path)
        if lines is None or is_action_file(path):
            continue
        if "packs" in path.parts:
            continue
        text = "\n".join(lines)
        if classify_file(path, text) != "github":
            continue
        findings.extend(_privileged_findings(path, lines, text))
        if _trigger_block(lines, "pull_request") or \
                _trigger_block(lines, "pull_request_target"):
            findings.extend(_pr_job_findings(path, lines, pr_jobs))
    for display, paths in sorted(pr_jobs.items()):
        if len(paths) > 1:
            findings.append((paths[0], 1,
                f"WARN ST-CI-06: job name '{display}' is produced by "
                f"{len(paths)} pull_request workflows - required-check "
                "matching is ambiguous after a rename"))
    findings.extend(_required_check_findings(pr_jobs))
    return findings

def _required_check_findings(pr_jobs):
    """Declared required checks must exist as PR job names."""
    cfg = pathlib.Path("zh.json")
    if not cfg.is_file():
        return []
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    declared = (data.get("ci") or {}).get("required_checks") or []
    findings = []
    for name in declared:
        if name not in pr_jobs:
            findings.append(("zh.json", 1,
                f"ERROR ST-CI-06: declared required check '{name}' "
                "matches no pull_request job name - renamed or removed "
                "jobs leave branch protection waiting forever"))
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
    for f in iter_props(args.paths):
        checked += 1
        findings.extend(_props_findings(f))
    findings.extend(_cross_workflow_findings(files))
    if args.verify_pins:
        findings.extend(verify_pins(files))
    for path, line, msg in findings:
        print(f"{path}:{line}: {msg}")
    errors = [f for f in findings if "ERROR" in f[2]]
    print(f"checked {checked} CI file(s), {len(errors)} error(s), {len(findings) - len(errors)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
