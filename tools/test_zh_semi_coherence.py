"""Slice 4: semi-smelly coherence (gate files tracked, parity
warning, CI pin rewrite, beta pin trap). Unittest style."""

import importlib.util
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


class SemiCoherenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.cwd = os.getcwd()
        os.chdir(self.root)

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def _prefs(self, features):
        (self.root / "zh.json").write_text(json.dumps({"adopt": {
            "template": "minimal", "smell": "semi-smelly",
            "decided_in": "2.6.1", "features": features}}),
            encoding="utf-8")

    def test_untracked_gate_file_warns(self):
        self._prefs({"python-types": True})
        (self.root / "mypy.ini").write_text("[mypy]\n",
                                            encoding="utf-8")
        with mock.patch.object(zh, "_tracked_paths",
                               return_value=set()):
            row = zh._doctor_contract_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("untracked", row["detail"])
        self.assertIn("mypy.ini", row["detail"])

    def test_ignored_gate_file_gets_negation_guidance(self):
        import shutil
        import subprocess
        subprocess.run([shutil.which("git"), "init", "-q"], cwd=self.root,
                       check=True, capture_output=True)
        self._prefs({"python-types": True, "licenses": True})
        (self.root / "mypy.ini").write_text("[mypy]\n",
                                            encoding="utf-8")
        gate = self.root / ".slopthreshold" / "licenses.json"
        gate.parent.mkdir()
        gate.write_text("{}\n", encoding="utf-8")
        (self.root / ".gitignore").write_text(
            "*.ini\n.slopthreshold/\n", encoding="utf-8")
        with mock.patch.object(zh, "_tracked_paths",
                               return_value=set()):
            row = zh._doctor_contract_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("!mypy.ini", row["detail"])
        # Nested gate file: directory negation must come first,
        # git cannot re-include under an excluded directory.
        self.assertIn("!.slopthreshold/ "
                      "!.slopthreshold/licenses.json",
                      row["detail"])
        self.assertIn("git add -f", row["detail"])

    def test_parity_warning_for_local_props(self):
        self._prefs({})
        (self.root / "Directory.Build.props").write_text(
            "<Project />\n", encoding="utf-8")
        with mock.patch.object(zh, "_tracked_paths",
                               return_value=set()):
            row = zh._doctor_contract_row()
        self.assertEqual(row["status"], "pass")
        self.assertIn("parity warning", row["detail"])

    def test_prune_stale_exclude_lines(self):
        info = self.root / ".git" / "info"
        info.mkdir(parents=True)
        (info / "exclude").write_text(
            "mypy.ini\n.slopthreshold/baseline.json\n",
            encoding="utf-8")
        notes = zh._prune_git_exclude(self.root, ["mypy.ini"])
        self.assertTrue(notes)
        text = (info / "exclude").read_text(encoding="utf-8")
        self.assertNotIn("mypy.ini", text)
        self.assertIn("baseline.json", text)

    def test_rewrite_ci_pins(self):
        workflows = self.root / ".github" / "workflows"
        workflows.mkdir(parents=True)
        (workflows / "quality.yml").write_text(
            "run: pip install slopthreshold==2.6.0 "
            "zheaisnsaabn==2.6.0 && zh check\n",
            encoding="utf-8")
        (self.root / "azure-pipelines-pr.yml").write_text(
            "script: pip install slopthreshold==2.6.0.dev119\n",
            encoding="utf-8")
        changed = zh._rewrite_ci_pins(self.root, "2.6.1")
        self.assertEqual(len(changed), 2)
        self.assertIn("slopthreshold==2.6.1",
                      (workflows / "quality.yml").read_text(
                          encoding="utf-8"))
        self.assertIn("zheaisnsaabn==2.6.1",
                      (workflows / "quality.yml").read_text(
                          encoding="utf-8"))

    def test_update_local_without_req_rewrites_ci_pin(self):
        workflows = self.root / ".github" / "workflows"
        workflows.mkdir(parents=True)
        (workflows / "quality.yml").write_text(
            "run: pip install slopthreshold==2.6.0\n",
            encoding="utf-8")
        args = types.SimpleNamespace(to_version="2.6.1")
        with mock.patch.object(zh, "run", return_value=(1, "")):
            code = zh.cmd_update_local(args)
        self.assertEqual(code, 0)
        self.assertIn("slopthreshold==2.6.1",
                      (workflows / "quality.yml").read_text(
                          encoding="utf-8"))

    def test_pin_row_prerelease_and_ci_skew(self):
        (self.root / zh.REQ_TOOLS_NAME).write_text(
            "slopthreshold==2.6.0.dev119\n", encoding="utf-8")
        workflows = self.root / ".github" / "workflows"
        workflows.mkdir(parents=True)
        (workflows / "quality.yml").write_text(
            "run: pip install slopthreshold==2.6.0\n",
            encoding="utf-8")
        with mock.patch.object(zh, "_global_zh_version",
                               return_value="2.6.1"):
            row = zh._doctor_pin_row()
        self.assertIn("prerelease pin", row["detail"])
        self.assertIn("global zh is 2.6.1", row["detail"])
        self.assertIn("CI workflow pin", row["detail"])


if __name__ == "__main__":
    unittest.main()
