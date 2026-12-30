"""Coverage for zh.py granular checks, composites, adopt, doctor, hook payload
parsing and dispatch. Everything external (subprocess, PATH lookups, git) is
mocked; filesystem work happens in a temp cwd. Unittest style."""

import contextlib
import io
import json
import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import zh  # noqa: E402


def args(**kw):
    base = {"guide": None, "staged": False, "fix": False, "json": False,
            "msg_file": None, "kind": None, "command": "check", "only": None,
            "skip": None, "context": False, "hook_files": []}
    base.update(kw)
    return types.SimpleNamespace(**base)


class ZhTestCase(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self.tmp = tempfile.mkdtemp()
        os.chdir(self.tmp)

    def tearDown(self):
        os.chdir(self._cwd)

    def write(self, rel, text="x\n"):
        p = pathlib.Path(self.tmp) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p


class FindToolTests(ZhTestCase):
    def test_found_beside_zh(self):
        self.assertIsNotNone(zh.find_tool("zh.py"))

    def test_missing_returns_none(self):
        self.assertIsNone(zh.find_tool("no-such-tool-xyz.py"))

    def test_staged_files_parses_git_output(self):
        with mock.patch.object(zh, "run", return_value=(0, "a.py\nb.cs")):
            self.assertEqual(zh.staged_files(), ["a.py", "b.cs"])

    def test_staged_files_git_failure(self):
        with mock.patch.object(zh, "run", return_value=(1, "fatal")):
            self.assertEqual(zh.staged_files(), [])

    def test_find_guide(self):
        self.assertIsNone(zh.find_guide())
        self.write("docs/STYLE_GUIDE.md")
        self.assertEqual(zh.find_guide(), "docs/STYLE_GUIDE.md")


class TagsHealthCharsTests(ZhTestCase):
    def test_tags_skip_without_validator(self):
        with mock.patch.object(zh, "find_tool", return_value=None):
            self.assertEqual(zh.check_tags(args())["status"], "skip")

    def test_tags_skip_without_guide(self):
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("v.py")):
            self.assertEqual(zh.check_tags(args())["status"], "skip")

    def test_tags_pass_and_fail(self):
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("v.py")), \
             mock.patch.object(zh, "run", return_value=(0, "ok\nclean")):
            out = zh.check_tags(args(guide="G.md"))
            self.assertEqual((out["status"], out["detail"]), ("pass", "clean"))
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("v.py")), \
             mock.patch.object(zh, "run", return_value=(1, "")):
            self.assertEqual(zh.check_tags(args(guide="G.md"))["status"], "fail")

    def test_pin_applies(self):
        self.write("Directory.Packages.props")
        self.assertTrue(zh._pin_applies("Directory.Packages.props", False, []))
        self.assertFalse(zh._pin_applies("Directory.Packages.props", True, ["other"]))
        self.assertTrue(zh._pin_applies("Directory.Packages.props", True, ["Directory.Packages.props"]))
        self.assertFalse(zh._pin_applies("missing.props", False, []))

    def test_health_targets_and_detail(self):
        self.write("Directory.Packages.props")
        self.write("package.json")
        self.assertEqual(zh._health_targets(False, []),
                         [["--props", "Directory.Packages.props"], ["--npm", "package.json"]])
        self.assertEqual(zh._health_detail("noise\nFAIL x\nWARN y"), "FAIL x")
        self.assertEqual(zh._health_detail("only line"), "only line")
        self.assertEqual(zh._health_detail(""), "")

    def test_health_results_worst_wins(self):
        with mock.patch.object(zh, "run", side_effect=[(0, "ok"), (1, "FAIL bad")]):
            worst, details = zh._health_results(pathlib.Path("h.py"), [["--props", "a"], ["--npm", "b"]])
        self.assertEqual(worst, "fail")
        self.assertEqual(details, ["a: ok", "b: FAIL bad"])

    def test_check_health_paths(self):
        with mock.patch.object(zh, "find_tool", return_value=None):
            self.assertEqual(zh.check_health(args())["status"], "skip")
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("h.py")):
            self.assertEqual(zh.check_health(args())["detail"], "no Directory.Packages.props, .csproj, or package.json found (root or nested app roots)")
            with mock.patch.object(zh, "staged_files", return_value=[]):
                self.assertEqual(zh.check_health(args(staged=True))["detail"], "pins unchanged")
        self.write("package.json")
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("h.py")), \
             mock.patch.object(zh, "run", return_value=(0, "all good")):
            out = zh.check_health(args())
            self.assertEqual((out["status"], out["detail"]), ("pass", "all good"))

    def test_check_script_paths(self):
        with mock.patch.object(zh, "find_tool", return_value=None):
            self.assertEqual(zh.check_script("ci", ["x.py"])["status"], "skip")
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("x.py")), \
             mock.patch.object(zh, "run", return_value=(1, "line1\nline2")):
            out = zh.check_script("ci", ["x.py"], extra=["--verify-pins"])
            self.assertEqual((out["status"], out["detail"]), ("fail", "line2"))

    def test_check_chars_paths(self):
        with mock.patch.object(zh, "find_tool", return_value=None):
            self.assertEqual(zh.check_chars(args())["status"], "skip")
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("c.py")), \
             mock.patch.object(zh, "staged_files", return_value=[]):
            self.assertEqual(zh.check_chars(args(staged=True))["detail"], "nothing staged")
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("c.py")), \
             mock.patch.object(zh, "run", return_value=(0, "clean\n0 findings")):
            self.assertEqual(zh.check_chars(args())["status"], "pass")
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("c.py")), \
             mock.patch.object(zh, "run", return_value=(1, "bad char\ndetail\nmore")):
            out = zh.check_chars(args())
            self.assertEqual(out["status"], "fail")
            self.assertIn("bad char", out["detail"])

    def test_zh_source_is_ascii(self):
        # ST-FMT-13 dogfood: zh.py is a code file, so typographic
        # characters in its own strings fail zh chars on every PR.
        source = pathlib.Path(zh.__file__).read_bytes()
        self.assertTrue(all(byte < 128 for byte in source))


class FormatLintSecretsTests(ZhTestCase):
    def test_dotnet_format_cmd(self):
        self.assertEqual(zh._dotnet_format_cmd(args()), ["dotnet", "format", "--verify-no-changes"])
        self.assertEqual(zh._dotnet_format_cmd(args(fix=True)), ["dotnet", "format"])
        with mock.patch.object(zh, "staged_files", return_value=["a.cs", "b.txt"]):
            cmd = zh._dotnet_format_cmd(args(staged=True))
            self.assertEqual(cmd[-2:], ["--include", "a.cs"])

    def test_format_dotnet_and_prettier(self):
        with mock.patch.object(zh.shutil, "which", return_value=None):
            self.assertIsNone(zh._format_dotnet(args()))
            self.assertEqual(zh._format_prettier(args()), [])
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/dotnet"):
            self.assertIsNone(zh._format_dotnet(args()))  # no project
        self.write("App.csproj")
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/dotnet"), \
             mock.patch.object(zh, "run", return_value=(0, "")):
            self.assertEqual(zh._format_dotnet(args()), ("dotnet-format", 0))
        self.write(".prettierrc.json")
        self.write("package.json")
        pathlib.Path("node_modules").mkdir()
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/npx"), \
             mock.patch.object(zh, "run", return_value=(1, "")):
            self.assertEqual(zh._format_prettier(args()), [("prettier", 1)])

    def test_check_format_skip_and_run(self):
        with mock.patch.object(zh, "_format_dotnet", return_value=None), \
             mock.patch.object(zh, "_format_prettier", return_value=[]):
            self.assertEqual(zh.check_format(args())["status"], "skip")
        with mock.patch.object(zh, "_format_dotnet", return_value=("dotnet-format", 1)), \
             mock.patch.object(zh, "_format_prettier", return_value=[]):
            self.assertEqual(zh.check_format(args())["status"], "fail")

    def test_node_linter_ready(self):
        with mock.patch.object(zh.shutil, "which", return_value=None):
            self.assertFalse(zh._node_linter_ready("eslint.config.*"))
        self.write("eslint.config.mjs")
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/npx"):
            self.assertFalse(zh._node_linter_ready("eslint.config.*"))  # node_modules missing
            pathlib.Path("node_modules").mkdir()
            self.assertTrue(zh._node_linter_ready("eslint.config.*"))

    def test_lint_files(self):
        self.assertEqual(zh._lint_files(args(staged=True), ["a.ts", "b.cs"], (".ts",), ["src"]), ["a.ts"])
        self.assertEqual(zh._lint_files(args(), [], (".ts",), ["src"]), ["src"])

    def test_lint_eslint_stylelint(self):
        self.write("package.json")
        with mock.patch.object(zh, "_node_linter_ready", return_value=False):
            self.assertEqual(zh._lint_eslint(args(), []), [])
            self.assertEqual(zh._lint_stylelint(args(), []), [])
        with mock.patch.object(zh, "_node_linter_ready", return_value=True), \
             mock.patch.object(zh, "_lint_files", return_value=[]):
            self.assertEqual(zh._lint_eslint(args(), []), [])
        with mock.patch.object(zh, "_node_linter_ready", return_value=True), \
             mock.patch.object(zh, "_lint_files", return_value=["a.ts"]), \
             mock.patch.object(zh, "run", return_value=(0, "")):
            self.assertEqual(zh._lint_eslint(args(), []), [("eslint", 0)])
            self.assertEqual(zh._lint_stylelint(args(), []), [("stylelint", 0)])

    def test_lint_actionlint_hadolint(self):
        with mock.patch.object(zh.shutil, "which", return_value=None):
            self.assertIsNone(zh._lint_actionlint())
            self.assertIsNone(zh._lint_hadolint())
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/x"), \
             mock.patch.object(zh, "run", return_value=(0, "")):
            self.assertIsNone(zh._lint_actionlint())  # no workflows dir
            self.assertIsNone(zh._lint_hadolint())  # no Dockerfile
        self.write(".github/workflows/ci.yml")
        self.write("Dockerfile")
        self.write(".hadolint.yaml")
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/x"), \
             mock.patch.object(zh, "run", return_value=(1, "")):
            self.assertEqual(zh._lint_actionlint(), ("actionlint", 1))
            self.assertEqual(zh._lint_hadolint(), ("hadolint", 1))

    def test_lint_skip_hint_and_check_lint(self):
        self.write("package.json")
        self.assertIn("npm ci", zh._lint_skip_hint())
        pathlib.Path("node_modules").mkdir()
        self.assertEqual(zh._lint_skip_hint(), "no linters apply")
        with mock.patch.object(zh, "_lint_eslint", return_value=[]), \
             mock.patch.object(zh, "_lint_stylelint", return_value=[]), \
             mock.patch.object(zh, "_lint_actionlint", return_value=None), \
             mock.patch.object(zh, "_lint_hadolint", return_value=None), \
             mock.patch.object(zh, "_lint_ruff", return_value=None):
            self.assertEqual(zh.check_lint(args())["status"], "skip")
        with mock.patch.object(zh, "_lint_eslint", return_value=[("eslint", 0)]), \
             mock.patch.object(zh, "_lint_stylelint", return_value=[]), \
             mock.patch.object(zh, "_lint_actionlint", return_value=None), \
             mock.patch.object(zh, "_lint_hadolint", return_value=None), \
             mock.patch.object(zh, "_lint_ruff", return_value=("ruff", 0)):
            self.assertEqual(zh.check_lint(args())["status"], "pass")

    def test_zizmor_result_paths(self):
        with mock.patch.object(zh.shutil, "which", return_value=None):
            self.assertIsNone(zh._zizmor_result())
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/zizmor"):
            self.assertIsNone(zh._zizmor_result())  # no workflows dir
        self.write(".github/workflows/ci.yml")
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/zizmor"), \
             mock.patch.object(zh, "run", return_value=(0, "")) as run_mock:
            self.assertEqual(zh._zizmor_result(), ("zizmor", 0))
            self.assertEqual(run_mock.call_args[0][0][:3], ["zizmor", "--offline", "--format"])
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/zizmor"), \
             mock.patch.object(zh, "run", return_value=(1, "error[template-injection]")), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(zh._zizmor_result(), ("zizmor", 1))

    def test_check_ci_combines_checker_and_zizmor(self):
        with mock.patch.object(zh, "check_script", return_value={"check": "ci", "status": "pass", "detail": "checked 3 CI file(s), 0 error(s), 0 warning(s)"}), \
             mock.patch.object(zh, "_zizmor_result", return_value=None):
            out = zh.check_ci(args())
            self.assertEqual(out["status"], "pass")
            self.assertIn("zizmor not installed", out["detail"])
        with mock.patch.object(zh, "check_script", return_value={"check": "ci", "status": "pass", "detail": "ok"}), \
             mock.patch.object(zh, "_zizmor_result", return_value=("zizmor", 0)):
            out = zh.check_ci(args())
            self.assertEqual(out["status"], "pass")
            self.assertIn("zizmor clean", out["detail"])
        with mock.patch.object(zh, "check_script", return_value={"check": "ci", "status": "pass", "detail": "ok"}), \
             mock.patch.object(zh, "_zizmor_result", return_value=("zizmor", 1)):
            self.assertEqual(zh.check_ci(args())["status"], "fail")
        with mock.patch.object(zh, "check_script", return_value={"check": "ci", "status": "fail", "detail": "1 error"}), \
             mock.patch.object(zh, "_zizmor_result", return_value=("zizmor", 0)):
            self.assertEqual(zh.check_ci(args())["status"], "fail")

    def test_ci_detail_carries_per_file_findings(self):
        out = (".github/workflows/ci.yml:14: ERROR ST-CI-08: checkout "
               "does not set persist-credentials: false\n"
               ".github/workflows/ci.yml:1: WARN ST-CI-05: no "
               "concurrency group\n"
               "checked 1 CI file(s), 1 error(s), 1 warning(s)")
        detail = zh._findings_detail(out)
        self.assertTrue(detail.startswith("checked 1 CI file(s)"))
        self.assertIn("  .github/workflows/ci.yml:14: ERROR ST-CI-08",
                      detail)
        self.assertIn("  .github/workflows/ci.yml:1: WARN ST-CI-05",
                      detail)
        self.assertEqual(zh._findings_detail(""), "")
        many = "\n".join([f"f{i}.yml:1: ERROR x" for i in range(60)]
                          + ["checked 60 CI file(s), 60 error(s), "
                             "0 warning(s)"])
        capped = zh._findings_detail(many)
        self.assertIn("... and 10 more finding(s)", capped)
        self.assertNotIn("f59.yml", capped)

    def test_ci_python_fail_keeps_base_findings(self):
        base = {"check": "ci", "status": "fail",
                "detail": "checked 1 CI file(s), 1 error(s), "
                          "0 warning(s)\n  ci.yml:14: ERROR ST-CI-08"}
        with mock.patch.object(zh, "check_script", return_value=base), \
             mock.patch.object(zh, "_is_python_repo", return_value=True), \
             mock.patch.object(zh, "_python_ci_detail",
                               return_value=("fail",
                                             "python CI missing ruff "
                                             "step(s) in workflows")):
            out = zh.check_ci(args())
            self.assertEqual(out["status"], "fail")
            self.assertIn("python CI missing ruff", out["detail"])
            self.assertIn("ci.yml:14: ERROR ST-CI-08", out["detail"])

    def test_check_secrets(self):
        with mock.patch.object(zh.shutil, "which", return_value=None):
            self.assertEqual(zh.check_secrets(args())["status"], "skip")
        self.write(".gitleaks.toml")
        seen = {}

        def fake_run(cmd):
            seen["cmd"] = cmd
            return 1, ""

        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/gitleaks"), \
             mock.patch.object(zh, "run", side_effect=fake_run):
            out = zh.check_secrets(args(staged=True))
            self.assertEqual(out["status"], "fail")
            self.assertIn("--config", seen["cmd"])

    def test_check_build_and_test(self):
        self.assertEqual(zh.check_build()["status"], "skip")
        self.assertEqual(zh.check_test()["status"], "skip")
        self.write("App.csproj")
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/dotnet"), \
             mock.patch.object(zh, "run", return_value=(0, "")):
            self.assertEqual(zh.check_build()["status"], "pass")
            self.assertEqual(zh.check_test()["status"], "pass")
        pathlib.Path("App.csproj").unlink()
        self.write("package.json")
        self.assertEqual(zh.check_build()["detail"], "run npm ci first")
        pathlib.Path("node_modules").mkdir()
        with mock.patch.object(zh, "run", return_value=(1, "")):
            self.assertEqual(zh.check_build()["status"], "fail")


class MsgTests(ZhTestCase):
    def test_subject_problems(self):
        self.assertTrue(zh._msg_subject_problems("no type here"))
        self.assertEqual(zh._msg_subject_problems("feat: add the thing"), [])
        self.assertIn("period", zh._msg_subject_problems("feat: add the thing.")[0])
        self.assertTrue(zh._msg_subject_problems("fix: x"))
        long_subject = "feat: " + "x" * 80
        self.assertTrue(any("72" in p for p in zh._msg_subject_problems(long_subject)))

    def test_body_problems(self):
        self.assertEqual(zh._msg_body_problems(["feat: ok", "short"]), [])
        self.assertTrue(zh._msg_body_problems(["feat: ok", "y" * 120]))

    def test_trailer_problems_recognized_forms_pass(self):
        lines = ["feat: add the thing", "",
                 "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>",
                 "Assisted-by: Claude:claude-opus-5-5",
                 "Generated-by: Codex gpt-5",
                 "Made-with: Cursor",
                 "Agent-Logs-Url: https://example.com/logs/1",
                 "Claude-Session: https://example.com/s/1"]
        self.assertEqual(zh._msg_trailer_problems(lines), [])

    def test_trailer_problems_malformed_fail(self):
        for bad in ["Co-Authored-By: Claude Opus 5.5",
                    "Co-Authored-By: <noreply@anthropic.com>",
                    "Assisted-by:",
                    "Generated-by: <tool>",
                    "Made-with:",
                    "Agent-Logs-Url: not-a-url",
                    "Claude-Session: two words"]:
            problems = zh._msg_trailer_problems(["feat: x", "", bad])
            self.assertTrue(problems, bad)
            self.assertIn("ST-GIT-10", problems[0])

    def test_trailer_absent_and_prose_mentions_pass(self):
        lines = ["feat: add the thing", "",
                 "Discussed Co-Authored-By trailers in review."]
        self.assertEqual(zh._msg_trailer_problems(lines), [])
        self.write("msg.txt", "feat: add the thing\n\nbody\n\n"
                              "Assisted-by: Claude:claude-opus-5-5\n")
        self.assertEqual(zh.check_msg(args(msg_file="msg.txt"))["status"],
                         "pass")
        self.write("msg.txt", "feat: add the thing\n\n"
                              "Co-Authored-By: no email here\n")
        self.assertEqual(zh.check_msg(args(msg_file="msg.txt"))["status"],
                         "fail")

    def test_long_trailer_line_exempt_from_body_limit(self):
        url = "Agent-Logs-Url: https://example.com/" + "a" * 120
        self.assertEqual(zh._msg_body_problems(["feat: ok", url]), [])

    def test_agent_signoff_fails_human_passes(self):
        for bad in ["Signed-off-by: Claude <noreply@anthropic.com>",
                    "Signed-off-by: copilot-swe-agent[bot] <x@y.z>",
                    "Signed-off-by: Codex <noreply@openai.com>"]:
            problems = zh._msg_trailer_problems(["feat: x", "", bad])
            self.assertTrue(problems, bad)
            self.assertIn("ST-GIT-10", problems[0])
        human = ["feat: x", "", "Signed-off-by: Jane Dev <jane@example.com>"]
        self.assertEqual(zh._msg_trailer_problems(human), [])
        self.write("msg.txt", "feat: add the thing\n\n"
                              "Signed-off-by: Cursor <agent@cursor.sh>\n")
        self.assertEqual(zh.check_msg(args(msg_file="msg.txt"))["status"],
                         "fail")

    def test_session_trailers_warn_never_fail(self):
        lines = ["feat: x", "", "Claude-Session: https://example.com/s/1",
                 "Agent-Logs-Url: https://example.com/logs/1"]
        warnings = zh._msg_attribution_warnings(lines)
        self.assertEqual(len(warnings), 1)
        self.assertIn("ST-GIT-10", warnings[0])
        self.assertEqual(zh._msg_attribution_warnings(["feat: x"]), [])
        self.write("msg.txt", "feat: add the thing\n\n"
                              "Claude-Session: https://example.com/s/1\n")
        result = zh.check_msg(args(msg_file="msg.txt"))
        self.assertEqual(result["status"], "warn")
        self.assertIn("Claude-Session", result["detail"])

    def test_pr_footer_recognized_not_body_detail(self):
        footer = "Generated with Claude Code " + "x" * 120
        self.assertEqual(zh._msg_body_problems(["feat: ok", footer]), [])
        lines = ["feat: ok", "", footer]
        self.assertEqual(zh._msg_disclosure_warnings(lines), [])

    def test_disclosure_warnings_settings_and_prereq(self):
        lines = ["feat: send queued notifications", "",
                 "Sends when Notifications:WorkerEnabled is on; "
                 "AppSettings path documented.",
                 "Deploy prerequisites: migration columns, allowlist."]
        warnings = zh._msg_disclosure_warnings(lines)
        self.assertEqual(len(warnings), 2)
        self.assertTrue(all("ST-GIT-11" in w for w in warnings))
        self.assertIn("Notifications:WorkerEnabled", warnings[0])

    def test_disclosure_warnings_long_body_and_clean_pass(self):
        clean = ["feat: send queued notifications", "",
                 "Queued notifications now go through the gateway,",
                 "with one-time fallback.", "",
                 "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"]
        self.assertEqual(zh._msg_disclosure_warnings(clean), [])
        long_body = ["feat: add the thing", ""] + ["detail line"] * 13
        warnings = zh._msg_disclosure_warnings(long_body)
        self.assertEqual(len(warnings), 1)
        self.assertIn("ST-GIT-11", warnings[0])

    def test_disclosure_warns_never_fails(self):
        self.write("msg.txt", "feat: send queued notifications\n\n"
                              "Gated on Gateway:Enabled in AppSettings.\n")
        result = zh.check_msg(args(msg_file="msg.txt"))
        self.assertEqual(result["status"], "warn")
        self.assertIn("ST-GIT-11", result["detail"])

    def test_check_msg_paths(self):
        self.assertEqual(zh.check_msg(args())["status"], "skip")
        # Outside-repo message files grade read-only; a missing one skips.
        self.assertEqual(zh.check_msg(args(msg_file="../outside.txt"))["status"], "skip")
        self.assertEqual(zh.check_msg(args(msg_file="missing.txt"))["status"], "skip")
        self.write("msg.txt", "# comment\nMerge branch 'x'\n")
        self.assertEqual(zh.check_msg(args(msg_file="msg.txt"))["status"], "pass")
        self.write("msg.txt", "feat: add the thing\n\nbody\n")
        self.assertEqual(zh.check_msg(args(msg_file="msg.txt"))["status"], "pass")
        self.write("msg.txt", "whatever\n")
        self.assertEqual(zh.check_msg(args(msg_file="msg.txt"))["status"], "fail")


class CodeqlPdfEmitTests(ZhTestCase):
    def test_codeql_skip(self):
        with mock.patch.object(zh.shutil, "which", return_value=None), \
             mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(zh.check_codeql()["status"], "skip")

    def test_codeql_db_failure(self):
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/codeql"), \
             mock.patch.object(zh, "run", return_value=(1, "")):
            self.assertEqual(zh.check_codeql()["detail"], "database creation failed")

    def test_codeql_analysis_failure(self):
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/codeql"), \
             mock.patch.object(zh, "run", side_effect=[(0, ""), (1, "")]):
            self.assertEqual(zh.check_codeql()["detail"], "analysis failed")

    def test_codeql_pass_with_report(self):
        sarif = pathlib.Path("artifacts/codeql.sarif")
        sarif.parent.mkdir(parents=True, exist_ok=True)
        sarif.write_text('{"runs": []}', encoding="utf-8")
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/codeql"), \
             mock.patch.object(zh, "run", side_effect=[(0, ""), (0, "")]):
            out = zh.check_codeql()
            self.assertEqual(out["status"], "pass")
            self.assertIn("codeql.sarif", out["detail"])

    def test_skillspector_no_skills_exit_2(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(zh.cmd_skillspector(args()), 2)
        self.assertIn("no agent skills found", buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(zh.cmd_skillspector(args(json=True)), 2)
        self.assertEqual(json.loads(buf.getvalue())["verdict"], "setup")

    def test_skillspector_cli_missing_exit_2(self):
        self.write("skills/demo/SKILL.md", "---\nname: demo\n---\n")
        with mock.patch.object(zh.shutil, "which", return_value=None), \
             mock.patch.dict(os.environ, {}, clear=True):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(zh.cmd_skillspector(args()), 2)
        self.assertIn("not installed", buf.getvalue())

    def test_skillspector_clean_pass_writes_json(self):
        self.write("skills/demo/SKILL.md", "---\nname: demo\n---\n")
        payload = json.dumps({"risk_assessment": {"score": 0, "recommendation": "SAFE"},
                              "issues": []})
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/skillspector"), \
             mock.patch.object(zh, "run", return_value=(0, payload)):
            self.assertEqual(zh.cmd_skillspector(args()), 0)
        written = pathlib.Path("artifacts/reports-input/skillspector/demo.json")
        self.assertTrue(written.is_file())
        self.assertEqual(json.loads(written.read_text())["risk_assessment"]["score"], 0)

    def test_skillspector_findings_pass_through_exit_1(self):
        self.write("skills/demo/SKILL.md", "---\nname: demo\n---\n")
        payload = json.dumps({"risk_assessment": {"score": 56,
                                                  "recommendation": "DO_NOT_INSTALL"},
                              "issues": [{"id": "SC2"}]})
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/skillspector"), \
             mock.patch.object(zh, "run", return_value=(1, payload)):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(zh.cmd_skillspector(args(json=True)), 1)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["verdict"], "fail")
        self.assertIn("DO_NOT_INSTALL", data["results"][0]["detail"])

    def test_skillspector_scanner_error_exit_2(self):
        self.write("skills/demo/SKILL.md", "---\nname: demo\n---\n")
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/skillspector"), \
             mock.patch.object(zh, "run", return_value=(2, "boom")):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(zh.cmd_skillspector(args()), 2)
        self.assertIn("scanner error", buf.getvalue())

    def test_skill_dirs_single_skill_root(self):
        self.write("one/SKILL.md", "---\nname: one\n---\n")
        self.assertEqual([d.name for d in zh._skill_dirs("one")], ["one"])
        self.assertEqual(zh._skill_dirs("missing"), [])

    def test_cmd_pdf_paths(self):
        with mock.patch.object(zh, "find_tool", return_value=None):
            self.assertEqual(zh.cmd_pdf(), 2)
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("x.py")), \
             mock.patch.object(zh, "run", return_value=(1, "boom")):
            self.assertEqual(zh.cmd_pdf(), 1)
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("x.py")), \
             mock.patch.object(zh, "run", return_value=(0, "ok")):
            self.assertEqual(zh.cmd_pdf(), 1)  # manifest missing
        self.write("artifacts/reports-input/manifest.json", "{}")
        self.write("artifacts/reports-input/security.md", "sec")
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("x.py")), \
             mock.patch.object(zh, "run", side_effect=[(0, "built"), (0, "pdf ok")]):
            self.assertEqual(zh.cmd_pdf(), 0)

    def test_emit(self):
        results = [zh.result("a", "pass", "ok"), zh.result("b", "skip", "n/a")]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(zh.emit(results, False), 0)
        self.assertIn("All checks passed.", buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(zh.emit([zh.result("a", "fail", "bad")], True), 1)
        self.assertEqual(json.loads(buf.getvalue())["verdict"], "fail")


class AdoptTests(ZhTestCase):
    def _pack(self):
        root = pathlib.Path(self.tmp) / "packs"
        (root / "editorconfig-pack" / "tests").mkdir(parents=True)
        (root / "editorconfig-pack" / ".editorconfig").write_text("root=true\n", encoding="utf-8")
        (root / "editorconfig-pack" / "tests" / ".editorconfig").write_text("x\n", encoding="utf-8")
        (root / "frontend-lint-pack").mkdir(parents=True)
        (root / "frontend-lint-pack" / "eslint.config.mjs").write_text("x\n", encoding="utf-8")
        (root / "project-guide-starters").mkdir(parents=True)
        (root / "project-guide-starters" / "app-STYLE_GUIDE.md").write_text("guide\n", encoding="utf-8")
        (root / "bypass-tag-validator").mkdir(parents=True)
        (root / "bypass-tag-validator" / "validate_guide_tags.py").write_text("x\n", encoding="utf-8")
        (root / "three-layer-wiring" / ".githooks").mkdir(parents=True)
        (root / "three-layer-wiring" / ".githooks" / "pre-commit").write_text("x\n", encoding="utf-8")
        (root / "ai-hooks-pack" / "claude-code").mkdir(parents=True)
        (root / "ai-hooks-pack" / "claude-code" / "settings.json").write_text("{}\n", encoding="utf-8")
        return root

    def test_pack_source_missing(self):
        with mock.patch.object(zh, "HERE", pathlib.Path(self.tmp) / "nowhere"):
            self.assertIsNone(zh.pack_source())
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(zh.adopt(args(kind="app")), 2)

    def test_adopt_app(self):
        root = self._pack()
        target = pathlib.Path(self.tmp) / "target"
        target.mkdir()
        (target / "package.json").write_text("{}\n", encoding="utf-8")
        os.chdir(target)
        buf = io.StringIO()
        with mock.patch.object(zh, "pack_source", return_value=root), \
                contextlib.redirect_stdout(buf):
            self.assertEqual(zh.adopt(args(kind="app", template="full", smell="smelly")), 0)
        self.assertTrue((target / ".editorconfig").is_file())
        self.assertTrue((target / "eslint.config.mjs").is_file())
        self.assertTrue((target / "docs" / zh.STYLE_GUIDE_MD).is_file())
        self.assertTrue((target / "tools" / "zh.py").is_file())
        self.assertTrue((target / ".githooks" / "pre-commit").is_file())
        self.assertTrue((target / ".claude" / "settings.json").is_file())

    def test_adopt_frontend_skips_editorconfig(self):
        root = self._pack()
        target = pathlib.Path(self.tmp) / "target2"
        target.mkdir()
        os.chdir(target)
        with mock.patch.object(zh, "pack_source", return_value=root), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(zh.adopt(args(kind="frontend", template="full", smell="smelly")), 0)
        self.assertFalse((target / ".editorconfig").exists())
        self.assertTrue((target / "eslint.config.mjs").is_file())


class HookPayloadTests(ZhTestCase):
    def test_payload_paths_variants(self):
        self.assertEqual(zh._payload_paths({"tool_input": {"file_path": "a.py"}}), ["a.py"])
        self.assertEqual(zh._payload_paths({"tool_input": {"edits": [{"file_path": "b.py"}, {"path": "c.py"}, "junk"]}}),
                         ["b.py"])
        self.assertEqual(zh._payload_paths({"tool_input": {"path": "c.py"}}), ["c.py"])
        self.assertEqual(zh._payload_paths({"tool_input": {"command": "ls"}}), [])
        self.assertEqual(zh._payload_paths({}), [])
        self.assertEqual(zh._payload_paths({"tool_input": "nope"}), [])

    def test_hook_files_explicit_and_stdin(self):
        self.assertEqual(zh.hook_files(args(hook_files=["x.py"])), ["x.py"])
        payload = json.dumps({"tool_input": {"file_path": "y.py"}})
        with mock.patch.object(sys, "stdin", io.StringIO(payload)):
            self.assertEqual(zh.hook_files(args()), ["y.py"])
        with mock.patch.object(sys, "stdin", io.StringIO("not json")):
            self.assertEqual(zh.hook_files(args()), [])

    def test_hook_existing_files_and_context(self):
        self.write("a.cs")
        self.write("b.unknownext")
        self.assertEqual(zh._hook_existing_files(args(hook_files=["a.cs", "missing.cs"])), ["a.cs"])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            zh._hook_print_context(["a.cs", "b.unknownext", "a.cs"])
        self.assertIn("ST-PAT-09", buf.getvalue())

    def test_hook_chars_and_guide_findings(self):
        with mock.patch.object(zh, "find_tool", return_value=None):
            self.assertIsNone(zh._hook_chars_finding(["a.py"]))
            self.assertEqual(zh._hook_guide_findings(["STYLE_GUIDE.md"]), [])
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("c.py")), \
             mock.patch.object(zh, "run", return_value=(1, "bad char")):
            self.assertIn("bad char", zh._hook_chars_finding(["a.py"]))
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("c.py")), \
             mock.patch.object(zh, "run", return_value=(0, "")):
            self.assertIsNone(zh._hook_chars_finding(["a.py"]))
        self.write("docs/STYLE_GUIDE.md", "guide")
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("v.py")), \
             mock.patch.object(zh, "run", return_value=(1, "tag error")):
            findings = zh._hook_guide_findings(["docs/STYLE_GUIDE.md"])
            self.assertTrue(any("tag error" in f for f in findings))

    def test_hook_workflow_and_pkg_findings(self):
        self.write(".github/workflows/ci.yml")
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("ci.py")), \
             mock.patch.object(zh, "run", return_value=(1, "unpinned action")):
            self.assertTrue(zh._hook_workflow_findings([".github/workflows/ci.yml"]))
        self.assertEqual(zh._hook_workflow_findings(["README.md"]), [])
        self.write("Directory.Packages.props")
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path("h.py")), \
             mock.patch.object(zh, "run", return_value=(1, "FAIL old pkg")):
            self.assertTrue(zh._hook_pkg_findings(["Directory.Packages.props"]))
        self.assertEqual(zh._hook_pkg_findings(["README.md"]), [])

    def test_hook_cs_findings(self):
        self.write("A.cs")
        with mock.patch.object(zh.shutil, "which", return_value=None):
            self.assertEqual(zh._hook_cs_findings(["A.cs"]), [])
        self.assertEqual(zh._hook_cs_findings(["README.md"]), [])
        self.write("App.csproj")
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/dotnet"), \
             mock.patch.object(zh, "run", side_effect=[(1, "format diff"), (1, ""), (1, ""), (1, "build error")]), \
             mock.patch.dict(os.environ, {"ZH_HOOK_BUILD": "1"}):
            findings = zh._hook_cs_findings(["A.cs"])
            self.assertEqual(len(findings), 2)
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/dotnet"), \
             mock.patch.object(zh, "run", return_value=(0, "")):
            self.assertEqual(zh._hook_cs_findings(["A.cs"]), [])

    def test_hook_exit_codes(self):
        self.write("a.py")
        with mock.patch.object(zh, "_collect_hook_findings", return_value=[]):
            self.assertEqual(zh.hook(args(hook_files=["a.py"])), 0)
        with mock.patch.object(zh, "_collect_hook_findings", return_value=["fix this"]):
            buf = io.StringIO()
            with contextlib.redirect_stderr(buf):
                self.assertEqual(zh.hook(args(hook_files=["a.py"])), 2)
            self.assertIn("fix this", buf.getvalue())
        with mock.patch.object(sys, "stdin", io.StringIO("")):
            self.assertEqual(zh.hook(args(hook_files=[])), 0)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(zh.hook(args(hook_files=["a.py"], context=True)), 0)


class DispatchTests(ZhTestCase):
    def test_doctor(self):
        with mock.patch.object(zh.shutil, "which", return_value=None):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(zh.doctor(args()), 0)
        self.write(".githooks/pre-commit")
        self.write("scripts/zh.sh", "#!/usr/bin/env bash\nexit 0\n")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(zh.hooks_install(), 0)
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/x"), \
             mock.patch.object(zh, "run", return_value=(0, "1.0\n")):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(zh.doctor(args(json=True)), 0)
            self.assertIn("hook", buf.getvalue())

    def test_main_granular_and_composite(self):
        with mock.patch.object(zh, "check_secrets", return_value=zh.result("secrets", "pass", "clean")):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(zh.main(["secrets"]), 0)
        with mock.patch.dict(zh.GRANULAR, {"tags": lambda a: zh.result("tags", "pass", "ok"),
                                           "chars": lambda a: zh.result("chars", "fail", "bad")}):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(zh.main(["check", "--only", "tags,chars"]), 1)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(zh.main(["check", "--skip", "chars,ci,health,format,lint,secrets,drift"]), 0)

    def test_main_msg_adopt_pdf_hook(self):
        self.write("msg.txt", "feat: add the thing\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(zh.main(["msg", "msg.txt"]), 0)
        with mock.patch.object(zh, "adopt", return_value=0):
            self.assertEqual(zh.main(["adopt", "library"]), 0)
        with mock.patch.object(zh, "cmd_pdf", return_value=0):
            self.assertEqual(zh.main(["pdf"]), 0)
        self.write("a.py")
        with mock.patch.object(zh, "_collect_hook_findings", return_value=[]):
            self.assertEqual(zh.main(["hook", "a.py"]), 0)


class DiffScopeTests(ZhTestCase):
    def test_unquote_git_path_plain(self):
        self.assertEqual(zh._unquote_git_path("b/a.cs"), "b/a.cs")

    def test_unquote_git_path_cquoted(self):
        self.assertEqual(
            zh._unquote_git_path('"b/caf\\303\\251.cs"'), "b/café.cs")

    def test_parse_diff_hunks(self):
        out = ("diff --git a/a.cs b/a.cs\n+++ b/a.cs\n"
               "@@ -1,2 +1,3 @@\n+line\n+++ b/deleted.cs\n"
               "@@ -1,2 +0,0 @@\n")
        changed = zh._parse_diff_hunks(out)
        self.assertEqual(changed["a.cs"], {1, 2, 3})
        self.assertEqual(changed["deleted.cs"], set())

    def test_changed_lines_git_failure(self):
        with mock.patch.object(zh, "run", return_value=(1, "fatal")):
            self.assertEqual(zh._changed_lines(True), {})

    def test_changed_lines_worktree_adds_untracked(self):
        self.write("new.cs", "a\nb\n")

        def fake_run(cmd, **kw):
            if "diff" in cmd:
                return 0, "+++ b/tracked.cs\n@@ -0,0 +5 @@\n"
            return 0, "new.cs\n"

        with mock.patch.object(zh, "run", side_effect=fake_run):
            changed = zh._changed_lines(False)
        self.assertEqual(changed["tracked.cs"], {5})
        self.assertEqual(changed["new.cs"], {1, 2})

    def test_materialize_index_skips_unreadable(self):
        def fake_proc(cmd, **kw):
            if cmd[-1] == ":good.cs":
                return mock.Mock(returncode=0, stdout=b"content\n")
            return mock.Mock(returncode=1, stdout=b"")

        with mock.patch.object(zh.subprocess, "run",
                               side_effect=fake_proc):
            root, kept = zh._materialize_index(
                {"good.cs": {1}, "gone.cs": {2}})
        self.assertEqual(kept, {"good.cs": {1}})
        self.assertEqual(
            (pathlib.Path(root) / "good.cs").read_bytes(), b"content\n")

    def test_materialize_index_preserves_bytes(self):
        # Regression: text-mode export stripped the final newline,
        # locale-decoded UTF-8 Arabic, and CRLF-translated on Windows,
        # so staged chars failed every commit there.
        raw = "line one\n\u0633\u0644\u0627\u0645\n".encode()

        def fake_proc(cmd, **kw):
            return mock.Mock(returncode=0, stdout=raw)

        with mock.patch.object(zh.subprocess, "run",
                               side_effect=fake_proc):
            root, kept = zh._materialize_index({"a.cs": {1, 2}})
        self.assertEqual(kept, {"a.cs": {1, 2}})
        self.assertEqual((pathlib.Path(root) / "a.cs").read_bytes(), raw)

    def test_write_temp_json_roundtrip(self):
        name = zh._write_temp_json({"a.cs": [1, 2]})
        self.addCleanup(pathlib.Path(name).unlink, missing_ok=True)
        self.assertEqual(json.loads(pathlib.Path(name).read_text(
            encoding="utf-8")), {"a.cs": [1, 2]})

    def test_diff_scope_whole_file_config(self):
        with mock.patch.dict(zh.ZH_CONFIG, {"hook_scope": "whole-file"}):
            self.assertFalse(zh._diff_scope_active(args(staged=True)))
        with mock.patch.dict(zh.ZH_CONFIG, {}, clear=True):
            self.assertTrue(zh._diff_scope_active(args(staged=True)))
            self.assertFalse(zh._diff_scope_active(args()))

    def test_classify_format_diagnostics(self):
        out = ("C:/repo/src/A.cs(3,1): error WHITESPACE: fix\n"
               "C:/repo/src/A.cs(9,1): error WHITESPACE: fix\n"
               "error MSB1003: specify a project\n")
        blocking, pre = zh._classify_format_diagnostics(
            out, {"src/A.cs": {3}})
        self.assertEqual(blocking, 2)  # changed-line + unparsed error
        self.assertEqual(pre, 1)

    def test_format_dotnet_diff_scope_downgrades(self):
        out = "C:/repo/A.cs(9,1): error WHITESPACE: fix\n"
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/dotnet"), \
                mock.patch.object(zh, "_has_dotnet_project", return_value=True), \
                mock.patch.object(zh, "run", return_value=(1, out)), \
                mock.patch.object(zh, "_diff_scope_active", return_value=True), \
                mock.patch.object(zh, "_changed_lines",
                                  return_value={"A.cs": {3}}):
            self.assertEqual(zh._format_dotnet(args()), ("dotnet-format", 0))

    def test_format_dotnet_blocking_stays(self):
        out = "C:/repo/A.cs(3,1): error WHITESPACE: fix\n"
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/dotnet"), \
                mock.patch.object(zh, "_has_dotnet_project", return_value=True), \
                mock.patch.object(zh, "run", return_value=(1, out)), \
                mock.patch.object(zh, "_diff_scope_active", return_value=True), \
                mock.patch.object(zh, "_changed_lines",
                                  return_value={"A.cs": {3}}):
            self.assertEqual(zh._format_dotnet(args()), ("dotnet-format", 1))

    def test_check_chars_diff_scope_staged(self):
        seen = {}

        def fake_run(cmd, **kw):
            seen["cmd"] = cmd
            return 0, "chars: ok"

        with mock.patch.object(zh, "staged_files", return_value=["a.cs"]), \
                mock.patch.object(zh, "_diff_scope_active", return_value=True), \
                mock.patch.object(zh, "_changed_lines",
                                  return_value={"a.cs": {2}}), \
                mock.patch.object(zh, "_materialize_index",
                                  return_value=(self.tmp, {"a.cs": {2}})), \
                mock.patch.object(zh, "run", side_effect=fake_run):
            outcome = zh.check_chars(args(staged=True))
        self.assertEqual(outcome["status"], "pass")
        self.assertIn("--changed-lines-file", seen["cmd"])

    def test_materialize_index_ignores_autocrlf(self):
        seen = {}

        def fake_proc(cmd, **kw):
            seen["cmd"] = cmd
            return mock.Mock(returncode=0, stdout=b"one\ntwo\n")

        with mock.patch.object(zh.subprocess, "run",
                               side_effect=fake_proc):
            root, kept = zh._materialize_index({"a.cs": {1}})
        self.assertIn("core.autocrlf=false", seen["cmd"])
        self.assertIn("core.eol=lf", seen["cmd"])
        self.assertEqual(seen["cmd"][-2:], ["show", ":a.cs"])
        self.assertEqual(
            (pathlib.Path(root) / "a.cs").read_bytes(), b"one\ntwo\n")
        self.assertEqual(kept, {"a.cs": {1}})

    def test_check_chars_staged_whole_file_uses_index(self):
        # Whole-file scope must still export the index byte-exact:
        # working-tree targets carry CRLF under autocrlf checkout
        # even when the staged blob is LF (false ST-FMT-16).
        seen = {}

        def fake_run(cmd, **kw):
            seen["cmd"] = cmd
            return 0, "chars: ok"

        with mock.patch.object(zh, "staged_files", return_value=["a.cs"]), \
                mock.patch.object(zh, "_diff_scope_active",
                                  return_value=False), \
                mock.patch.object(zh, "_materialize_index",
                                  return_value=(self.tmp, {"a.cs": set()})), \
                mock.patch.object(zh, "run", side_effect=fake_run):
            outcome = zh.check_chars(args(staged=True))
        self.assertEqual(outcome["status"], "pass")
        self.assertIn(str(pathlib.Path(self.tmp) / "a.cs"), seen["cmd"])
        self.assertNotIn("a.cs", seen["cmd"])
        self.assertNotIn("--changed-lines-file", seen["cmd"])

    def test_check_chars_staged_no_head_uses_index(self):
        # Fresh repo: no changed-line map, but staged content still
        # comes from the index, checked whole-file.
        seen = {}

        def fake_run(cmd, **kw):
            seen["cmd"] = cmd
            return 0, "chars: ok"

        with mock.patch.object(zh, "staged_files", return_value=["a.cs"]), \
                mock.patch.object(zh, "_diff_scope_active",
                                  return_value=True), \
                mock.patch.object(zh, "_changed_lines", return_value={}), \
                mock.patch.object(zh, "_materialize_index",
                                  return_value=(self.tmp, {"a.cs": set()})), \
                mock.patch.object(zh, "run", side_effect=fake_run):
            outcome = zh.check_chars(args(staged=True))
        self.assertEqual(outcome["status"], "pass")
        self.assertIn(str(pathlib.Path(self.tmp) / "a.cs"), seen["cmd"])
        self.assertNotIn("--changed-lines-file", seen["cmd"])

    def test_materialize_index_real_git_autocrlf(self):
        # Real git: CRLF working tree, LF index blob under
        # core.autocrlf=true; the export must be the LF blob bytes.
        import subprocess
        git_exe = zh.shutil.which("git")
        if not git_exe:
            self.skipTest("git not available")

        def git(*argv):
            subprocess.run([git_exe, *argv], cwd=self.tmp, check=True,
                           capture_output=True)

        git("init", "-q")
        (pathlib.Path(self.tmp) / "a.cs").write_bytes(b"one\r\ntwo\r\n")
        git("-c", "core.autocrlf=true", "add", "a.cs")
        root, kept = zh._materialize_index({"a.cs": {1, 2}})
        self.assertEqual(kept, {"a.cs": {1, 2}})
        self.assertEqual(
            (pathlib.Path(root) / "a.cs").read_bytes(), b"one\ntwo\n")


class HealthVsBaseTests(ZhTestCase):
    def _script(self):
        return pathlib.Path(self.tmp) / "health.py"

    def test_vs_base_errors_fail(self):
        with mock.patch.object(zh, "_changed_pins_vs_base",
                               return_value=(None, 0, "HEAD", True,
                                             ["props (bad)"], "")):
            outcome = zh._health_vs_base(self._script(), args())
        self.assertEqual(outcome["status"], "fail")

    def test_vs_base_no_pin_files_falls_through(self):
        with mock.patch.object(zh, "_changed_pins_vs_base",
                               return_value=(None, 0, "HEAD", True, [], "")):
            self.assertIsNone(zh._health_vs_base(self._script(), args()))

    def test_vs_base_unchanged_skips(self):
        with mock.patch.object(zh, "_changed_pins_vs_base",
                               return_value=([], 3, "abc123", False, [], "")), \
                mock.patch.object(zh, "_npm_changed_vs_base",
                                  return_value=[]):
            outcome = zh._health_vs_base(self._script(), args())
        self.assertEqual(outcome["status"], "skip")
        self.assertIn("3 baseline pin(s)", outcome["detail"])

    def test_vs_base_drift_fails_pass(self):
        with mock.patch.object(zh, "_changed_pins_vs_base",
                               return_value=([("A", "1.0"), ("A", "2.0")],
                                             2, "abc123", False, [],
                                             "a (1.0, 2.0)")), \
                mock.patch.object(zh, "_npm_changed_vs_base",
                                  return_value=["package.json"]), \
                mock.patch.object(zh, "_health_results",
                                  return_value=("pass", ["ok"])):
            outcome = zh._health_vs_base(self._script(), args())
        self.assertEqual(outcome["status"], "fail")
        self.assertIn("version drift", outcome["detail"])

    def test_staged_env_restored(self):
        os.environ["ZH_HEALTH_CACHE_ONLY"] = "0"
        self.addCleanup(os.environ.pop, "ZH_HEALTH_CACHE_ONLY", None)
        with mock.patch.object(zh, "_changed_pins",
                               return_value=([("A", "1.0")], 1)), \
                mock.patch.object(zh, "_health_results",
                                  return_value=("pass", ["ok"])):
            outcome = zh._health_staged(self._script(),
                                        ["Directory.Packages.props"])
        self.assertEqual(outcome["status"], "pass")
        self.assertEqual(os.environ.get("ZH_HEALTH_CACHE_ONLY"), "0")

    def test_npm_changed_vs_base(self):
        self.write("package.json", "{}")

        def fake_run(cmd, **kw):
            if "diff" in cmd:
                return 1, ""
            return 0, ""

        with mock.patch.object(zh, "run", side_effect=fake_run):
            self.assertEqual(zh._npm_changed_vs_base("HEAD"),
                             ["package.json"])

    def test_changed_pins_vs_base_unreadable(self):
        self.write("Directory.Packages.props", "<Project><bad")
        with mock.patch.object(zh, "_health_base_ref",
                               return_value=("HEAD", True)), \
                mock.patch.object(zh, "run", return_value=(0, "")):
            changed, _t, _b, _d, errors, _drift = \
                zh._changed_pins_vs_base(None)
        self.assertTrue(errors)
        self.assertEqual(changed, [])


if __name__ == "__main__":
    unittest.main()
