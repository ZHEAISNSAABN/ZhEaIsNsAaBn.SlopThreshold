"""Drift allowlist discovery: zh drift passes adopter allowlist."""

import importlib.util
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
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


zh = _load("zh")


class DriftAllowlistTests(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self.root = pathlib.Path(tempfile.mkdtemp())
        os.chdir(self.root)

    def tearDown(self):
        os.chdir(self._cwd)

    def _write(self, rel):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")

    def test_root_allowlist_discovered(self):
        self._write("sonar-drift-allowlist.json")
        self.assertEqual(zh._drift_allowlist([]),
                         "sonar-drift-allowlist.json")

    def test_stack_root_allowlist_discovered(self):
        self._write("src/App/sonar-drift-allowlist.json")
        found = zh._drift_allowlist([])
        self.assertTrue(found.endswith("sonar-drift-allowlist.json"))
        self.assertIn("src", found)

    def test_explicit_allowlist_wins(self):
        self._write("sonar-drift-allowlist.json")
        self.assertIsNone(zh._drift_allowlist(
            ["--allowlist", "custom.json"]))

    def test_none_when_absent(self):
        self.assertIsNone(zh._drift_allowlist([]))

    def test_check_drift_passes_allowlist(self):
        self._write(".editorconfig")
        self._write("sonar-drift-allowlist.json")
        captured = {}

        def fake_run(cmd):
            captured["cmd"] = cmd
            return 0, "ok"

        with mock.patch.object(zh, "find_tool",
                               return_value="check_sonar_drift.py"), \
                mock.patch.object(zh, "run", fake_run), \
                mock.patch.object(zh, "ZH_CONFIG", {}):
            row = zh.check_drift(types.SimpleNamespace())
        self.assertEqual(row["status"], "pass")
        self.assertIn("--allowlist", captured["cmd"])
        self.assertIn("sonar-drift-allowlist.json", captured["cmd"])


if __name__ == "__main__":
    unittest.main()
