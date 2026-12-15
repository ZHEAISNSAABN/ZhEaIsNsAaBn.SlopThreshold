"""Local gate stats (zh stats): opt-in recording, local only.

Unittest style: the CI tool unit-test step runs unittest without
pytest.
"""

import contextlib
import importlib.util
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


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


zh = _load("zh")


class StatsTests(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.cwd)
        patcher = mock.patch.object(zh, "ZH_CONFIG", {})
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("ZH_STATS", None)

    def stats_path(self):
        return self.root / ".slopthreshold" / "stats.jsonl"

    def enable(self):
        zh.ZH_CONFIG["stats"] = {"enabled": True}

    def test_recording_off_by_default(self):
        with contextlib.redirect_stdout(io.StringIO()):
            code = zh.emit([zh.result("chars", "pass", "clean")],
                           False)
        self.assertEqual(code, 0)
        self.assertFalse(self.stats_path().exists())

    def test_opt_in_records_gate_and_status_only(self):
        self.enable()
        with contextlib.redirect_stdout(io.StringIO()):
            zh.emit([zh.result("chars", "fail", "secret detail"),
                     zh.result("ci", "pass", "")], False)
        lines = self.stats_path().read_text(
            encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        entries = [json.loads(line) for line in lines]
        self.assertEqual(entries[0]["check"], "chars")
        self.assertEqual(entries[0]["status"], "fail")
        self.assertIn("ts", entries[0])
        self.assertNotIn("detail", entries[0])
        self.assertNotIn("secret", lines[0])

    def test_env_opt_in_and_non_gate_rows_skipped(self):
        os.environ["ZH_STATS"] = "1"
        zh._record_stats([zh.result("doctor-row", "pass", ""),
                          zh.result("tags", "warn", "")])
        lines = self.stats_path().read_text(
            encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["check"], "tags")

    def test_stats_command_counts_and_json(self):
        self.enable()
        zh._record_stats([zh.result("chars", "pass", ""),
                          zh.result("chars", "fail", ""),
                          zh.result("ci", "skip", "")])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = zh.cmd_stats(types.SimpleNamespace(json=True))
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["total"], 3)
        self.assertEqual(payload["gates"]["chars"]["pass"], 1)
        self.assertEqual(payload["gates"]["chars"]["fail"], 1)
        self.assertEqual(payload["gates"]["ci"]["skip"], 1)
        self.assertTrue(payload["enabled"])

    def test_stats_command_empty_names_opt_in(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = zh.cmd_stats(types.SimpleNamespace(json=False))
        self.assertEqual(code, 0)
        self.assertIn("opt in", out.getvalue())
        self.assertIn("never uploaded", out.getvalue())

    def test_invalid_lines_ignored_and_doctor_warns(self):
        self.stats_path().parent.mkdir(parents=True)
        self.stats_path().write_text(
            "not json\n"
            '{"check": "chars", "status": "pass"}\n'
            '{"check": "chars", "status": "bogus"}\n',
            encoding="utf-8")
        counts, invalid = zh._read_stats()
        self.assertEqual(counts["chars"]["pass"], 1)
        self.assertEqual(invalid, 2)
        row = zh._doctor_stats_row()
        self.assertEqual(row["status"], "warn")
        self.assertIn("never uploaded", row["detail"])

    def test_config_shape_rejects_bad_stats(self):
        error = zh._zh_config_shape_error(
            {"stats": {"enabled": "yes"}})
        self.assertIn("stats", error)
        self.assertEqual(
            zh._zh_config_shape_error(
                {"stats": {"enabled": True}}), "")

    def test_stats_log_is_local_state(self):
        self.assertIn(".slopthreshold/stats.jsonl",
                      zh._LOCAL_STATE_PATTERNS)


if __name__ == "__main__":
    unittest.main()
