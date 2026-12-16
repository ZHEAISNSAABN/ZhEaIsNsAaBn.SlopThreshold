"""Docs drift (zh docs-drift, ST-GATE-08): mechanically checkable
README/docs claims match reality.

Unittest style: the CI tool unit-test step runs unittest without
pytest.
"""

import importlib.util
import os
import pathlib
import sys
import tempfile
import types
import unittest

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

GUIDE = ("- **ST-GATE-01 [REQUIRED]** one\n"
         "- **ST-FE-I18N-01 [DEFAULT]** two\n")


class DocsDriftTests(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.cwd = os.getcwd()
        os.chdir(self.root)

    def tearDown(self):
        os.chdir(self.cwd)

    def _write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _run(self):
        return zh.check_docs_drift(types.SimpleNamespace(staged=False))

    def test_no_docs_skips(self):
        self.assertEqual(self._run()["status"], "skip")

    def test_matching_claims_pass_for_adopter(self):
        self._write("docs/style-guide.md", GUIDE)
        self._write("VERSION", "2.5.0\n")
        self._write("README.md",
                    "one style guide, 2 rules. Install zh (2.5.0), "
                    "`zh check`, --template stealth --smell smelly\n")
        res = self._run()
        self.assertEqual(res["status"], "pass")
        self.assertNotIn("undocumented", res["detail"])

    def test_undocumented_warns_only_in_zh_own_repo(self):
        self._write("README.md", "`zh check`\n")
        self._write("tools/zh.py", "# zh source\n")
        self._write("pypi/pyproject.toml",
                    '[project]\nname = "slopthreshold"\n')
        res = self._run()
        self.assertEqual(res["status"], "warn")
        self.assertIn("undocumented", res["detail"])

    def test_rule_count_mismatch_fails(self):
        self._write("docs/style-guide.md", GUIDE)
        self._write("README.md", "the style guide has 99 rules\n")
        res = self._run()
        self.assertEqual(res["status"], "fail")
        self.assertIn("claims 99 rules, guide has 2", res["detail"])

    def test_version_stamp_and_pin_mismatch_fail(self):
        self._write("VERSION", "2.5.0\n")
        self._write("README.md",
                    "Install zh (2.4.0); slopthreshold==2.4.0\n")
        res = self._run()
        self.assertEqual(res["status"], "fail")
        self.assertIn("VERSION is 2.5.0", res["detail"])

    def test_unknown_command_and_bad_enums_fail(self):
        self._write("README.md",
                    "`zh frobnicate` --template huge --smell stinky\n")
        res = self._run()
        self.assertEqual(res["status"], "fail")
        self.assertIn("unknown command `zh frobnicate`", res["detail"])
        self.assertIn("--template huge", res["detail"])
        self.assertIn("--smell stinky", res["detail"])

    def test_ruff_rule_count_not_a_guide_claim(self):
        self._write("docs/style-guide.md", GUIDE)
        self._write("docs/adopt.md",
                    "from 59 to 413 rules in Ruff 0.16\n")
        self.assertEqual(self._run()["status"], "pass")


if __name__ == "__main__":
    unittest.main()
