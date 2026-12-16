"""Dead-code + duplication gate (zh deadcode, ST-GATE-09).

Unittest style: the CI tool unit-test step runs unittest without
pytest.
"""

import importlib.util
import os
import pathlib
import shutil
import subprocess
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

BLOCK = "".join(f"value_{i} = compute_{i}(seed)\n"
                for i in range(10))


def _args(**overrides):
    base = {"staged": False, "command": "deadcode", "base": None,
            "diff": False}
    base.update(overrides)
    return types.SimpleNamespace(**base)


class DeadcodeGateTests(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.cwd)
        patcher = mock.patch.object(zh, "ZH_CONFIG", {})
        patcher.start()
        self.addCleanup(patcher.stop)
        # Force the built-in AST engine unless a test opts into
        # the vulture path explicitly.
        self.real_vulture = zh._py_deadcode_vulture
        vulture = mock.patch.object(
            zh, "_py_deadcode_vulture", return_value=None)
        vulture.start()
        self.addCleanup(vulture.stop)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def git(self, *argv):
        subprocess.run([shutil.which("git"), *argv], check=True,
                       capture_output=True)

    def init_repo(self):
        self.git("init", "-q")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "Test")

    def commit_all(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "base")

    def test_composite_skips_until_opted_in(self):
        self.write("app.py", "x = 1\n")
        res = zh.check_deadcode(_args(command="check"))
        self.assertEqual(res["status"], "skip")
        self.assertIn("pending decision", res["detail"])

    def test_config_opts_in(self):
        self.write(".slopthreshold/deadcode.json", "{}\n")
        self.write("app.py", "x = 1\n")
        res = zh.check_deadcode(_args(command="check"))
        self.assertEqual(res["status"], "pass")

    def test_unused_private_and_import_warn(self):
        self.write("app.py",
                   "import os\n\n\n"
                   "def _never_called():\n    return 1\n\n\n"
                   "def main():\n    return 2\n")
        res = zh.check_deadcode(_args())
        self.assertEqual(res["status"], "warn")
        self.assertIn("unused import os", res["detail"])
        self.assertIn("unused private _never_called",
                      res["detail"])

    def test_used_private_and_allow_pass(self):
        self.write("app.py",
                   "def _helper():\n    return 1\n\n\n"
                   "def _kept():\n    return 2\n\n\n"
                   "VALUE = _helper()\n")
        self.write(".slopthreshold/deadcode.json",
                   '{"allow": ["_kept"]}\n')
        res = zh.check_deadcode(_args())
        self.assertEqual(res["status"], "pass")

    def test_recursion_alone_is_still_dead(self):
        self.write("app.py",
                   "def _loop(n):\n"
                   "    return _loop(n - 1) if n else 0\n")
        res = zh.check_deadcode(_args())
        self.assertEqual(res["status"], "warn")
        self.assertIn("unused private _loop", res["detail"])

    def test_preexisting_clone_warns_with_locations(self):
        self.init_repo()
        self.write("a.py", BLOCK)
        self.write("b.py", "# copy\n" + BLOCK)
        self.commit_all()
        res = zh.check_deadcode(_args())
        self.assertEqual(res["status"], "warn")
        self.assertIn("clone a.py:1 == b.py:2", res["detail"])

    def test_new_clone_fails(self):
        self.init_repo()
        self.write("a.py", BLOCK)
        self.commit_all()
        self.write("b.py", BLOCK)
        res = zh.check_deadcode(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("new clone", res["detail"])
        self.assertIn("ST-GATE-09", res["detail"])

    def test_min_clone_lines_config(self):
        self.init_repo()
        small = "".join(f"y_{i} = f_{i}()\n" for i in range(5))
        self.write("a.py", small)
        self.write("b.py", small)
        self.commit_all()
        res = zh.check_deadcode(_args())
        self.assertEqual(res["status"], "pass")
        self.write(".slopthreshold/deadcode.json",
                   '{"min_clone_lines": 5}\n')
        res = zh.check_deadcode(_args())
        self.assertEqual(res["status"], "warn")

    def test_bad_config_fails(self):
        self.write("app.py", "x = 1\n")
        self.write(".slopthreshold/deadcode.json",
                   '{"min_clone_lines": 1}\n')
        res = zh.check_deadcode(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("min_clone_lines", res["detail"])

    def test_vulture_engine_when_installed(self):
        self.write("app.py", "def _dead():\n    return 1\n")
        real_run = zh.run

        def fake_run(cmd, cwd=None):
            if "vulture" in cmd[0]:
                return 3, "app.py:1: unused function '_dead' " \
                          "(60% confidence)"
            return real_run(cmd, cwd=cwd)

        with mock.patch.object(zh, "_py_deadcode_vulture",
                               self.real_vulture), \
                mock.patch.object(zh.shutil, "which",
                                  return_value="/usr/bin/vulture"), \
                mock.patch.object(zh, "run", fake_run):
            res = zh.check_deadcode(_args())
        self.assertEqual(res["status"], "warn")
        self.assertIn("unused _dead (vulture)", res["detail"])
        self.assertIn("vulture dead-code scan", res["detail"])

    def test_adopt_group_pending_default_off(self):
        group = zh._feature_group_by_id("deadcode")
        self.assertEqual(group["since"], "2.6.0")
        self.assertFalse(zh._template_decisions("stealth")
                         ["deadcode"])
        self.assertTrue(zh._template_decisions("minimal")
                        ["deadcode"])
        self.assertFalse(zh._legacy_decisions()["deadcode"])
        self.assertEqual(zh._placement("deadcode", "semi-smelly"),
                         "committed")
        self.assertEqual(zh._placement("deadcode", "non-smelly"),
                         "local")


if __name__ == "__main__":
    unittest.main()
