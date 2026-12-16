"""Complexity gate (zh complexity, ST-GATE-10).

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

BRANCHY = "def branchy(x):\n" + "".join(
    f"    if x == {i}:\n        return {i}\n" for i in range(12))
DEEP = ("def deep(x):\n"
        "    if x:\n"
        "        if x > 1:\n"
        "            if x > 2:\n"
        "                if x > 3:\n"
        "                    if x > 4:\n"
        "                        return 1\n"
        "    return 0\n")
LONG = "def long_fn():\n" + "    x = 1\n" * 85 + "    return x\n"
CS_BRANCHY = ("public class C\n{\n"
              "    public int M(int x)\n    {\n"
              + "".join(f"        if (x == {i}) return {i};\n"
                        for i in range(12))
              + "        return 0;\n    }\n}\n")


def _args(**overrides):
    base = {"staged": False, "command": "complexity",
            "base": None, "diff": False}
    base.update(overrides)
    return types.SimpleNamespace(**base)


class ComplexityGateTests(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.cwd)
        patcher = mock.patch.object(zh, "ZH_CONFIG", {})
        patcher.start()
        self.addCleanup(patcher.stop)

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
        self.write("app.py", BRANCHY)
        res = zh.check_complexity(_args(command="check"))
        self.assertEqual(res["status"], "skip")
        self.assertIn("pending decision", res["detail"])

    def test_config_opts_in_and_small_passes(self):
        self.write(".slopthreshold/complexity.json", "{}\n")
        self.write("app.py", "def small(x):\n    return x + 1\n")
        res = zh.check_complexity(_args(command="check"))
        self.assertEqual(res["status"], "pass")

    def test_new_branchy_function_fails(self):
        self.init_repo()
        self.write("app.py", "x = 1\n")
        self.commit_all()
        self.write("app.py", BRANCHY)
        res = zh.check_complexity(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("branchy", res["detail"])
        self.assertIn("cyclomatic 13 > 10", res["detail"])

    def test_preexisting_warns_untouched(self):
        self.init_repo()
        self.write("app.py", BRANCHY)
        self.commit_all()
        res = zh.check_complexity(_args())
        self.assertEqual(res["status"], "warn")
        self.assertIn("branchy", res["detail"])

    def test_baseline_grandfathers_preexisting(self):
        self.init_repo()
        self.write("app.py", BRANCHY)
        self.write(".slopthreshold/baseline.json",
                   '{"counts": {"complexity": 1}}\n')
        self.commit_all()
        res = zh.check_complexity(_args())
        self.assertEqual(res["status"], "pass")
        self.assertIn("grandfathered", res["detail"])

    def test_baseline_growth_fails(self):
        self.init_repo()
        self.write("app.py", BRANCHY)
        self.write(".slopthreshold/baseline.json",
                   '{"counts": {"complexity": 0}}\n')
        self.commit_all()
        res = zh.check_complexity(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("baseline grew 0 -> 1", res["detail"])

    def test_nesting_and_length_named(self):
        self.write("app.py", DEEP + "\n\n" + LONG)
        res = zh.check_complexity(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("nesting 5 > 4", res["detail"])
        self.assertIn("length", res["detail"])

    def test_nested_branches_do_not_inflate_outer(self):
        inner = "".join(f"        if x == {i}:\n"
                        f"            return {i}\n"
                        for i in range(12))
        self.write("app.py",
                   "def outer(x):\n"
                   "    def inner(x):\n" + inner +
                   "    return inner(x)\n")
        res = zh.check_complexity(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("inner", res["detail"])
        self.assertNotIn("outer", res["detail"])

    def test_allow_and_custom_thresholds(self):
        self.write("app.py", BRANCHY)
        self.write(".slopthreshold/complexity.json",
                   '{"allow": ["branchy"]}\n')
        res = zh.check_complexity(_args())
        self.assertEqual(res["status"], "pass")
        self.write(".slopthreshold/complexity.json",
                   '{"max_cyclomatic": 20}\n')
        res = zh.check_complexity(_args())
        self.assertEqual(res["status"], "pass")

    def test_bad_config_fails(self):
        self.write("app.py", "x = 1\n")
        self.write(".slopthreshold/complexity.json",
                   '{"max_depth": "deep"}\n')
        res = zh.check_complexity(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("max_depth", res["detail"])

    def test_csharp_method_over_threshold(self):
        self.write("C.cs", CS_BRANCHY)
        res = zh.check_complexity(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("C.cs:3 M", res["detail"])
        self.assertIn("cyclomatic", res["detail"])

    def test_adopt_group_registered(self):
        group = zh._feature_group_by_id("complexity")
        self.assertTrue(group)
        self.assertEqual(group["since"], "2.6.0")
        self.assertFalse(group["templates"]["stealth"])
        self.assertTrue(group["templates"]["minimal"])
        self.assertFalse(zh._legacy_decisions()["complexity"])


if __name__ == "__main__":
    unittest.main()
