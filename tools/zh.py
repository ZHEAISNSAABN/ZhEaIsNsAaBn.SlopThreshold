#!/usr/bin/env python3
"""zh - the SlopThreshold command line: one entry point for the house enforcement tools.

Granular commands (one concern each; CI runs these in parallel jobs):
  zh tags        validate style-guide OVERRIDE/BYPASS tags
  zh chars       human-characters check (SG-FMT-13/14/15)
  zh ci          CI config check (SG-SEC-15: no inline keys/hosts/tokens)
  zh health      grade package pins against the SG-DEP health gate
  zh drift       Sonar profile vs editorconfig severity drift
  zh metrics     Sonar repeat-mining report
  zh format      formatting verify (dotnet format / prettier)
  zh lint        eslint / stylelint / hadolint / actionlint
  zh secrets     gitleaks scan
  zh build       build what the repo contains
  zh test        run the repo's tests

Composite commands (one per moment; humans and hooks run these):
  zh check       tags + health + format + lint + secrets (+ drift)
  zh pr          check + build + test (local mirror of CI)
  zh release     pr + health evidence refresh + metrics
  zh adopt       install packs, starter guide, tools and hook into a repo
  zh doctor      tool availability, pins and repo wiring status

Every command is a thin wrapper: the real work stays in the existing
scripts and binaries, so granular and composite runs can never disagree.
Exit code: 0 pass, 1 a check failed, 2 usage/setup problem.
--json prints one structured summary (for CI and AI review layers).
--staged scopes file-based checks to staged files (pre-commit use).
"""
import argparse
import json
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent


def find_tool(*relative_candidates):
    """Locate a house script: beside zh.py, in tools/, or in the staging layout."""
    roots = [HERE, HERE / "tools", pathlib.Path.cwd() / "tools", HERE.parent]
    for root in roots:
        for rel in relative_candidates:
            candidate = root / rel
            if candidate.is_file():
                return candidate
    return None


def run(cmd, cwd=None):
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def staged_files():
    code, out = run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"])
    return out.splitlines() if code == 0 else []


def find_guide():
    for candidate in ["docs/STYLE_GUIDE.md", "STYLE_GUIDE.md"]:
        if pathlib.Path(candidate).is_file():
            return candidate
    return None


def result(name, status, detail=""):
    return {"check": name, "status": status, "detail": detail}


def check_tags(args):
    script = find_tool("validate_guide_tags.py", "bypass-tag-validator/validate_guide_tags.py")
    guide = args.guide or find_guide()
    if not script:
        return result("tags", "skip", "validator not found")
    if not guide:
        return result("tags", "skip", "no project guide found")
    code, out = run([sys.executable, str(script), guide, "--strict"])
    return result("tags", "pass" if code == 0 else "fail", out.splitlines()[-1] if out else "")


def check_health(args):
    script = find_tool("check_package_health.py", "health-gate-checker/check_package_health.py")
    if not script:
        return result("health", "skip", "health checker not found")
    targets = []
    staged = staged_files() if args.staged else []
    if pathlib.Path("Directory.Packages.props").is_file() and (not args.staged or "Directory.Packages.props" in staged):
        targets.append(["--props", "Directory.Packages.props"])
    if pathlib.Path("package.json").is_file() and (not args.staged or "package.json" in staged):
        targets.append(["--npm", "package.json"])
    if args.staged and not targets:
        return result("health", "skip", "pins unchanged")
    if not targets:
        return result("health", "skip", "no Directory.Packages.props or package.json")
    worst = "pass"
    details = []
    for target in targets:
        code, out = run([sys.executable, str(script), *target])
        if code != 0:
            worst = "fail"
        flagged = [ln for ln in out.splitlines() if ln.startswith(("FAIL", "WARN"))]
        details.append(flagged[0] if flagged else (out.splitlines()[0] if out else ""))
    return result("health", worst, "; ".join(details))


def check_script(name, candidates, extra=None):
    script = find_tool(*candidates)
    if not script:
        return result(name, "skip", f"{name} tool not installed yet")
    code, out = run([sys.executable, str(script), *(extra or [])])
    return result(name, "pass" if code == 0 else "fail", out.splitlines()[-1] if out else "")


def check_chars(args):
    """SG-FMT-13/14/15: human characters only (staged files in pre-commit)."""
    script = find_tool("check_characters.py", "human-characters/check_characters.py")
    if not script:
        return result("chars", "skip", "chars tool not installed yet")
    targets = staged_files() if args.staged else ["."]
    if args.staged and not targets:
        return result("chars", "skip", "nothing staged")
    code, out = run([sys.executable, str(script), *targets])
    detail = out.splitlines()[-1] if out else ""
    if code != 0 and out:
        detail = out.splitlines()[0] + f" (+{len(out.splitlines()) - 2} more)"
    return result("chars", "pass" if code == 0 else "fail", detail)


def check_format(args):
    ran = []
    if shutil.which("dotnet") and list(pathlib.Path(".").glob("*.sln*")) + list(pathlib.Path(".").glob("*.csproj")):
        cmd = ["dotnet", "format", "--verify-no-changes"] if not args.fix else ["dotnet", "format"]
        if args.staged:
            cs = [f for f in staged_files() if f.endswith(".cs")]
            if cs:
                cmd += ["--include", *cs]
        code, _ = run(cmd)
        ran.append(("dotnet-format", code))
    if shutil.which("npx") and pathlib.Path(".prettierrc.json").is_file() and pathlib.Path("node_modules").is_dir():
        cmd = ["npx", "prettier", "--write" if args.fix else "--check", "src/**/*.{ts,html,scss,json}"]
        code, _ = run(cmd)
        ran.append(("prettier", code))
    if not ran:
        return result("format", "skip", "no formatters apply")
    failed = [n for n, c in ran if c != 0]
    return result("format", "fail" if failed else "pass", ", ".join(failed) if failed else "clean")


def check_lint(args):
    ran = []
    staged = staged_files() if args.staged else []
    if shutil.which("npx") and list(pathlib.Path(".").glob("eslint.config.*")) and pathlib.Path("node_modules").is_dir():
        files = [f for f in staged if f.endswith((".ts", ".html"))] if args.staged else ["."]
        if files:
            code, _ = run(["npx", "eslint", "--max-warnings=0", *files])
            ran.append(("eslint", code))
    if shutil.which("npx") and list(pathlib.Path(".").glob(".stylelintrc*")) and pathlib.Path("node_modules").is_dir():
        files = [f for f in staged if f.endswith((".scss", ".css"))] if args.staged else ["src/**/*.scss"]
        if files:
            code, _ = run(["npx", "stylelint", *files])
            ran.append(("stylelint", code))
    if shutil.which("actionlint") and pathlib.Path(".github/workflows").is_dir():
        code, _ = run(["actionlint"])
        ran.append(("actionlint", code))
    if shutil.which("hadolint"):
        dockerfiles = [str(p) for p in pathlib.Path(".").rglob("Dockerfile*") if "node_modules" not in str(p)]
        if dockerfiles:
            code, _ = run(["hadolint", "--config", ".hadolint.yaml", *dockerfiles])
            ran.append(("hadolint", code))
    if not ran:
        hint = "run npm ci first" if pathlib.Path("package.json").is_file() and not pathlib.Path("node_modules").is_dir() else "no linters apply"
        return result("lint", "skip", hint)
    failed = [n for n, c in ran if c != 0]
    return result("lint", "fail" if failed else "pass", ", ".join(failed) if failed else "clean")


def check_secrets(args):
    if not shutil.which("gitleaks"):
        return result("secrets", "skip", "gitleaks not installed (CI enforces)")
    cmd = ["gitleaks", "protect", "--staged", "--redact"] if args.staged else ["gitleaks", "detect", "--redact"]
    if pathlib.Path(".gitleaks.toml").is_file():
        cmd += ["--config", ".gitleaks.toml"]
    code, _ = run(cmd)
    return result("secrets", "pass" if code == 0 else "fail", "clean" if code == 0 else "leaks found")


def check_build(args):
    if shutil.which("dotnet") and (list(pathlib.Path(".").glob("*.sln*")) or list(pathlib.Path(".").glob("*.csproj"))):
        code, _ = run(["dotnet", "build"])
        return result("build", "pass" if code == 0 else "fail", "dotnet build")
    if pathlib.Path("package.json").is_file():
        if not pathlib.Path("node_modules").is_dir():
            return result("build", "skip", "run npm ci first")
        code, _ = run(["npm", "run", "typecheck"])
        return result("build", "pass" if code == 0 else "fail", "npm typecheck")
    return result("build", "skip", "nothing to build")


def check_test(args):
    if shutil.which("dotnet") and (list(pathlib.Path(".").glob("*.sln*")) or list(pathlib.Path(".").glob("*.csproj"))):
        code, _ = run(["dotnet", "test"])
        return result("test", "pass" if code == 0 else "fail", "dotnet test")
    return result("test", "skip", "no test runner detected")


def check_msg(args):
    """SG-GIT-02: Conventional Commits. Malformed = fail; style nits = detail."""
    import re as _re
    path = args.msg_file
    if not path or not pathlib.Path(path).is_file():
        return result("msg", "skip", "no commit message file")
    lines = [ln for ln in pathlib.Path(path).read_text(encoding="utf-8", errors="ignore").splitlines() if not ln.startswith("#")]
    subject = lines[0].strip() if lines else ""
    if subject.startswith(("Merge ", "Revert ", "fixup!", "squash!")):
        return result("msg", "pass", "merge/revert/fixup subject exempt")
    problems = []
    m = _re.match(r"^(feat|fix|refactor|docs|test|chore|perf|build|ci|style|revert)(\([a-z0-9._/-]+\))?(!)?: (.+)$", subject)
    if not m:
        problems.append("subject must start with a Conventional Commits type (feat:, fix:, refactor:, docs:, test:, chore:)")
    else:
        text = m.group(4)
        if len(subject) > 72:
            problems.append(f"subject is {len(subject)} chars (max 72)")
        if text.endswith("."):
            problems.append("subject ends with a period")
        if len(text) < 10:
            problems.append("subject too short to say what changed")
    long_lines = [ln for ln in lines[1:] if len(ln) > 100]
    if long_lines:
        problems.append(f"{len(long_lines)} body line(s) over 100 chars")
    if problems:
        return result("msg", "fail", "; ".join(problems))
    return result("msg", "pass", "conventional subject")


GRANULAR = {
    "tags": check_tags,
    "chars": check_chars,
    "ci": lambda a: check_script("ci", ["check_ci_config.py", "ci-config-check/check_ci_config.py"]),
    "health": check_health,
    "drift": lambda a: check_script("drift", ["check_sonar_drift.py", "sonar-drift-check/check_sonar_drift.py"]),
    "metrics": lambda a: check_script("metrics", ["mine_sonar_metrics.py", "sonar_metrics.py", "metrics-loop/mine_sonar_metrics.py"]),
    "format": check_format,
    "lint": check_lint,
    "secrets": check_secrets,
    "build": check_build,
    "test": check_test,
    "msg": check_msg,
}

COMPOSITES = {
    "check": ["tags", "chars", "ci", "health", "format", "lint", "secrets", "drift"],
    "pr": ["tags", "chars", "ci", "health", "format", "lint", "secrets", "drift", "build", "test"],
    "release": ["tags", "chars", "ci", "health", "format", "lint", "secrets", "drift", "build", "test", "metrics"],
}


def emit(results, as_json):
    if as_json:
        print(json.dumps({"results": results,
                          "verdict": "fail" if any(r["status"] == "fail" for r in results) else "pass"}, indent=1))
    else:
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


def adopt(args):
    source = pack_source()
    if not source:
        print("zh adopt: pack source not found (run from the staging tree or a repo with style-guide/)")
        return 2
    target = pathlib.Path.cwd()
    kind = args.kind
    copied = []
    def copy(src, dst):
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied.append(str(dst.relative_to(target)))
    if kind in ("app", "library"):
        for f in (source / "editorconfig-pack").rglob("*"):
            if f.is_file():
                copy(f, target / f.relative_to(source / "editorconfig-pack"))
    if kind in ("app", "frontend"):
        for f in (source / "frontend-lint-pack").iterdir():
            if f.is_file():
                copy(f, target / f.name)
    starter = source / "project-guide-starters" / f"{kind}-STYLE_GUIDE.md"
    if starter.is_file():
        copy(starter, target / "docs" / "STYLE_GUIDE.md")
    tools = target / "tools"
    tool_sources = [
        ("validate_guide_tags.py", ["bypass-tag-validator/validate_guide_tags.py", "tools/validate_guide_tags.py", "../tools/validate_guide_tags.py"]),
        ("check_package_health.py", ["health-gate-checker/check_package_health.py", "tools/check_package_health.py", "../tools/check_package_health.py"]),
        ("check_characters.py", ["human-characters/check_characters.py", "tools/check_characters.py", "../tools/check_characters.py"]),
        ("check_ci_config.py", ["ci-config-check/check_ci_config.py", "tools/check_ci_config.py", "../tools/check_ci_config.py"]),
        ("GENERALIZED_STYLE_GUIDE.md", ["generalized-style-guide/STYLE_GUIDE.md", "../docs/style-guide.md", "../guide/STYLE_GUIDE.md"]),
    ]
    for name, candidates in tool_sources:
        for rel in candidates:
            src = source / rel
            if src.is_file():
                copy(src, tools / name)
                break
    copy(HERE / "zh.py", tools / "zh.py")
    hooks_dir = source / "three-layer-wiring" / ".githooks"
    if hooks_dir.is_dir():
        for hook in sorted(hooks_dir.iterdir()):
            if hook.is_file():
                copy(hook, target / ".githooks" / hook.name)
    print(f"Adopted {kind} pack: {len(copied)} files")
    for c in copied:
        print(f"  {c}")
    print("Next: git config core.hooksPath .githooks && python3 tools/zh.py doctor")
    return 0


def doctor(args):
    rows = []
    for tool in ["dotnet", "node", "npx", "gitleaks", "actionlint", "hadolint", "python3"]:
        path = shutil.which(tool)
        version = ""
        if path:
            code, out = run([tool, "--version"])
            version = out.splitlines()[0][:40] if out else ""
        rows.append(result(tool, "pass" if path else "skip", version or "not installed"))
    rows.append(result("guide", "pass" if find_guide() else "skip", find_guide() or "no project guide"))
    rows.append(result("validator", "pass" if find_tool("validate_guide_tags.py", "bypass-tag-validator/validate_guide_tags.py") else "skip", ""))
    rows.append(result("health", "pass" if find_tool("check_package_health.py", "health-gate-checker/check_package_health.py") else "skip", ""))
    hook = pathlib.Path(".githooks/pre-commit").is_file()
    rows.append(result("hook", "pass" if hook else "skip", "installed" if hook else "run zh adopt"))
    return emit(rows, args.json)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="zh", description="House enforcement commands.")
    ap.add_argument("command", choices=[*GRANULAR, *COMPOSITES, "adopt", "doctor"])
    ap.add_argument("kind", nargs="?", help="adopt kind (app|library|frontend) or msg file path")
    ap.add_argument("--guide", help="project guide path (tags)")
    ap.add_argument("msg_file", nargs="?", help="commit message file (msg)")
    ap.add_argument("--staged", action="store_true", help="scope file checks to staged files")
    ap.add_argument("--fix", action="store_true", help="format: apply fixes instead of verifying")
    ap.add_argument("--json", action="store_true", help="structured summary")
    ap.add_argument("--only", help="comma-separated subset for composites")
    ap.add_argument("--skip", help="comma-separated checks to skip in composites")
    args = ap.parse_args(argv)

    if args.command == "msg":
        args.msg_file = args.kind
        return emit([check_msg(args)], args.json)
    if args.command == "adopt":
        if args.kind not in ("app", "library", "frontend"):
            args.kind = "app"
        return adopt(args)
    if args.command == "doctor":
        return doctor(args)
    if args.command in GRANULAR:
        return emit([GRANULAR[args.command](args)], args.json)
    names = COMPOSITES[args.command]
    if args.only:
        names = [n for n in names if n in args.only.split(",")]
    if args.skip:
        names = [n for n in names if n not in args.skip.split(",")]
    return emit([GRANULAR[n](args) for n in names], args.json)


if __name__ == "__main__":
    raise SystemExit(main())
