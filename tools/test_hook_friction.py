import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))

import zh


class Args:
    staged = False
    fix = False
    guide = None
    diff = False


class TempCwd(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self._tmp = tempfile.mkdtemp()
        os.chdir(self._tmp)

    def tearDown(self):
        os.chdir(self._cwd)


class TestHookScriptState(TempCwd):
    def test_missing_script(self):
        state, _detail = zh._hook_script_state(pathlib.Path("."))
        self.assertEqual(state, "missing")

    def test_present_script_parses(self):
        scripts = pathlib.Path("scripts")
        scripts.mkdir()
        (scripts / "zh.sh").write_text("#!/usr/bin/env bash\nexit 0\n",
                                       encoding="utf-8")
        state, _detail = zh._hook_script_state(pathlib.Path("."))
        self.assertEqual(state, "current")


class TestStagedRelevance(TempCwd):
    def test_tags_skip_when_no_guide_staged(self):
        args = Args(); args.staged = True
        with mock.patch.object(zh, "staged_files",
                               return_value=["src/A.cs"]):
            row = zh.check_tags(args)
        self.assertEqual(row["status"], "skip")

    def test_ci_skip_when_no_pipeline_staged(self):
        args = Args(); args.staged = True
        with mock.patch.object(zh, "staged_files",
                               return_value=["src/A.cs"]):
            row = zh.check_ci(args)
        self.assertEqual(row["status"], "skip")

    def test_ci_relevant_names(self):
        self.assertTrue(zh._ci_relevant(".github/workflows/ci.yml"))
        self.assertTrue(zh._ci_relevant("azure-pipelines.yml"))
        self.assertFalse(zh._ci_relevant("src/A.cs"))


class TestBaseline(TempCwd):
    def _write_baseline(self, counts):
        path = pathlib.Path(zh.BASELINE_REL)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"version": 1, "counts": counts}),
                        encoding="utf-8")

    def test_chars_error_count(self):
        out = ("ERROR CR/CRLF line endings (ST-FMT-16): 551 in 3 file(s)\n"
               "ERROR missing final newline (ST-FMT-16): 2 in 2 file(s)\n"
               "WARN language (ST-FMT-15): 9 char(s) in 1 file(s)\n")
        self.assertEqual(zh._chars_error_count(out), 553)

    def test_baseline_covers_at_and_under(self):
        self._write_baseline({"chars": 10})
        self.assertTrue(zh._baseline_covers("chars", 10))
        self.assertFalse(zh._baseline_covers("chars", 11))
        self.assertFalse(zh._baseline_covers("format", 1))

    def test_doctor_baseline_row(self):
        self.assertEqual(zh._doctor_baseline_row()["status"], "skip")
        self._write_baseline({"chars": 3})
        self.assertEqual(zh._doctor_baseline_row()["status"], "pass")


class TestArabicProfile(TempCwd):
    def test_detect_and_declare(self):
        arabic = "".join(chr(c) for c in (0x645, 0x631, 0x62D, 0x628, 0x627))
        pathlib.Path("A.cs").write_text(f'var s = "{arabic}";\n',
                                        encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            zh._adopt_language_step(pathlib.Path("."))
        config = json.loads(pathlib.Path("zh.json").read_text(
            encoding="utf-8"))
        self.assertEqual(config["languages"], ["ar"])

    def test_existing_languages_untouched(self):
        arabic = "".join(chr(c) for c in (0x645, 0x631, 0x62D, 0x628, 0x627))
        pathlib.Path("A.cs").write_text(f'var s = "{arabic}";\n',
                                        encoding="utf-8")
        pathlib.Path("zh.json").write_text('{"languages": ["fr"]}\n',
                                           encoding="utf-8")
        zh._adopt_language_step(pathlib.Path("."))
        config = json.loads(pathlib.Path("zh.json").read_text(
            encoding="utf-8"))
        self.assertEqual(config["languages"], ["fr"])


class TestStderrDiagnosability(unittest.TestCase):
    def test_emit_failures_go_to_stderr(self):
        err = io.StringIO()
        rows = [zh.result("chars", "fail", "551 CRLF")]
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = zh.emit(rows, False)
        self.assertEqual(code, 1)
        self.assertTrue("FAIL chars: 551 CRLF" in err.getvalue())



class TestHookScriptStateMore(TempCwd):
    def _script(self, body):
        scripts = pathlib.Path("scripts")
        scripts.mkdir(exist_ok=True)
        (scripts / "zh.sh").write_text(body, encoding="utf-8")

    def test_broken_script_fails(self):
        self._script("if [ ; then\n")
        state, _detail = zh._hook_script_state(pathlib.Path("."))
        self.assertEqual(state, "fail")

    def test_no_bash_skips(self):
        self._script("exit 0\n")
        with mock.patch.object(zh.shutil, "which", return_value=None):
            state, _detail = zh._hook_script_state(pathlib.Path("."))
        self.assertEqual(state, "skip")


class TestStagedRelevanceMore(TempCwd):
    def test_whole_repo_always_relevant(self):
        self.assertTrue(zh._staged_relevant(Args(), lambda n: False))

    def test_tags_run_when_guide_staged(self):
        args = Args(); args.staged = True
        with mock.patch.object(zh, "staged_files",
                               return_value=["docs/STYLE_GUIDE.md"]), \
                mock.patch.object(zh, "find_tool", return_value=None):
            row = zh.check_tags(args)
        self.assertEqual(row["status"], "skip")
        self.assertTrue("validator" in row["detail"])

    def test_ci_relevant_dockerfile_and_github(self):
        self.assertTrue(zh._ci_relevant("Dockerfile"))
        self.assertTrue(zh._ci_relevant("Dockerfile.dev"))
        self.assertTrue(zh._ci_relevant(".github/dependabot.yml"))
        self.assertFalse(zh._ci_relevant("src/app.yaml.cs"))


class TestBaselineMore(TempCwd):
    def test_load_baseline_bad_json(self):
        path = pathlib.Path(zh.BASELINE_REL)
        path.parent.mkdir(parents=True)
        path.write_text("not json", encoding="utf-8")
        self.assertEqual(zh._load_baseline(), {})

    def test_load_baseline_wrong_shape(self):
        path = pathlib.Path(zh.BASELINE_REL)
        path.parent.mkdir(parents=True)
        path.write_text('{"counts": [1]}', encoding="utf-8")
        self.assertEqual(zh._load_baseline(), {})

    def test_chars_verdict_grandfathered(self):
        path = pathlib.Path(zh.BASELINE_REL)
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"counts": {"chars": 5}}),
                        encoding="utf-8")
        out = "ERROR CRLF (ST-FMT-16): 5 in 1 file(s)\nchecked 1 file(s)"
        with redirect_stdout(io.StringIO()):
            row = zh._chars_verdict(Args(), 1, out)
        self.assertEqual(row["status"], "pass")

    def test_chars_verdict_growth_fails(self):
        path = pathlib.Path(zh.BASELINE_REL)
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"counts": {"chars": 5}}),
                        encoding="utf-8")
        out = "ERROR CRLF (ST-FMT-16): 9 in 1 file(s)\nchecked 1 file(s)"
        row = zh._chars_verdict(Args(), 1, out)
        self.assertEqual(row["status"], "fail")

    def test_adopt_baseline_step_writes_and_keeps(self):
        with mock.patch.object(zh, "find_tool",
                               return_value=pathlib.Path("check.py")), \
                mock.patch.object(zh, "run", return_value=(
                    1, "ERROR CRLF (ST-FMT-16): 7 in 2 file(s)")), \
                mock.patch.object(zh.shutil, "which", return_value=None), \
                redirect_stdout(io.StringIO()):
            zh._adopt_baseline_step(pathlib.Path("."), False)
            zh._adopt_baseline_step(pathlib.Path("."), False)
        counts = zh._load_baseline()
        self.assertEqual(counts, {"chars": 7})

    def test_adopt_baseline_step_no_tools_no_file(self):
        with mock.patch.object(zh, "find_tool", return_value=None), \
                mock.patch.object(zh.shutil, "which", return_value=None):
            zh._adopt_baseline_step(pathlib.Path("."), False)
        self.assertFalse(pathlib.Path(zh.BASELINE_REL).exists())

    def test_classify_format_diagnostics(self):
        out = ("src/A.cs(3,1): error IDE0055: fix\n"
               "src/A.cs(9,1): error IDE0055: fix\n"
               "error NU1903: restore failed\n")
        blocking, pre = zh._classify_format_diagnostics(
            out, {"src/A.cs": {3}})
        self.assertEqual(blocking, 2)
        self.assertEqual(pre, 1)


class TestArabicMore(TempCwd):
    def test_no_arabic_no_config(self):
        pathlib.Path("A.cs").write_text("var s = 1;\n", encoding="utf-8")
        zh._adopt_language_step(pathlib.Path("."))
        self.assertFalse(pathlib.Path("zh.json").exists())

    def test_unparseable_config_untouched(self):
        arabic = chr(0x645)
        pathlib.Path("A.cs").write_text(arabic + "\n", encoding="utf-8")
        pathlib.Path("zh.json").write_text("{broken", encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            zh._adopt_language_step(pathlib.Path("."))
        self.assertEqual(pathlib.Path("zh.json").read_text(
            encoding="utf-8"), "{broken")

    def test_detect_skips_vendor_dirs(self):
        vendor = pathlib.Path("node_modules")
        vendor.mkdir()
        (vendor / "A.cs").write_text(chr(0x645) + "\n", encoding="utf-8")
        self.assertFalse(zh._detect_arabic(pathlib.Path(".")))


class TestEmitMore(unittest.TestCase):
    def test_emit_pass_no_stderr(self):
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = zh.emit([zh.result("chars", "pass", "clean")], False)
        self.assertEqual(code, 0)
        self.assertEqual(err.getvalue(), "")

    def test_emit_json_fail(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = zh.emit([zh.result("ci", "fail", "x")], True)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out.getvalue())["verdict"], "fail")

    def test_restart_warning_text(self):
        self.assertTrue("session start" in zh.RESTART_WARNING)


if __name__ == "__main__":
    unittest.main()
