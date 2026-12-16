"""API breaking-change diff (zh api-diff, ST-API-10).

Unittest style: the CI tool unit-test step runs unittest without
pytest.
"""

import importlib.util
import os
import pathlib
import subprocess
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

PY_V1 = '''"""Lib."""

__all__ = ["Widget", "make_widget", "LIMIT"]

LIMIT = 10


def make_widget(name, size=1):
    return Widget(name, size)


class Widget:
    def __init__(self, name, size=1):
        self.name = name

    def render(self, width):
        return width

    def _hidden(self):
        return None
'''

CS_V1 = """namespace Demo;

public class Widget
{
    public Widget(string name) { }
    public string Name { get; set; }
    public int Render(int width) => width;
    private void Hidden() { }
}

public interface IWidget
{
    int Render(int width);
}
"""


class ApiDiffTests(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.cwd = os.getcwd()
        os.chdir(self.root)
        self._git("init", "-q", "-b", "Dev")
        self._git("config", "user.email", "t@example.com")
        self._git("config", "user.name", "Test")

    def tearDown(self):
        os.chdir(self.cwd)

    def _git(self, *args):
        # git from PATH in tests, like the tool itself
        subprocess.run(["git", *args], check=True,  # noqa: S607
                       capture_output=True, text=True)

    def _write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _commit_all(self, message="base"):
        self._git("add", "-A")
        self._git("commit", "-q", "-m", message)

    def _run(self, command="api-diff"):
        return zh.check_api_diff(types.SimpleNamespace(
            staged=False, base="HEAD", command=command))

    def test_additions_and_optional_param_pass(self):
        self._write("src/lib.py", PY_V1)
        self._commit_all()
        self._write("src/lib.py", PY_V1.replace(
            "def make_widget(name, size=1):",
            "def make_widget(name, size=1, color='red'):")
            + "\n\ndef extra():\n    return 1\n")
        res = self._run()
        self.assertEqual(res["status"], "pass", res["detail"])

    def test_removed_python_member_fails(self):
        self._write("src/lib.py", PY_V1)
        self._commit_all()
        self._write("src/lib.py", PY_V1.replace(
            "    def render(self, width):\n        return width\n",
            ""))
        res = self._run()
        self.assertEqual(res["status"], "fail")
        self.assertIn("lib.Widget.render removed", res["detail"])

    def test_required_param_and_rename_fail(self):
        self._write("src/lib.py", PY_V1)
        self._commit_all()
        self._write("src/lib.py", PY_V1.replace(
            "def make_widget(name, size=1):",
            "def make_widget(title, size, depth):"))
        res = self._run()
        self.assertEqual(res["status"], "fail")
        self.assertIn("make_widget signature changed", res["detail"])

    def test_major_bump_covers_break(self):
        self._write("VERSION", "1.4.0\n")
        self._write("src/lib.py", PY_V1)
        self._commit_all()
        self._write("VERSION", "2.0.0\n")
        self._write("src/lib.py", "LIMIT = 10\n")
        res = self._run()
        self.assertEqual(res["status"], "pass", res["detail"])
        self.assertIn("major version step", res["detail"])

    def test_zero_major_minor_bump_covers_break(self):
        self._write("pyproject.toml",
                    '[project]\nname = "x"\nversion = "0.4.0"\n')
        self._write("lib.py", PY_V1)
        self._commit_all()
        self._write("pyproject.toml",
                    '[project]\nname = "x"\nversion = "0.5.0"\n')
        self._write("lib.py", "LIMIT = 10\n")
        self.assertEqual(self._run()["status"], "pass")

    def test_breaking_note_must_change_and_name_members(self):
        self._write(".slopthreshold/breaking-changes.md",
                    "# Breaking\n\n- Widget.render removed\n")
        self._write("src/lib.py", PY_V1)
        self._commit_all()
        broken = PY_V1.replace(
            "    def render(self, width):\n        return width\n",
            "")
        self._write("src/lib.py", broken)
        # Stale note from a previous release excuses nothing.
        self.assertEqual(self._run()["status"], "fail")
        self._write(".slopthreshold/breaking-changes.md",
                    "# Breaking\n\n- lib.Widget.render removed; "
                    "use draw instead\n")
        res = self._run()
        self.assertEqual(res["status"], "pass", res["detail"])

    def test_csharp_removal_and_signature_change_fail(self):
        self._write("src/Widget.cs", CS_V1)
        self._commit_all()
        self._write("src/Widget.cs", CS_V1.replace(
            "    public int Render(int width) => width;\n",
            "    public long Render(int width) => width;\n"))
        res = self._run()
        self.assertEqual(res["status"], "fail")
        self.assertIn("Demo.Widget.Render(int) signature changed",
                      res["detail"])

    def test_csharp_addition_passes_interface_graded(self):
        self._write("src/Widget.cs", CS_V1)
        self._commit_all()
        self._write("src/Widget.cs", CS_V1.replace(
            "    int Render(int width);\n",
            "    int Render(int width);\n"
            "    int Draw(int width);\n"))
        self.assertEqual(self._run()["status"], "pass")
        self._write("src/Widget.cs", CS_V1.replace(
            "    int Render(int width);\n", ""))
        res = self._run()
        self.assertEqual(res["status"], "fail")
        self.assertIn("Demo.IWidget.Render(int) removed",
                      res["detail"])

    def test_composite_skips_until_opted_in(self):
        self._write("lib.py", PY_V1)
        self._commit_all()
        self._write("lib.py", "LIMIT = 10\n")
        res = self._run(command="pr")
        self.assertEqual(res["status"], "skip")
        self._write(".slopthreshold/api-diff.json", "{}\n")
        self.assertEqual(self._run(command="pr")["status"], "fail")

    def test_deleted_file_and_test_files(self):
        self._write("lib.py", PY_V1)
        self._write("tests/test_lib.py", "def helper():\n    pass\n")
        self._commit_all()
        (self.root / "tests/test_lib.py").unlink()
        self.assertEqual(self._run()["status"], "pass")
        (self.root / "lib.py").unlink()
        res = self._run()
        self.assertEqual(res["status"], "fail")
        self.assertIn("lib.make_widget removed", res["detail"])

    def test_bad_config_fails(self):
        self._write(".slopthreshold/api-diff.json",
                    '{"breaking_note": "../outside.md"}\n')
        self._write("lib.py", PY_V1)
        self._commit_all()
        self._write("lib.py", PY_V1 + "\n")
        res = self._run()
        self.assertEqual(res["status"], "fail")
        self.assertIn("repo-relative", res["detail"])


if __name__ == "__main__":
    unittest.main()
