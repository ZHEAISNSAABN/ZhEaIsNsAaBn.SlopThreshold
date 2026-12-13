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
        self.assertEqual(zh._ci_relevant(".github/workflows/ci.yml"), True)
        self.assertEqual(zh._ci_relevant("azure-pipelines.yml"), True)
        self.assertEqual(zh._ci_relevant("src/A.cs"), False)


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
        self.assertEqual(zh._baseline_covers("chars", 10), True)
        self.assertEqual(zh._baseline_covers("chars", 11), False)
        self.assertEqual(zh._baseline_covers("format", 1), False)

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
        self.assertEqual("FAIL chars: 551 CRLF" in err.getvalue(), True)


if __name__ == "__main__":
    unittest.main()
