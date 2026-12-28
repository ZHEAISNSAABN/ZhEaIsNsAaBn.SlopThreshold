"""Enforcement points must enforce, not only the checks behind them.

Each class pins one gap found by the 2026-12-28 audit, end to end where
the gap was end to end: a real adopt, real git hooks and a real push."""

import ast
import contextlib
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import check_git_hygiene
import zh

TOOLS = pathlib.Path(__file__).resolve().parent
ROOT = TOOLS.parent
GIT = shutil.which("git") or "git"
BASH = shutil.which("bash")
OLD_STOP = "bash scripts/zh.sh check --diff --skip drift"
PYPROJECT = ('[project]\nname = "demo"\nversion = "0.1.0"\n'
             'license = "MIT"\nreadme = "README.md"\n'
             'requires-python = ">=3.12"\ndependencies = []\n')
QUOTES = '"""Bad."""\n\nTITLE = "smart \u201cquotes\u201d"\n'


def _run(cmd, cwd, env=None, stdin=""):
    return subprocess.run(cmd, cwd=cwd, env=env, input=stdin,
                          capture_output=True, text=True, check=False)


class RepoCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = pathlib.Path(tmp.name).resolve()
        self.repo = self.base / "repo"
        (self.repo / "src").mkdir(parents=True)
        home = self.base / "home"
        home.mkdir()
        # A zh on PATH or a real home must not answer for the repo's.
        path = os.pathsep.join(
            d for d in os.environ["PATH"].split(os.pathsep)
            if not (pathlib.Path(d) / "zh").exists())
        self.env = {**os.environ, "HOME": str(home), "PATH": path,
                    "GIT_CONFIG_GLOBAL": os.devnull}
        self.env.pop("ZH_HOOKS", None)
        self.git("init", "-q", "-b", "Dev")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.com")
        self.write("pyproject.toml", PYPROJECT)
        self.write("README.md", "# demo\n")
        self.write("src/a.py", '"""Demo."""\n')
        self.commit("feat: init")

    def write(self, rel, text):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def git(self, *args, env=None):
        proc = _run([GIT, *args], self.repo, env or self.env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return proc.stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message,
                 env={**self.env, "ZH_HOOKS": "off"})

    def adopt(self, *extra, kind="python"):
        proc = _run([sys.executable, str(TOOLS / "zh.py"), "adopt", kind,
                     "--template", "full", *extra], self.repo, self.env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def zh(self, *args, stdin=""):
        return _run([sys.executable, "tools/zh.py", *args], self.repo,
                    self.env, stdin)


class StopHookTests(RepoCase):
    def _stop(self, active=False):
        return _run([sys.executable, str(TOOLS / "zh.py"), "hook", "--stop"],
                    self.repo, self.env, json.dumps(
                        {"hook_event_name": "Stop",
                         "stop_hook_active": active}))

    def test_findings_exit_2_with_reason_on_stderr(self):
        self.write("src/bad.py", QUOTES)
        proc = self._stop()
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("ST-FMT-13", proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_second_stop_reports_without_blocking(self):
        self.write("src/bad.py", QUOTES)
        proc = self._stop(active=True)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("still fails", json.loads(proc.stdout)["systemMessage"])

    def test_clean_repo_stops_silently(self):
        proc = self._stop()
        self.assertEqual((proc.returncode, proc.stdout), (0, ""), proc.stderr)

    def test_crash_blocks_instead_of_passing(self):
        with mock.patch.object(zh, "_dispatch", side_effect=OSError("x")), \
                mock.patch.object(zh, "_stop_hook_payload", return_value={}), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(zh.main(["hook", "--stop"]), 2)

    def test_templates_use_the_blocking_command(self):
        pack = ROOT / "packs" / "ai-hooks-pack"
        for rel in ("claude-code/settings.json", "codex/hooks.json"):
            hooks = json.loads((pack / rel).read_text(encoding="utf-8"))
            commands = [h["command"] for g in hooks["hooks"]["Stop"]
                        for h in g["hooks"]]
            self.assertEqual(commands, ["bash scripts/zh.sh hook --stop"])

    def test_upgrade_retires_old_command_and_keeps_adopter_hooks(self):
        data = {"hooks": {"Stop": [{"hooks": [
            {"type": "command", "command": OLD_STOP},
            {"type": "command", "command": "mine.sh"}]}]}}
        required = [("Stop", None, "bash scripts/zh.sh hook --stop", 300)]
        zh._ensure_hook_entries(data, required)
        commands = [h["command"] for g in data["hooks"]["Stop"]
                    for h in g["hooks"]]
        self.assertEqual(commands,
                         ["mine.sh", "bash scripts/zh.sh hook --stop"])
        self.assertEqual(zh._ensure_hook_entries(data, required), [])


@unittest.skipUnless(BASH, "git hooks need bash")
class PrePushTests(RepoCase):
    def setUp(self):
        super().setUp()
        self.adopt("--smell", "smelly")
        self.commit("chore: adopt")
        remote = self.base / "remote.git"
        _run([GIT, "init", "-q", "--bare", "-b", "Dev", str(remote)],
             self.base, self.env)
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "-q", "origin", "Dev")
        self.git("config", "core.hooksPath", ".githooks")

    def push(self, *refs):
        proc = _run([GIT, "push", "origin", *refs], self.repo, self.env)
        return proc.returncode, proc.stdout + proc.stderr

    def test_committed_violation_blocks_the_push(self):
        self.write("src/bad.py", QUOTES)
        self.commit("feat: bad")
        code, out = self.push("Dev")
        self.assertNotEqual(code, 0, out)
        self.assertIn("FAIL chars", out)

    def test_uncommitted_fix_does_not_mask_a_bad_commit(self):
        # The hook grades the pushed commit, not the working tree:
        # fixing the violation without committing must not pass it.
        self.write("src/bad.py", QUOTES)
        self.commit("feat: bad")
        self.write("src/bad.py", '"""Fixed, uncommitted."""\n')
        code, out = self.push("Dev")
        self.assertNotEqual(code, 0, out)
        self.assertIn("FAIL chars", out)

    def test_uncommitted_work_does_not_block_a_clean_commit(self):
        self.write("src/ok.py", '"""Ok."""\n')
        self.commit("feat: ok")
        self.write("src/bad.py", QUOTES)  # uncommitted, not pushed
        code, out = self.push("Dev")
        self.assertEqual(code, 0, out)

    def test_violation_in_an_earlier_unpushed_commit_blocks(self):
        self.write("src/bad.py", QUOTES)
        self.commit("feat: bad")
        self.write("src/ok.py", '"""Ok."""\n')
        self.commit("feat: ok")
        code, out = self.push("Dev")
        self.assertNotEqual(code, 0, out)

    def test_new_branch_grades_from_the_fork_point(self):
        self.git("switch", "-qc", "feature")
        self.write("src/bad.py", QUOTES)
        self.commit("feat: bad")
        code, out = self.push("feature")
        self.assertNotEqual(code, 0, out)
        self.assertIn("FAIL chars", out)

    def test_new_undeclared_import_blocks(self):
        self.write("src/net.py", '"""Net."""\n\nimport requests\n\n'
                   'GET = requests.get\n')
        self.commit("feat: net")
        code, out = self.push("Dev")
        self.assertNotEqual(code, 0, out)
        self.assertIn("FAIL deps", out)

    def test_pushed_debt_does_not_block_a_clean_commit(self):
        self.write("src/bad.py", QUOTES)
        self.commit("feat: legacy")
        self.git("push", "-q", "--no-verify", "origin", "Dev")
        self.write("src/ok.py", '"""Ok."""\n')
        self.commit("feat: ok")
        code, out = self.push("Dev")
        self.assertEqual(code, 0, out)

    def test_merged_default_branch_debt_is_not_graded_as_yours(self):
        self.git("switch", "-qc", "feature")
        self.write("src/ok.py", '"""Ok."""\n')
        self.commit("feat: ok")
        self.git("push", "-q", "--no-verify", "origin", "feature")
        self.git("switch", "-q", "Dev")
        self.write("src/bad.py", QUOTES)
        self.commit("feat: legacy")
        self.git("push", "-q", "--no-verify", "origin", "Dev")
        self.git("switch", "-q", "feature")
        self.git("merge", "-q", "--no-verify", "-m", "chore: sync", "Dev")
        code, out = self.push("feature")
        self.assertEqual(code, 0, out)


    def test_frontend_checks_run_from_linked_node_modules(self):
        # node_modules is untracked, so the grading worktree has
        # none unless the hook links it: eslint and tsc must run
        # and block, not skip or warn.
        self.write("package.json", json.dumps({
            "name": "demo", "version": "0.1.0", "private": True,
            "scripts": {"typecheck": "tsc --noEmit"},
            "devDependencies": {"eslint": "9.0.0",
                                "typescript": "5.0.0"}}) + "\n")
        self.write("tsconfig.json", json.dumps(
            {"compilerOptions": {"strict": True}}) + "\n")
        self.write("eslint.config.mjs", "export default [];\n")
        self.write("src/app.ts", "export const x: number = 1;\n")
        self.commit("feat: frontend")
        bindir = self.repo / "node_modules/.bin"
        bindir.mkdir(parents=True)
        for name in ("eslint", "tsc"):
            stub = bindir / name
            stub.write_text(f"#!/bin/sh\necho stub-{name}-failed\n"
                            "exit 1\n", encoding="utf-8")
            stub.chmod(0o755)
        code, out = self.push("Dev")
        self.assertNotEqual(code, 0, out)
        self.assertIn("FAIL lint", out)
        self.assertIn("FAIL build", out)
        self.assertIn("FAIL types", out)

    def test_no_leftover_worktree_after_a_push(self):
        self.write("src/ok.py", '"""Ok."""\n')
        self.commit("feat: ok")
        code, out = self.push("Dev")
        self.assertEqual(code, 0, out)
        listed = self.git("worktree", "list", "--porcelain")
        self.assertEqual(listed.count("worktree "), 1, listed)

    def test_branch_deletion_is_not_graded(self):
        self.git("push", "-q", "--no-verify", "origin", "Dev:old")
        code, out = self.push(":old")
        self.assertEqual(code, 0, out)



@unittest.skipUnless(BASH, "git hooks need bash")
class PipPrePushTests(RepoCase):
    def test_pip_mode_zh_in_venv_tools_blocks_a_bad_commit(self):
        # --pip installs zh only into gitignored .venv-tools, which
        # the grading worktree does not have: the hook must resolve
        # zh in the real repo, not report it missing and pass.
        self.adopt("--smell", "smelly", "--pip")
        self.commit("chore: adopt")
        bindir = self.repo / ".venv-tools/bin"
        bindir.mkdir(parents=True)
        stub = bindir / "zh"
        stub.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" "{TOOLS}/zh.py" "$@"\n',
            encoding="utf-8")
        stub.chmod(0o755)
        remote = self.base / "remote.git"
        _run([GIT, "init", "-q", "--bare", "-b", "Dev", str(remote)],
             self.base, self.env)
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "-q", "--no-verify", "origin", "Dev")
        self.git("config", "core.hooksPath", ".githooks")
        self.write("src/bad.py", QUOTES)
        self.commit("feat: bad")
        proc = _run([GIT, "push", "origin", "Dev"], self.repo, self.env)
        out = proc.stdout + proc.stderr
        self.assertNotEqual(proc.returncode, 0, out)
        self.assertIn("FAIL chars", out)
        self.assertNotIn("zh not found", out)
        self.assertNotIn("zh not installed", out)


class GeneratedCiTests(RepoCase):
    def _workflow(self):
        return (self.repo / ".github/workflows/quality.yml").read_text(
            encoding="utf-8")

    def _gate_script(self):
        lines = self._workflow().splitlines()
        start = next(i for i, ln in enumerate(lines)
                     if "name: zh gate" in ln)
        start = next(i for i in range(start, len(lines))
                     if lines[i].strip() == "run: |") + 1
        body = []
        for line in lines[start:]:
            if line.strip() and not line.startswith(" " * 10):
                break
            body.append(line[10:])
        return "\n".join(body)

    @unittest.skipUnless(BASH, "the CI step is bash")
    def test_gate_step_fails_a_bypassed_violation(self):
        self.adopt("--smell", "smelly")
        self.commit("chore: adopt")
        before = self.git("rev-parse", "HEAD")
        env = {**self.env, "BEFORE_SHA": before, "GITHUB_BASE_REF": "",
               "DEFAULT_BRANCH": "Dev", "GITHUB_REF_NAME": "Dev"}
        cmd = [BASH, "-e", "-c", self._gate_script()]
        self.write("src/ok.py", '"""Ok."""\n')
        self.commit("feat: ok")
        proc = _run(cmd, self.repo, env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.write("src/bad.py", QUOTES)
        self.commit("feat: bad")
        for sha in (before, "0" * 40):  # known push, new branch
            proc = _run(cmd, self.repo, {**env, "BEFORE_SHA": sha})
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertIn("FAIL chars", proc.stdout)

    @unittest.skipUnless(BASH, "the CI step is bash")
    def test_first_push_grades_every_commit_not_only_the_last(self):
        # BEFORE_SHA all-zero (new branch): a violation in an
        # earlier commit of a multi-commit first push must fail,
        # not only violations in HEAD.
        self.adopt("--smell", "smelly")
        self.commit("chore: adopt")
        self.git("update-ref", "refs/remotes/origin/Dev",
                 self.git("rev-parse", "HEAD"))
        self.write("src/bad.py", QUOTES)
        self.commit("feat: bad")
        self.write("src/ok.py", '"""Ok."""\n')
        self.commit("feat: ok")
        env = {**self.env, "BEFORE_SHA": "0" * 40,
               "GITHUB_BASE_REF": "", "DEFAULT_BRANCH": "Dev",
               "GITHUB_REF_NAME": "feature"}
        proc = _run([BASH, "-e", "-c", self._gate_script()],
                    self.repo, env)
        self.assertEqual(proc.returncode, 1,
                         proc.stdout + proc.stderr)
        self.assertIn("FAIL chars", proc.stdout)


    def _gate(self, ref_name):
        env = {**self.env, "BEFORE_SHA": "0" * 40,
               "GITHUB_BASE_REF": "", "DEFAULT_BRANCH": "Dev",
               "GITHUB_REF_NAME": ref_name}
        return _run([BASH, "-e", "-c", self._gate_script()],
                    self.repo, env)

    @unittest.skipUnless(BASH, "the CI step is bash")
    def test_new_branch_with_nothing_new_passes_despite_old_debt(self):
        # Creating UAT from Dev adds no commits: the gate grades an
        # empty range, not the whole repo as if it were new.
        self.adopt("--smell", "smelly")
        self.commit("chore: adopt")
        self.write("src/bad.py", QUOTES)
        self.commit("feat: legacy")
        self.git("update-ref", "refs/remotes/origin/Dev",
                 self.git("rev-parse", "HEAD"))
        proc = self._gate("UAT")
        self.assertEqual(proc.returncode, 0,
                         proc.stdout + proc.stderr)

    @unittest.skipUnless(BASH, "the CI step is bash")
    def test_first_push_of_default_branch_grades_everything(self):
        self.adopt("--smell", "smelly")
        self.commit("chore: adopt")
        self.write("src/bad.py", QUOTES)
        self.commit("feat: bad")
        self.write("src/ok.py", '"""Ok."""\n')
        self.commit("feat: ok")
        proc = self._gate("Dev")
        self.assertEqual(proc.returncode, 1,
                         proc.stdout + proc.stderr)
        self.assertIn("FAIL chars", proc.stdout)

    def test_python_ci_scans_secrets(self):
        self.adopt("--smell", "smelly")
        self.assertIn("gitleaks detect", self._workflow())

    def test_modes_without_vendored_tools_pip_install_zh(self):
        for extra in (("--smell", "semi-smelly"),
                      ("--smell", "smelly", "--pip")):
            with self.subTest(extra=extra):
                self.adopt(*extra)
                text = self._workflow()
                self.assertNotIn("tools/zh.py", text)
                self.assertNotIn("tools/validate_guide_tags.py", text)
                self.assertIn("pip install --quiet slopthreshold==",
                              self._gate_script())
                shutil.rmtree(self.repo / ".github")

    def test_dotnet_workflow_runs_the_gate(self):
        text = (ROOT / "packs/three-layer-wiring/.github/workflows"
                / "quality.yml").read_text(encoding="utf-8")
        self.assertIn('zh pr --diff --base "$base"', text)

    def test_generated_workflows_grade_pr_body_every_event(self):
        # Default pull_request types (opened, synchronize,
        # reopened) never regrade an edited body, and a branches
        # filter would skip stacked PRs whose base is a feature
        # branch. Both templates grade the body explicitly on
        # every body/head-changing PR event, stacked included.
        workflows = ROOT / "packs/three-layer-wiring/.github/workflows"
        for name in ("quality.yml", "quality-python.yml"):
            with self.subTest(workflow=name):
                text = (workflows / name).read_text(encoding="utf-8")
                trigger = text.split("  pull_request:\n", 1)[1] \
                    .split("  push:\n", 1)[0]
                for event in ("opened", "edited", "synchronize",
                              "reopened", "ready_for_review",
                              "converted_to_draft"):
                    self.assertIn(event, trigger)
                self.assertNotIn("branches:", trigger)
                self.assertIn("zh pr-description", text)
                self.assertIn(
                    'if [ "$GITHUB_EVENT_NAME" = "pull_request" ]',
                    text)

    def test_semi_workflow_keeps_pr_body_grading(self):
        # Semi-smelly pip-installs zh instead of vendoring tools/;
        # the body grading and its trigger types ride along.
        self.adopt("--smell", "semi-smelly")
        text = self._workflow()
        self.assertNotIn("tools/zh.py", text)
        self.assertIn("edited", text)
        self.assertIn("zh pr-description", self._gate_script())

    @unittest.skipUnless(BASH, "the CI step is bash")
    def test_gate_grades_edited_body_on_stacked_pr(self):
        # Stacked PR: base is a feature branch, not Dev/UAT/Prod,
        # and the body was edited after the last push (the event
        # payload carries the new body, the diff is empty). The
        # footer must still fail the gate; a clean body passes.
        self.adopt("--smell", "smelly")
        self.commit("chore: adopt")
        self.git("update-ref", "refs/remotes/origin/feature-base",
                 self.git("rev-parse", "HEAD"))
        event = self.base / "event.json"
        env = {**self.env, "BEFORE_SHA": "0" * 40,
               "GITHUB_BASE_REF": "feature-base",
               "DEFAULT_BRANCH": "Dev",
               "GITHUB_REF_NAME": "feature-top",
               "GITHUB_EVENT_NAME": "pull_request",
               "GITHUB_EVENT_PATH": str(event)}
        event.write_text(json.dumps({"action": "edited",
                                     "pull_request": {"body":
                                         "Summary.\n\nGenerated "
                                         "with Claude Code\n"}}),
                         encoding="utf-8")
        proc = _run([BASH, "-e", "-c", self._gate_script()],
                    self.repo, env)
        self.assertEqual(proc.returncode, 1,
                         proc.stdout + proc.stderr)
        self.assertIn("pr-description", proc.stdout)
        event.write_text(json.dumps({"action": "edited",
                                     "pull_request": {"body":
                                         "Summary and evidence.\n"}}),
                         encoding="utf-8")
        proc = _run([BASH, "-e", "-c", self._gate_script()],
                    self.repo, env)
        self.assertEqual(proc.returncode, 0,
                         proc.stdout + proc.stderr)


class GitHygieneTests(RepoCase):
    def test_every_check_script_ships_in_the_package(self):
        tree = ast.parse((ROOT / "pypi/build_package.py").read_text(
            encoding="utf-8"))
        bundled = next(ast.literal_eval(n.value) for n in tree.body
                       if isinstance(n, ast.Assign)
                       and n.targets[0].id == "BUNDLED_TOOLS")
        for name, _sources in zh._ADOPT_TOOL_SOURCES:
            if name.endswith(".py"):
                self.assertIn(name, bundled)

    def test_diff_scope_fails_touched_paths_and_warns_on_the_rest(self):
        self.write("bin/old.dll", "x")
        self.commit("feat: old")
        lines, failed = check_git_hygiene.check(self.repo, set())
        self.assertFalse(failed)
        self.assertTrue(any("WARN pre-existing" in ln for ln in lines))
        lines, failed = check_git_hygiene.check(self.repo, {"bin/old.dll"})
        self.assertTrue(failed)
        self.assertTrue(check_git_hygiene.check(self.repo)[1])

    def test_committed_binary_fails_in_a_base_range(self):
        base = self.git("rev-parse", "HEAD")
        (self.repo / "bin").mkdir()
        (self.repo / "bin/a.dll").write_bytes(b"\x00\x01")
        self.commit("feat: binary")
        proc = _run([sys.executable, str(TOOLS / "zh.py"), "git", "--diff",
                     "--base", base], self.repo, self.env)
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn("bin/a.dll", proc.stdout)


class VendoredToolsTests(RepoCase):
    def test_vendored_checkers_run_in_a_fresh_adopt(self):
        self.adopt("--smell", "smelly")
        self.commit("chore: adopt")
        proc = self.zh("check", "--only", "tags,ci,git")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        for name in ("check_package_health.py", "check_ci_config.py"):
            proc = _run([sys.executable, f"tools/{name}", "--help"],
                        self.repo, self.env)
            self.assertEqual(proc.returncode, 0, proc.stderr)
        proc = _run([sys.executable, "tools/validate_guide_tags.py",
                     "docs/STYLE_GUIDE.md", "--strict"], self.repo, self.env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


class InProcessTests(RepoCase):
    """The same decisions, called directly in the repo."""

    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.repo)

    def _main(self, argv, stdin=""):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(stdin)), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = zh.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_stop_payload_shapes(self):
        for text, expected in (('{"a": 1}', {"a": 1}), ("[]", {}),
                               ("not json", {}), ("", {})):
            with self.subTest(text=text), \
                    mock.patch.object(sys, "stdin", io.StringIO(text)):
                self.assertEqual(zh._stop_hook_payload(), expected)
        with mock.patch.object(sys, "stdin", None):
            self.assertEqual(zh._stop_hook_payload(), {})

    def test_stop_exit_codes(self):
        cases = ((0, "{}", 0), (1, "{}", 2),
                 (1, '{"stop_hook_active": true}', 0))
        for check_code, payload, expected in cases:
            with self.subTest(check=check_code, payload=payload), \
                    mock.patch.object(zh, "_dispatch",
                                      return_value=check_code):
                self.assertEqual(
                    self._main(["hook", "--stop"], payload)[0], expected)

    def test_base_range_blocks_a_committed_import_only(self):
        base = self.git("rev-parse", "HEAD")
        self.write("src/net.py", '"""Net."""\n\nimport requests\n')
        self.commit("feat: net")
        imported = self.git("rev-parse", "HEAD")
        self.write("src/ok.py", '"""Ok."""\n')
        self.write("notes.txt", "x\n")
        self.commit("feat: ok")
        code, out, _err = self._main(["deps", "--diff", "--base", base])
        self.assertEqual(code, 1, out)
        self.assertIn("requests", out)
        code, out, _err = self._main(["deps", "--diff", "--base", imported])
        self.assertEqual(code, 0, out)
        self.assertIn("pre-existing", out)

    def test_hygiene_reads_changed_paths_from_stdin(self):
        self.write("bin/old.dll", "x")
        self.commit("feat: old")
        for changed, expected in (([], 0), (["bin/old.dll"], 1)):
            with self.subTest(changed=changed), \
                    mock.patch.object(sys, "stdin",
                                      io.StringIO(json.dumps(changed))), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                code = check_git_hygiene.main([".", "--changed-stdin"])
                self.assertEqual(code, expected, out.getvalue())

    def test_git_check_scopes_to_the_base_range(self):
        self.write("bin/old.dll", "x")
        self.commit("feat: old")
        base = self.git("rev-parse", "HEAD")
        self.write("src/ok.py", '"""Ok."""\n')
        self.commit("feat: ok")
        code, out, _err = self._main(["git", "--diff", "--base", base])
        self.assertEqual(code, 0, out)
        self.assertIn("WARN pre-existing", out)
        self.assertEqual(self._main(["git"])[0], 1)


if __name__ == "__main__":
    unittest.main()
