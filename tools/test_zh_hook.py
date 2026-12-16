import io
import json
import pathlib
import sys
import tempfile
import typing
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))

import zh


class Args:
    hook_files: typing.ClassVar = []
    context = False


class TestHook(unittest.TestCase):
    def _file(self, name, content):
        d = tempfile.mkdtemp()
        p = pathlib.Path(d) / name
        p.write_text(content, encoding="utf-8")
        return str(p)

    def test_clean_file_exits_zero(self):
        f = self._file("a.cs", "public class A {}\n")
        a = Args()
        a.hook_files = [f]
        self.assertEqual(zh.hook(a), 0)

    def test_chars_allow_glob_exempts_hook_file(self):
        # zh.json chars_allow (e.g. an Arabic catalog override) must reach
        # the hook's chars check, not just the composite check.
        arabic = "".join(chr(c) for c in (0x645, 0x631, 0x62D, 0x628, 0x627))
        f = self._file("ar.cs", f'var s = "{arabic}";\n')
        a = Args()
        a.hook_files = [f]
        with mock.patch.object(zh, "ZH_CONFIG", {"chars_allow": ["**/ar.cs"]}):
            self.assertEqual(zh.hook(a), 0)
        with mock.patch.object(zh, "ZH_CONFIG", {}):
            self.assertEqual(zh.hook(a), 2)

    def test_smart_quote_exits_two(self):
        f = self._file("a.cs", 'var s = \u201chi\u201d;\n')
        a = Args()
        a.hook_files = [f]
        with mock.patch.object(zh, "find_tool", return_value=pathlib.Path(
                __file__).resolve().parent.parent / "tools" / "check_characters.py"):
            self.assertEqual(zh.hook(a), 2)

    def test_context_prints_rules(self):
        f = self._file("ci.yml", "name: CI\n")
        a = Args()
        a.hook_files = [f]
        a.context = True
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            self.assertEqual(zh.hook(a), 0)
        self.assertIn("ST-CI-01", buf.getvalue())

    def test_context_prints_python_rule_ids(self):
        f = self._file("a.py", "x = 1\n")
        a = Args()
        a.hook_files = [f]
        a.context = True
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            self.assertEqual(zh.hook(a), 0)
        self.assertIn("ST-PY-03", buf.getvalue())
        self.assertIn("ST-PY-06", buf.getvalue())

    def test_claude_payload_parsing(self):
        payload = json.dumps({"tool_input": {"file_path": "/tmp/x.cs"}})
        a = Args()
        a.hook_files = []
        with mock.patch("sys.stdin", io.StringIO(payload)):
            self.assertEqual(zh.hook_files(a), ["/tmp/x.cs"])


if __name__ == "__main__":
    unittest.main()
