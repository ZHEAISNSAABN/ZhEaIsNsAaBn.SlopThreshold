#!/usr/bin/env python3
"""zh - the SlopThreshold command line: one entry point for the house enforcement tools.

Granular commands (one concern each; CI runs these in parallel jobs):
  zh tags        validate style-guide OVERRIDE/BYPASS tags
  zh chars       human-characters check (ST-FMT-13/14/15)
  zh ci          CI config check (ST-SEC-15: no inline keys/hosts/tokens)
  zh hook        AI-agent edit hook: route checks by edited file, exit 2 with findings
  zh health      grade package pins against the ST-DEP health gate
  zh drift       Sonar profile vs editorconfig severity drift
  zh metrics     Sonar repeat-mining report
  zh format      formatting verify (dotnet format / prettier)
  zh lint        eslint / stylelint / hadolint / actionlint
  zh secrets     gitleaks scan
  zh build       build what the repo contains
  zh test        run the repo's tests
  zh codeql      CodeQL security scan (manual; CI runs it on UAT/Prod PRs)
  zh skillspector  SkillSpector agent-skill security scan (manual; CI gates on it)

Composite commands (one per moment; humans and hooks run these):
  zh check       tags + health + format + lint + secrets (+ drift)
  zh pr          check + build + test (local mirror of CI)
  zh release     pr + health evidence refresh + metrics
  zh adopt       install packs, starter guide, tools and hook into a repo
                 (--pip pins slopthreshold instead of copying tools/)
  zh doctor      tool availability, pins and repo wiring status

Every command is a thin wrapper: the real work stays in the existing
scripts and binaries, so granular and composite runs can never disagree.
Exit code: 0 pass, 1 a check failed, 2 usage/setup problem.
--json prints one structured summary (for CI and AI review layers).
--staged scopes file-based checks to staged files (pre-commit use).
"""
import argparse
import importlib.util
import json
import os
import os
import pathlib
import re
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent

STYLE_GUIDE_MD = "STYLE_GUIDE.md"
VALIDATE_GUIDE_TAGS_PY = "validate_guide_tags.py"
BYPASS_TAG_VALIDATOR_SCRIPT = "bypass-tag-validator/validate_guide_tags.py"
CHECK_PACKAGE_HEALTH_PY = "check_package_health.py"
HEALTH_GATE_CHECKER_SCRIPT = "health-gate-checker/check_package_health.py"
DIRECTORY_PACKAGES_PROPS = "Directory.Packages.props"
PACKAGE_JSON = "package.json"
CHECK_CHARACTERS_PY = "check_characters.py"
HUMAN_CHARACTERS_SCRIPT = "human-characters/check_characters.py"
CSPROJ_GLOB = "*.csproj"
SLN_GLOB = "*.sln*"
CHECK_CI_CONFIG_PY = "check_ci_config.py"
CI_CONFIG_CHECK_SCRIPT = "ci-config-check/check_ci_config.py"
WORKFLOWS_DIR = ".github/workflows"


def find_tool(*relative_candidates):
    """Locate a house script: beside zh.py, in tools/, or in the staging layout."""
    roots = [HERE, HERE / "tools", pathlib.Path.cwd() / "tools", HERE.parent]
    for root in roots:
        for rel in relative_candidates:
            candidate = root / rel
            if candidate.is_file():
                return candidate
    return None


def _windows_shim_cmd(resolved, rest):
    """cmd.exe invocation for a .cmd/.bat shim (CreateProcess cannot run
    batch files directly, which is how npx/npm ship on Windows)."""
    comspec = os.environ.get("COMSPEC") or shutil.which("cmd") or "cmd.exe"
    return [comspec, "/c", resolved, *rest]


def _resolve_cmd(cmd):
    """Resolve a bare tool name to its PATH entry; wrap Windows shims."""
    if not cmd:
        return cmd
    name = cmd[0]
    if os.name == "nt" and name.lower().endswith((".cmd", ".bat")):
        return _windows_shim_cmd(name, cmd[1:])
    if os.sep in name or pathlib.Path(name).is_file():
        return cmd
    resolved = shutil.which(name)
    if not resolved:
        return cmd
    if os.name == "nt" and resolved.lower().endswith((".cmd", ".bat")):
        return _windows_shim_cmd(resolved, cmd[1:])
    return [resolved, *cmd[1:]]


def run(cmd, cwd=None):
    """Run a command; a missing/unrunnable tool is a result, not a crash.

    Doctor and the checks probe optional tools on adopter machines
    (Windows included): FileNotFoundError/OSError becomes exit 127 with
    the reason, so callers render SKIP instead of a traceback."""
    try:
        proc = subprocess.run(_resolve_cmd(cmd), cwd=cwd, capture_output=True, text=True)
    except OSError as exc:
        return 127, f"could not run {cmd[0] if cmd else ''}: {exc}"
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def staged_files():
    code, out = run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"])
    return out.splitlines() if code == 0 else []


def find_guide():
    for candidate in ["docs/STYLE_GUIDE.md", STYLE_GUIDE_MD]:
        if pathlib.Path(candidate).is_file():
            return candidate
    return None


def _load_zh_config():
    """Repo-local zh.json: chars_allow (globs), languages (content language
    codes for ST-FMT-15), drift_args (extra args).

    Vendored layout keeps zh.json beside tools/ (parent of zh.py's folder);
    the pip-installed layout has no repo-relative anchor, so fall back to
    the working directory (zh runs from the repo root)."""
    here = pathlib.Path(__file__).resolve().parent
    for cfg_path in [here.parent / "zh.json", pathlib.Path.cwd() / "zh.json"]:
        if cfg_path.is_file():
            try:
                return json.loads(cfg_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return {}
    return {}


ZH_CONFIG = _load_zh_config()


def result(name, status, detail=""):
    return {"check": name, "status": status, "detail": detail}


def check_tags(args):
    script = find_tool(VALIDATE_GUIDE_TAGS_PY, BYPASS_TAG_VALIDATOR_SCRIPT)
    guide = args.guide or find_guide()
    if not script:
        return result("tags", "skip", "validator not found")
    if not guide:
        return result("tags", "skip", "no project guide found - run zh adopt first")
    code, out = run([sys.executable, str(script), guide, "--strict"])
    return result("tags", "pass" if code == 0 else "fail", out.splitlines()[-1] if out else "")


def _pin_applies(filename, staged_mode, staged):
    if not pathlib.Path(filename).is_file():
        return False
    if not staged_mode:
        return True
    return filename in staged or pathlib.Path(filename).as_posix() in staged


_DISCOVERY_SKIP_DIRS = {
    ".git", "node_modules", "bin", "obj", "dist", ".angular", ".next",
    ".venv", ".venv-tools", "__pycache__", "artifacts", "coverage",
    "TestResults", ".vs",
}
_DISCOVERY_MAX_DEPTH = 3


def _discover_files(filename):
    """Repo root first, then nested copies (monorepo app roots), depth-capped."""
    found = []
    for dirpath, dirnames, filenames in os.walk("."):
        depth = len(pathlib.Path(dirpath).parts)
        dirnames[:] = [d for d in dirnames if d not in _DISCOVERY_SKIP_DIRS]
        if depth > _DISCOVERY_MAX_DEPTH:
            dirnames[:] = []
            continue
        if filename in filenames:
            found.append(str(pathlib.Path(dirpath) / filename))
    return sorted(found, key=lambda p: (len(pathlib.Path(p).parts), p))


def _node_app_roots():
    roots = []
    for package_json in _discover_files(PACKAGE_JSON):
        parent = str(pathlib.Path(package_json).parent)
        roots.append("." if parent == "." else parent)
    return roots


def _health_targets(staged_mode, staged):
    targets = []
    for flag, filename in (("--props", DIRECTORY_PACKAGES_PROPS), ("--npm", PACKAGE_JSON)):
        for path in _discover_files(filename):
            if _pin_applies(path, staged_mode, staged):
                targets.append([flag, path])
    return targets


def _health_detail(out):
    for ln in out.splitlines():
        if ln.startswith(("FAIL", "WARN")):
            return ln
    return out.splitlines()[0] if out else ""


def _health_results(script, targets):
    worst = "pass"
    details = []
    for target in targets:
        code, out = run([sys.executable, str(script), *target])
        if code != 0:
            worst = "fail"
        detail = _health_detail(out)
        if len(targets) > 1 or "/" in target[1]:
            detail = f"{target[1]}: {detail}"
        details.append(detail)
    return worst, details


def check_health(args):
    script = find_tool(CHECK_PACKAGE_HEALTH_PY, HEALTH_GATE_CHECKER_SCRIPT)
    if not script:
        return result("health", "skip", "health checker not found")
    staged = staged_files() if args.staged else []
    targets = _health_targets(args.staged, staged)
    if args.staged and not targets:
        return result("health", "skip", "pins unchanged")
    if not targets:
        return result("health", "skip", "no Directory.Packages.props or package.json found (root or nested app roots)")
    worst, details = _health_results(script, targets)
    return result("health", worst, "; ".join(details))


def _zizmor_result():
    """ST-CI-12: workflow security lint via zizmor when installed."""
    if not shutil.which("zizmor"):
        return None
    targets = [d for d in (WORKFLOWS_DIR, ".github/actions") if pathlib.Path(d).is_dir()]
    targets += sorted(str(p) for p in pathlib.Path("packs").glob("*/.github/workflows") if p.is_dir())
    if not targets:
        return None
    code, out = run(["zizmor", "--offline", "--format", "plain", *targets])
    if code != 0 and out:
        print(out)
    return ("zizmor", code)


def _workflow_mentions(needle):
    workflows = pathlib.Path(WORKFLOWS_DIR)
    if not workflows.is_dir():
        return False
    for wf in list(workflows.glob("*.yml")) + list(workflows.glob("*.yaml")):
        try:
            if needle in wf.read_text(encoding="utf-8", errors="ignore").lower():
                return True
        except OSError:
            continue
    return False


def _not_checked_detail(tool, workflow_needle, what):
    if _workflow_mentions(workflow_needle):
        return f"{tool} not installed locally; a workflow step runs it - the CI result decides"
    return f"{tool} not installed and no workflow step found - {what} not checked"


def check_ci(args):
    """ST-CI-01..05/08/09 + ST-DEP-06 checker, plus zizmor (ST-CI-12)."""
    base = check_script("ci", [CHECK_CI_CONFIG_PY, CI_CONFIG_CHECK_SCRIPT])
    zizmor = _zizmor_result()
    if zizmor is None:
        detail = base["detail"]
        if base["status"] == "pass":
            note = _not_checked_detail("zizmor", "zizmor", "workflow lint")
            detail = (detail + "; " + note).strip("; ")
        return result("ci", base["status"], detail)
    if zizmor[1] != 0:
        return result("ci", "fail", "zizmor findings (see above)")
    return result("ci", base["status"], (base["detail"] + "; zizmor clean").strip("; "))


def _drift_editorconfig(script, drift_args):
    if "--editorconfig" in drift_args:
        idx = drift_args.index("--editorconfig")
        if idx + 1 < len(drift_args) and pathlib.Path(drift_args[idx + 1]).is_file():
            return drift_args[idx + 1]
        return None
    candidates = [".editorconfig", "editorconfig-pack/.editorconfig",
                  "packs/editorconfig-pack/.editorconfig"]
    if script:
        candidates.append(str(pathlib.Path(script).resolve().parent.parent
                              / "editorconfig-pack" / ".editorconfig"))
    for candidate in candidates:
        if pathlib.Path(candidate).is_file():
            return candidate
    return None


def check_drift(args):
    """Sonar drift needs the adopted editorconfig pack; before adoption it
    skips with the adopt hint instead of failing a first run."""
    script = find_tool("check_sonar_drift.py", "sonar-drift-check/check_sonar_drift.py")
    if not script:
        return result("drift", "skip", "drift tool not installed yet")
    drift_args = list(ZH_CONFIG.get("drift_args", []))
    editorconfig = _drift_editorconfig(script, drift_args)
    if not editorconfig:
        return result("drift", "skip",
                      "not adopted yet - run zh adopt first "
                      "(drift compares the Sonar profile with the editorconfig pack)")
    if "--editorconfig" not in drift_args:
        drift_args = ["--editorconfig", editorconfig, *drift_args]
    code, out = run([sys.executable, str(script), *drift_args])
    detail = out.splitlines()[-1] if out else ""
    if code == 2:
        return result("drift", "skip", f"drift not checked: {detail}")
    return result("drift", "pass" if code == 0 else "fail", detail)


def check_script(name, candidates, extra=None):
    script = find_tool(*candidates)
    if not script:
        return result(name, "skip", f"{name} tool not installed yet")
    code, out = run([sys.executable, str(script), *(extra or [])])
    return result(name, "pass" if code == 0 else "fail", out.splitlines()[-1] if out else "")


def check_chars(args):
    """ST-FMT-13/14/15: human characters only (staged files in pre-commit)."""
    script = find_tool(CHECK_CHARACTERS_PY, HUMAN_CHARACTERS_SCRIPT)
    if not script:
        return result("chars", "skip", "chars tool not installed yet")
    targets = staged_files() if args.staged else ["."]
    if args.staged and not targets:
        return result("chars", "skip", "nothing staged")
    code, out = run([sys.executable, str(script), *targets,
                     *_chars_allow_args(), *_chars_language_args()])
    detail = _chars_detail(out)
    return result("chars", "pass" if code == 0 else "fail", detail)


def _chars_detail(out):
    """Grouped checker output -> one table line: buckets first, counts last."""
    if not out:
        return ""
    lines = out.splitlines()
    buckets = [ln for ln in lines if ln.startswith(("ERROR", "WARN", "INFO"))]
    summary = lines[-1] if lines[-1].startswith("checked") else ""
    parts = buckets[:3]
    if summary:
        parts.append(summary)
    if parts:
        return "; ".join(parts)
    return lines[0] if lines else ""


def _pass_fail_result(name, ran):
    failed = [n for n, c in ran if c != 0]
    if failed:
        return result(name, "fail", ", ".join(failed))
    return result(name, "pass", "clean")


def _has_dotnet_project():
    return bool(list(pathlib.Path(".").glob(SLN_GLOB)) + list(pathlib.Path(".").glob(CSPROJ_GLOB)))


def _dotnet_format_cmd(args):
    cmd = ["dotnet", "format", "--verify-no-changes"] if not args.fix else ["dotnet", "format"]
    if not args.staged:
        return cmd
    cs = [f for f in staged_files() if f.endswith(".cs")]
    if cs:
        cmd += ["--include", *cs]
    return cmd


def _format_dotnet(args):
    if not shutil.which("dotnet"):
        return None
    if not _has_dotnet_project():
        return None
    code, _ = run(_dotnet_format_cmd(args))
    return ("dotnet-format", code)


def _prettier_ready(root):
    base = pathlib.Path(root)
    has_config = any(list(base.glob(pat)) for pat in
                     (".prettierrc*", "prettier.config.*"))
    return has_config and (base / "node_modules").is_dir()


def _format_prettier(args):
    if not shutil.which("npx"):
        return []
    entries = []
    for root in _node_app_roots():
        if not _prettier_ready(root):
            continue
        pattern = ("src/**/*.{ts,html,scss,json}" if (pathlib.Path(root) / "src").is_dir()
                   else "**/*.{ts,html,scss,json}")
        cmd = ["npx", "prettier", "--write" if args.fix else "--check", pattern]
        code, _ = run(cmd, cwd=root)
        entries.append((_root_label("prettier", root), code))
    return entries


def _root_label(name, root):
    return name if root == "." else f"{name}({root})"


def check_format(args):
    entries = []
    dotnet = _format_dotnet(args)
    if dotnet is not None:
        entries.append(dotnet)
    entries.extend(_format_prettier(args))
    if not entries:
        return result("format", "skip", "no formatters apply")
    return _pass_fail_result("format", entries)


def _node_linter_ready(config_glob, root="."):
    if not shutil.which("npx"):
        return False
    if not list(pathlib.Path(root).glob(config_glob)):
        return False
    return (pathlib.Path(root) / "node_modules").is_dir()


def _lint_files(args, staged, extensions, default, root="."):
    if not args.staged:
        return default
    files = []
    for f in staged:
        if not f.endswith(extensions):
            continue
        if root == ".":
            files.append(f)
        elif f.startswith(root.rstrip("/") + "/"):
            files.append(f[len(root.rstrip("/")) + 1:])
    return files


def _lint_eslint(args, staged):
    entries = []
    for root in _node_app_roots():
        if not _node_linter_ready("eslint.config.*", root):
            continue
        files = _lint_files(args, staged, (".ts", ".html"), ["."], root)
        if not files:
            continue
        code, _ = run(["npx", "eslint", "--max-warnings=0", *files], cwd=root)
        entries.append((_root_label("eslint", root), code))
    return entries


def _lint_stylelint(args, staged):
    entries = []
    for root in _node_app_roots():
        if not _node_linter_ready(".stylelintrc*", root):
            continue
        files = _lint_files(args, staged, (".scss", ".css"), ["src/**/*.scss"], root)
        if not files:
            continue
        code, _ = run(["npx", "stylelint", *files], cwd=root)
        entries.append((_root_label("stylelint", root), code))
    return entries


def _lint_actionlint():
    if not shutil.which("actionlint"):
        return None
    if not pathlib.Path(WORKFLOWS_DIR).is_dir():
        return None
    code, _ = run(["actionlint"])
    return ("actionlint", code)


def _lint_hadolint():
    if not shutil.which("hadolint"):
        return None
    dockerfiles = [str(p) for p in pathlib.Path(".").rglob("Dockerfile*") if "node_modules" not in str(p)]
    if not dockerfiles:
        return None
    code, _ = run(["hadolint", "--config", ".hadolint.yaml", *dockerfiles])
    return ("hadolint", code)


def _lint_ruff(args, staged):
    files = _lint_files(args, staged, (".py",), ["tools"])
    if not files:
        return None
    if not (shutil.which("ruff") or _module_available("ruff")):
        return None
    code, out = run([sys.executable, "-m", "ruff", "check", *files])
    if code != 0 and out:
        print(out)
    return ("ruff", code)


def _module_available(name):
    import importlib.util
    return importlib.util.find_spec(name) is not None


def _lint_skip_hint():
    for root in _node_app_roots():
        if not (pathlib.Path(root) / "node_modules").is_dir():
            return "run npm ci first" if root == "." else f"run npm ci in {root} first"
    return "no linters apply"


def check_lint(args):
    staged = staged_files() if args.staged else []
    ran = []
    ran.extend(_lint_eslint(args, staged))
    ran.extend(_lint_stylelint(args, staged))
    for entry in (_lint_actionlint(), _lint_hadolint(), _lint_ruff(args, staged)):
        if entry is not None:
            ran.append(entry)
    if not ran:
        return result("lint", "skip", _lint_skip_hint())
    return _pass_fail_result("lint", ran)


def check_secrets(args):
    if not shutil.which("gitleaks"):
        return result("secrets", "skip",
                      _not_checked_detail("gitleaks", "gitleaks", "secrets"))
    cmd = ["gitleaks", "protect", "--staged", "--redact"] if args.staged else ["gitleaks", "detect", "--redact"]
    if pathlib.Path(".gitleaks.toml").is_file():
        cmd += ["--config", ".gitleaks.toml"]
    code, _ = run(cmd)
    return result("secrets", "pass" if code == 0 else "fail", "clean" if code == 0 else "leaks found")


def _npm_scripts(root):
    try:
        return json.loads((pathlib.Path(root) / PACKAGE_JSON)
                          .read_text(encoding="utf-8")).get("scripts", {})
    except (OSError, ValueError):
        return {}


def _npm_build_result(roots):
    for root in roots:
        if not (pathlib.Path(root) / "node_modules").is_dir():
            continue
        if root != "." and "typecheck" not in _npm_scripts(root):
            continue
        code, _ = run(["npm", "run", "typecheck"], cwd=root)
        return result("build", "pass" if code == 0 else "fail",
                      _root_label("npm typecheck", root))
    first = roots[0]
    hint = "run npm ci first" if first == "." else f"run npm ci in {first} first"
    return result("build", "skip", hint)


def check_build():
    if shutil.which("dotnet") and (list(pathlib.Path(".").glob(SLN_GLOB)) or list(pathlib.Path(".").glob(CSPROJ_GLOB))):
        code, _ = run(["dotnet", "build"])
        return result("build", "pass" if code == 0 else "fail", "dotnet build")
    roots = _node_app_roots()
    if roots:
        return _npm_build_result(roots)
    return result("build", "skip", "nothing to build")


def check_test():
    if shutil.which("dotnet") and (list(pathlib.Path(".").glob(SLN_GLOB)) or list(pathlib.Path(".").glob(CSPROJ_GLOB))):
        code, _ = run(["dotnet", "test"])
        return result("test", "pass" if code == 0 else "fail", "dotnet test")
    return result("test", "skip", "no test runner detected")


_MSG_SUBJECT_RE = re.compile(r"^(feat|fix|refactor|docs|test|chore|perf|build|ci|style|revert)(\([a-z0-9._/-]+\))?(!)?: (.+)$")
_MSG_EXEMPT_PREFIXES = ("Merge ", "Revert ", "fixup!", "squash!")


def _msg_lines(path):
    text = pathlib.Path(path).read_text(encoding="utf-8", errors="ignore")
    return [ln for ln in text.splitlines() if not ln.startswith("#")]


def _msg_subject_style_problems(subject, text):
    problems = []
    if len(subject) > 72:
        problems.append(f"subject is {len(subject)} chars (max 72)")
    if text.endswith("."):
        problems.append("subject ends with a period")
    if len(text) < 10:
        problems.append("subject too short to say what changed")
    return problems


def _msg_subject_problems(subject):
    m = _MSG_SUBJECT_RE.match(subject)
    if not m:
        return ["subject must start with a Conventional Commits type (feat:, fix:, refactor:, docs:, test:, chore:)"]
    return _msg_subject_style_problems(subject, m.group(4))


def _msg_body_problems(lines):
    long_lines = [ln for ln in lines[1:] if len(ln) > 100]
    if not long_lines:
        return []
    return [f"{len(long_lines)} body line(s) over 100 chars"]


def check_msg(args):
    """ST-GIT-02: Conventional Commits. Malformed = fail; style nits = detail."""
    path = args.msg_file
    if not path:
        return result("msg", "skip", "no commit message file")
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from safe_paths import resolve_under
    try:
        msg_path = resolve_under(path, pathlib.Path.cwd())
    except ValueError:
        return result("msg", "fail", "commit message file escapes the repository")
    if not msg_path.is_file():
        return result("msg", "skip", "no commit message file")
    lines = _msg_lines(str(msg_path))
    subject = lines[0].strip() if lines else ""
    if subject.startswith(_MSG_EXEMPT_PREFIXES):
        return result("msg", "pass", "merge/revert/fixup subject exempt")
    problems = _msg_subject_problems(subject) + _msg_body_problems(lines)
    if problems:
        return result("msg", "fail", "; ".join(problems))
    return result("msg", "pass", "conventional subject")



def check_codeql():
    """ST-SEC-16: CodeQL security scan. Manual/on-demand locally; CI runs it
    on PRs to UAT/Prod. Skips cleanly when the CodeQL CLI is not installed."""
    cli = shutil.which("codeql") or os.environ.get("CODEQL_CLI")
    if not cli:
        return result("codeql", "skip", "codeql CLI not installed (CI runs it on UAT/Prod PRs)")
    lang = os.environ.get("ZH_CODEQL_LANGUAGE")
    if not lang:
        if list(pathlib.Path(".").glob(SLN_GLOB)) or list(pathlib.Path(".").rglob(CSPROJ_GLOB)):
            lang = "csharp"
        else:
            lang = "python"
    db = pathlib.Path("artifacts/codeql-db")
    sarif = pathlib.Path("artifacts/codeql.sarif")
    db.parent.mkdir(parents=True, exist_ok=True)
    code, _ = run([cli, "database", "create", str(db), f"--language={lang}",
                   "--overwrite", "--build-mode=none"])
    if code != 0:
        return result("codeql", "fail", "database creation failed")
    suite = f"codeql/{lang}-queries:codeql-suites/{lang}-security-and-quality.qls"
    code, _ = run([cli, "database", "analyze", str(db), suite,
                   "--format=sarif-latest", f"--output={sarif}"])
    if code != 0 or not sarif.is_file():
        return result("codeql", "fail", "analysis failed")
    script = find_tool("codeql_report.py", "tools/codeql_report.py")
    if script:
        sys.path.insert(0, str(pathlib.Path(script).parent))
        import codeql_report
        summary = codeql_report.parse_sarif(sarif)
        errors = summary["by_level"].get("error", 0)
        return result("codeql", "fail" if errors else "pass",
                      codeql_report.summary_line(summary) + f" ({sarif})")
    return result("codeql", "pass", f"SARIF written ({sarif})")


def _skill_dirs(root):
    """Skill directories under root: root itself when it is a skill, else
    every immediate subdirectory carrying a SKILL.md."""
    root = pathlib.Path(root)
    if (root / "SKILL.md").is_file():
        return [root]
    if not root.is_dir():
        return []
    return sorted(d for d in root.iterdir() if (d / "SKILL.md").is_file())


def _skillspector_scan(cli, skill_dir, out_dir):
    """Run one static SkillSpector scan; return (exit code, result row).

    The JSON report is written under out_dir (the same folder the CI job
    feeds the reports build from), so a local `zh pdf`/reports run shows
    the same card CI publishes."""
    code, out = run([cli, "scan", str(skill_dir), "--no-llm",
                     "--fail-on-findings", "--fail-on-incomplete",
                     "--format", "json"])
    name = skill_dir.name
    if code not in (0, 1):
        return code, result("skillspector", "fail", f"{name}: scanner error (exit {code})")
    try:
        data = json.loads(out)
    except ValueError:
        return 2, result("skillspector", "fail", f"{name}: scanner returned no JSON report")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{name}.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf-8")
    risk = data.get("risk_assessment") or {}
    issues = len(data.get("issues") or [])
    detail = (f"{name}: {risk.get('recommendation', '?')} "
              f"score {risk.get('score', '?')}, {issues} issue(s)")
    return code, result("skillspector", "pass" if code == 0 else "fail", detail)


def cmd_skillspector(args):
    """NVIDIA SkillSpector scan of the shipped agent skills. Manual-only
    (never in a composite, like zh codeql): CI runs the same scan as a
    hard gate. Exit 2 when there is nothing to scan or the scanner is
    not installed; otherwise the scanner's verdict (0 clean, 1 findings)."""
    root = args.kind or "skills"
    skill_dirs = _skill_dirs(root)
    if not skill_dirs:
        note = f"no agent skills found under {root}/ (nothing to scan)"
        if args.json:
            print(json.dumps({"results": [result("skillspector", "skip", note)],
                              "verdict": "setup"}, indent=1))
        else:
            print(f"zh skillspector: {note}")
        return 2
    cli = shutil.which("skillspector") or os.environ.get("SKILLSPECTOR_CLI")
    if not cli:
        note = "skillspector CLI not installed (pip install skillspector)"
        if args.json:
            print(json.dumps({"results": [result("skillspector", "skip", note)],
                              "verdict": "setup"}, indent=1))
        else:
            print(f"zh skillspector: {note}")
        return 2
    out_dir = pathlib.Path("artifacts/reports-input/skillspector")
    rows = []
    worst = 0
    for skill_dir in skill_dirs:
        code, row = _skillspector_scan(cli, skill_dir, out_dir)
        rows.append(row)
        worst = max(worst, code)
    if worst == 2:
        emit(rows, args.json)
        return 2
    return emit(rows, args.json)


def cmd_pdf():
    """Manual PDF export of the build report (reportlab; on demand only)."""
    script = find_tool("report_pdf.py", "tools/report_pdf.py")
    builder = find_tool("build_reports_site.py", "tools/build_reports_site.py")
    if not script or not builder:
        print("zh pdf: report tools not found")
        return 2
    code, out = run([sys.executable, str(builder)])
    if code != 0:
        print(out[-500:])
        print("zh pdf: report build failed")
        return 1
    manifest = pathlib.Path("artifacts/reports-input/manifest.json")
    if not manifest.is_file():
        print("zh pdf: manifest not produced")
        return 1
    security = pathlib.Path("artifacts/reports-input/security.md")
    cmd = [sys.executable, str(script), "--manifest", str(manifest),
           "--out", "artifacts/build-report.pdf"]
    if security.is_file():
        cmd += ["--security-md", str(security)]
    code, out = run(cmd)
    print(out.strip())
    return code


GRANULAR = {
    "tags": check_tags,
    "chars": check_chars,
    "ci": check_ci,
    "health": check_health,
    "drift": check_drift,
    "metrics": lambda a: check_script("metrics", ["mine_sonar_metrics.py", "sonar_metrics.py", "metrics-loop/mine_sonar_metrics.py"]),
    "format": check_format,
    "lint": check_lint,
    "secrets": check_secrets,
    "build": lambda a: check_build(),
    "test": lambda a: check_test(),
    "msg": check_msg,
    "codeql": lambda a: check_codeql(),
}

COMPOSITES = {
    "check": ["tags", "chars", "ci", "health", "format", "lint", "secrets", "drift"],
    "pr": ["tags", "chars", "ci", "health", "format", "lint", "secrets", "drift", "build", "test"],
    "release": ["tags", "chars", "ci", "health", "format", "lint", "secrets", "drift", "build", "test", "metrics"],
}


def emit(results, as_json):
    first_run = not find_guide()
    if as_json:
        payload = {"results": results,
                   "verdict": "fail" if any(r["status"] == "fail" for r in results) else "pass"}
        if first_run:
            payload["hint"] = "no project guide found - run zh adopt first"
        print(json.dumps(payload, indent=1))
    else:
        if first_run:
            print("First run: no project guide found - run zh adopt "
                  "app|library|frontend, then zh doctor.")
        for r in results:
            mark = {"pass": "PASS", "fail": "FAIL", "skip": "SKIP"}[r["status"]]
            print(f"{mark:4} {r['check']:8} {r['detail']}")
        failed = [r["check"] for r in results if r["status"] == "fail"]
        print("FAILED: " + ", ".join(failed) if failed else "All checks passed.")
    return 1 if any(r["status"] == "fail" for r in results) else 0


def pack_source():
    """Locate the pack folders: staging layout or Documentations repo layout."""
    for root in [HERE / "packs", HERE.parent, HERE.parent / "packs", HERE.parent / "style-guide", pathlib.Path.cwd() / "style-guide"]:
        if (root / "editorconfig-pack").is_dir():
            return root
    return None


_ADOPT_TOOL_SOURCES = [
    (VALIDATE_GUIDE_TAGS_PY, [BYPASS_TAG_VALIDATOR_SCRIPT, "tools/validate_guide_tags.py", "../tools/validate_guide_tags.py"]),
    (CHECK_PACKAGE_HEALTH_PY, [HEALTH_GATE_CHECKER_SCRIPT, "tools/check_package_health.py", "../tools/check_package_health.py"]),
    (CHECK_CHARACTERS_PY, [HUMAN_CHARACTERS_SCRIPT, "tools/check_characters.py", "../tools/check_characters.py"]),
    (CHECK_CI_CONFIG_PY, [CI_CONFIG_CHECK_SCRIPT, "tools/check_ci_config.py", "../tools/check_ci_config.py"]),
    ("GENERALIZED_STYLE_GUIDE.md", ["generalized-style-guide/STYLE_GUIDE.md", "../docs/style-guide.md", "../guide/STYLE_GUIDE.md"]),
]

_AI_PACK_FILES = [
    ("claude-code/settings.json", ".claude/settings.json"),
    ("codex/hooks.json", ".codex/hooks.json"),
    ("cursor/slopthreshold.mdc", ".cursor/rules/slopthreshold.mdc"),
]


def _adopt_copy(copied, target, src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    copied.append(str(dst.relative_to(target)))


def _adopt_editorconfig(source, target, kind, copied):
    if kind not in ("app", "library"):
        return
    pack = source / "editorconfig-pack"
    for f in pack.rglob("*"):
        if f.is_file():
            _adopt_copy(copied, target, f, target / f.relative_to(pack))


def _adopt_frontend(source, target, kind, copied):
    if kind not in ("app", "frontend"):
        return
    for f in (source / "frontend-lint-pack").iterdir():
        if f.is_file():
            _adopt_copy(copied, target, f, target / f.name)


def _adopt_starter(source, target, kind, copied):
    starter = source / "project-guide-starters" / f"{kind}-STYLE_GUIDE.md"
    if starter.is_file():
        _adopt_copy(copied, target, starter, target / "docs" / STYLE_GUIDE_MD)


def _adopt_tool(source, target, copied, name, candidates):
    for rel in candidates:
        src = source / rel
        if src.is_file():
            _adopt_copy(copied, target, src, target / "tools" / name)
            return


def _adopt_tools(source, target, copied):
    for name, candidates in _ADOPT_TOOL_SOURCES:
        _adopt_tool(source, target, copied, name, candidates)
    _adopt_copy(copied, target, HERE / "zh.py", target / "tools" / "zh.py")


def _adopt_hooks(source, target, copied):
    hooks_dir = source / "three-layer-wiring" / ".githooks"
    if not hooks_dir.is_dir():
        return
    for hook in sorted(hooks_dir.iterdir()):
        if hook.is_file():
            _adopt_copy(copied, target, hook, target / ".githooks" / hook.name)


def _adopt_scripts(source, target, copied):
    scripts_dir = source / "three-layer-wiring" / "scripts"
    if not scripts_dir.is_dir():
        return
    for script in sorted(scripts_dir.iterdir()):
        if script.is_file():
            _adopt_copy(copied, target, script, target / "scripts" / script.name)


def _zh_version():
    """The slopthreshold version to pin: installed package, else repo VERSION."""
    if importlib.util.find_spec("slopthreshold") is not None:
        from slopthreshold import __version__
        return __version__
    for candidate in [HERE.parent / "VERSION", HERE.parent.parent / "VERSION"]:
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8").strip()
    return None


def _adopt_pip(target, copied):
    """Pip model: pin the tools instead of copying them into tools/."""
    version = _zh_version()
    pin = f"slopthreshold=={version}" if version else "slopthreshold  # pin me: version unknown at adopt time"
    req = target / "requirements-tools.txt"
    req.write_text(pin + "\n", encoding="utf-8")
    copied.append(str(req.relative_to(target)))
    gitignore = target / ".gitignore"
    existing = gitignore.read_text(encoding="utf-8") if gitignore.is_file() else ""
    if ".venv-tools/" not in existing:
        with gitignore.open("a", encoding="utf-8") as f:
            if existing and not existing.endswith("\n"):
                f.write("\n")
            f.write(".venv-tools/\n")
        copied.append(".gitignore (.venv-tools/)")


def _print_adopted(kind, copied):
    print(f"Adopted {kind} pack: {len(copied)} files")
    for c in copied:
        print(f"  {c}")


def _adopt_ai_file(ai_pack, target, copied, src, dst):
    s = ai_pack / src
    d = target / dst
    if s.is_file() and not d.exists():
        _adopt_copy(copied, target, s, d)


def _adopt_ai_pack(target, copied):
    root = pack_source()
    if not root:
        return
    ai_pack = root / "ai-hooks-pack"
    for src, dst in _AI_PACK_FILES:
        _adopt_ai_file(ai_pack, target, copied, src, dst)


def adopt(args):
    source = pack_source()
    if not source:
        print("zh adopt: pack source not found (run from the staging tree or a repo with style-guide/)")
        return 2
    target = pathlib.Path.cwd()
    kind = args.kind
    copied = []
    _adopt_editorconfig(source, target, kind, copied)
    _adopt_frontend(source, target, kind, copied)
    _adopt_starter(source, target, kind, copied)
    pip_mode = getattr(args, "pip", False)
    if pip_mode:
        _adopt_pip(target, copied)
    else:
        _adopt_tools(source, target, copied)
    _adopt_hooks(source, target, copied)
    _adopt_scripts(source, target, copied)
    _print_adopted(kind, copied)
    _adopt_ai_pack(target, copied)
    if pip_mode:
        print("Next: bash scripts/install-tools.sh && git config core.hooksPath .githooks && scripts/zh.sh doctor")
    else:
        print("Next: git config core.hooksPath .githooks && python3 tools/zh.py doctor")
    return 0


RULE_CONTEXT = {
    ".cs": "ST-PAT-09/10/11 one responsibility, size caps; ST-FMT-13 ASCII only; ST-SEC-01 no secrets",
    ".ts": "ST-FE-TS-10 size caps; ST-FMT-13 ASCII only; OnPush + signals per guide frontend section",
    ".tsx": "ST-FE-TS-10 size caps; ST-FMT-13 ASCII only",
    ".yml": "ST-SEC-15 vars/secrets only; ST-CI-01 SHA-pinned actions; ST-CI-02 least-privilege permissions",
    ".yaml": "ST-SEC-15 vars/secrets only; ST-CI-01 SHA-pinned actions; ST-CI-02 least-privilege permissions",
    ".props": "ST-DEP-02/03 package health gate; ST-DEP-04 pin evidence comments",
    ".json": "ST-DEP-02/03 package health gate for dependency files; ST-FMT-13 ASCII only",
    ".md": "ST-FMT-14 no invisible characters; guide tags need OVERRIDE/BYPASS discipline",
}


def _explicit_hook_files(args):
    candidates = [getattr(args, "kind", None), getattr(args, "msg_file", None), *(args.hook_files or [])]
    return [a for a in candidates if a]


def _append_str_path(paths, value):
    if isinstance(value, str):
        paths.append(value)


def _payload_edits(ti):
    edits = ti.get("edits", [])
    return edits if isinstance(edits, list) else []


def _append_edit_path(paths, edit):
    if not isinstance(edit, dict):
        return
    _append_str_path(paths, edit.get("file_path"))


def _tool_input_paths(ti):
    paths = []
    for key in ("file_path", "path"):
        _append_str_path(paths, ti.get(key))
    for edit in _payload_edits(ti):
        _append_edit_path(paths, edit)
    return paths


def _payload_paths(payload):
    if not isinstance(payload, dict):
        return []
    ti = payload.get("tool_input", {})
    return _tool_input_paths(ti) if isinstance(ti, dict) else []


def _stdin_hook_files():
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        return []
    return _payload_paths(payload)


def hook_files(args):
    """Edited files: explicit args, else Claude Code hook JSON on stdin."""
    files = _explicit_hook_files(args)
    if files:
        return files
    if sys.stdin.isatty():
        return []
    return _stdin_hook_files()


def _hook_existing_files(args):
    return [f for f in hook_files(args) if pathlib.Path(f).is_file()]


def _append_context_line(seen, f):
    ctx = RULE_CONTEXT.get(pathlib.Path(f).suffix.lower())
    if ctx and ctx not in seen:
        seen.append(ctx)


def _hook_print_context(files):
    seen = []
    for f in files:
        _append_context_line(seen, f)
    for line in seen:
        print(f"SlopThreshold rules for this edit: {line}")


def _append_finding(findings, finding):
    if finding is not None:
        findings.append(finding)


def _chars_allow_args():
    return [a for g in ZH_CONFIG.get("chars_allow", []) for a in ("--allow", g)]


def _chars_language_args():
    return [a for code in ZH_CONFIG.get("languages", []) for a in ("--language", str(code))]


def _hook_chars_finding(files):
    script = find_tool(CHECK_CHARACTERS_PY, HUMAN_CHARACTERS_SCRIPT)
    if not script:
        return None
    # Edit-time guard: WARN buckets (language inline in code) also stop
    # the edit, so the agent hears about them while it can still fix them.
    code, out = run([sys.executable, str(script), "--strict", *files,
                     *_chars_allow_args(), *_chars_language_args()])
    if code == 0:
        return None
    return "ST-FMT-13/14/15 human characters:\n" + out


def _hook_guide_finding(script, guide):
    code, out = run([sys.executable, str(script), guide, "--strict"])
    if code == 0:
        return None
    return f"guide tags in {guide}:\n" + out


def _hook_guide_findings(files):
    guides = [f for f in files if f.endswith(STYLE_GUIDE_MD)]
    if not guides:
        return []
    script = find_tool(VALIDATE_GUIDE_TAGS_PY, BYPASS_TAG_VALIDATOR_SCRIPT)
    if not script:
        return []
    findings = []
    for g in guides:
        _append_finding(findings, _hook_guide_finding(script, g))
    return findings


def _hook_workflow_findings(files):
    workflows = [f for f in files if ".github/workflows/" in f.replace("\\", "/")]
    if not workflows:
        return []
    script = find_tool(CHECK_CI_CONFIG_PY, CI_CONFIG_CHECK_SCRIPT)
    if not script:
        return []
    code, out = run([sys.executable, str(script), *workflows])
    if code == 0:
        return []
    return ["ST-SEC-15/ST-CI CI config:\n" + out]


def _hook_pkg_finding(script, pf):
    flag = "--props" if pf.endswith(".props") else "--package-json"
    code, out = run([sys.executable, str(script), flag, pf])
    if code == 0:
        return None
    return f"ST-DEP package health ({pf}):\n" + out


def _hook_pkg_findings(files):
    pkg_files = [f for f in files if pathlib.Path(f).name in (DIRECTORY_PACKAGES_PROPS, PACKAGE_JSON)]
    if not pkg_files:
        return []
    script = find_tool(CHECK_PACKAGE_HEALTH_PY, HEALTH_GATE_CHECKER_SCRIPT)
    if not script:
        return []
    findings = []
    for pf in pkg_files:
        _append_finding(findings, _hook_pkg_finding(script, pf))
    return findings


def _nearest_project(f):
    d = pathlib.Path(f).resolve().parent
    while d != d.parent:
        hits = list(d.glob(CSPROJ_GLOB)) + list(d.glob("*.sln"))
        if hits:
            return str(hits[0])
        d = d.parent
    return None


def _hook_format_finding(cs_files):
    scoped = [f for f in cs_files if _nearest_project(f)]
    if not scoped:
        return None
    code, out = run(["dotnet", "format", "--verify-no-changes", "--include", *scoped])
    if code == 0:
        return None
    return "format (dotnet format):\n" + out[-2000:]


def _add_build_project(projects, f):
    project = _nearest_project(f)
    if project and project.endswith(".csproj"):
        projects.add(project)


def _hook_build_finding(proj):
    code, out = run(["dotnet", "build", proj, "--nologo", "-v", "q"])
    if code == 0:
        return None
    return f"build/analyzers ({proj}):\n" + out[-3000:]


def _hook_build_findings(cs_files):
    if os.environ.get("ZH_HOOK_BUILD") != "1":
        return []
    projects = set()
    for f in cs_files:
        _add_build_project(projects, f)
    findings = []
    for proj in sorted(projects):
        _append_finding(findings, _hook_build_finding(proj))
    return findings


def _hook_cs_findings(files):
    cs_files = [f for f in files if f.endswith(".cs")]
    if not cs_files:
        return []
    if not shutil.which("dotnet"):
        return []
    findings = []
    _append_finding(findings, _hook_format_finding(cs_files))
    findings += _hook_build_findings(cs_files)
    return findings


def _hook_ruff_findings(files):
    py_files = [f for f in files if f.endswith(".py")]
    if not py_files or not _module_available("ruff"):
        return []
    code, out = run([sys.executable, "-m", "ruff", "check", *py_files])
    if code == 0:
        return []
    return [line for line in out.splitlines() if line.strip()][:20]


def _collect_hook_findings(files):
    findings = []
    _append_finding(findings, _hook_chars_finding(files))
    findings += _hook_guide_findings(files)
    findings += _hook_workflow_findings(files)
    findings += _hook_pkg_findings(files)
    findings += _hook_cs_findings(files)
    findings += _hook_ruff_findings(files)
    return findings


def _report_hook_findings(findings):
    print("SlopThreshold hook: fix these findings before continuing.", file=sys.stderr)
    for f in findings:
        print(f, file=sys.stderr)


def hook(args):
    """AI-agent edit hook (Claude Code PostToolUse / Codex / Cursor).

    Routes deterministic checks by edited file type and reports rule-tagged
    findings on stderr. Exit 2 = findings the agent must fix now (Claude Code
    feeds stderr back to the model); exit 0 = clean. --context prints the
    guide rules that apply to the edited file types (soft enforcement).
    """
    files = _hook_existing_files(args)
    if args.context:
        _hook_print_context(files)
        return 0
    if not files:
        return 0
    findings = _collect_hook_findings(files)
    if not findings:
        return 0
    _report_hook_findings(findings)
    return 2


def doctor(args):
    rows = []
    for tool in ["dotnet", "node", "npx", "gitleaks", "actionlint", "hadolint", "python3", "skillspector"]:
        path = shutil.which(tool)
        if not path:
            rows.append(result(tool, "skip", "not installed"))
            continue
        code, out = run([path, "--version"])
        version = out.splitlines()[0][:40] if out else ""
        if code == 0:
            rows.append(result(tool, "pass", version or path))
        else:
            rows.append(result(tool, "skip", f"found at {path} but --version failed"))
    rows.append(result("guide", "pass" if find_guide() else "skip", find_guide() or "no project guide"))
    rows.append(result("validator", "pass" if find_tool(VALIDATE_GUIDE_TAGS_PY, BYPASS_TAG_VALIDATOR_SCRIPT) else "skip", ""))
    rows.append(result("health", "pass" if find_tool(CHECK_PACKAGE_HEALTH_PY, HEALTH_GATE_CHECKER_SCRIPT) else "skip", ""))
    hook = pathlib.Path(".githooks/pre-commit").is_file()
    rows.append(result("hook", "pass" if hook else "skip", "installed" if hook else "run zh adopt"))
    rows.append(_doctor_pin_row())
    return emit(rows, args.json)


def _doctor_pin_row():
    """Pip model: report the requirements-tools.txt pin vs the installed zh."""
    req = pathlib.Path("requirements-tools.txt")
    if not req.is_file():
        return result("pin", "skip", "vendored tools (no requirements-tools.txt)")
    pin = ""
    for line in req.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("slopthreshold=="):
            pin = line.split("==", 1)[1].strip()
    installed = _zh_version() or "unknown"
    if pin and pin == installed:
        return result("pin", "pass", f"slopthreshold=={pin}")
    return result("pin", "skip", f"pinned {pin or 'unpinned'}, installed {installed} - run scripts/install-tools.sh")


class _HookArgs:
    pass


def _hook_args_from_argv(argv):
    # hook parses its own args (files are positionals)
    a = _HookArgs()
    a.context = "--context" in argv
    a.hook_files = [x for x in argv[1:] if not x.startswith("-")]
    a.kind = None
    a.msg_file = None
    return a


def _build_parser():
    ap = argparse.ArgumentParser(prog="zh", description="House enforcement commands.")
    ap.add_argument("command", choices=[*GRANULAR, *COMPOSITES, "adopt", "doctor", "hook", "pdf", "skillspector"])
    ap.add_argument("kind", nargs="?", help="adopt kind (app|library|frontend), msg file path, or skills root (skillspector)")
    ap.add_argument("--guide", help="project guide path (tags)")
    ap.add_argument("msg_file", nargs="?", help="commit message file (msg)")
    ap.add_argument("--staged", action="store_true", help="scope file checks to staged files")
    ap.add_argument("--fix", action="store_true", help="format: apply fixes instead of verifying")
    ap.add_argument("--json", action="store_true", help="structured summary")
    ap.add_argument("--only", help="comma-separated subset for composites")
    ap.add_argument("--skip", help="comma-separated checks to skip in composites")
    ap.add_argument("--context", action="store_true", help="hook: print applicable guide rules instead of checking")
    ap.add_argument("--pip", action="store_true", help="adopt: pin slopthreshold in requirements-tools.txt instead of copying tools/")
    ap.add_argument("hook_files", nargs="*", help="hook: edited files (default: hook JSON on stdin)")
    return ap


def _run_msg(args):
    args.msg_file = args.kind
    return emit([check_msg(args)], args.json)


def _run_adopt(args):
    if args.kind not in ("app", "library", "frontend"):
        args.kind = "app"
    return adopt(args)


def _composite_names(args):
    names = COMPOSITES[args.command]
    if args.only:
        names = [n for n in names if n in args.only.split(",")]
    if args.skip:
        names = [n for n in names if n not in args.skip.split(",")]
    return names


def _dispatch(args):
    if args.command == "pdf":
        return cmd_pdf()
    if args.command == "skillspector":
        return cmd_skillspector(args)
    if args.command == "hook":
        return hook(args)
    if args.command == "msg":
        return _run_msg(args)
    if args.command == "adopt":
        return _run_adopt(args)
    if args.command == "doctor":
        return doctor(args)
    if args.command in GRANULAR:
        return emit([GRANULAR[args.command](args)], args.json)
    names = _composite_names(args)
    return emit([GRANULAR[n](args) for n in names], args.json)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "hook":
        return hook(_hook_args_from_argv(argv))
    args = _build_parser().parse_args(argv)
    return _dispatch(args)


if __name__ == "__main__":
    raise SystemExit(main())
