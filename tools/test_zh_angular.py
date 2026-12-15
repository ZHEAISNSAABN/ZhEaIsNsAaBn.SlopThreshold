import io
import pathlib
import sys
import tempfile
import typing
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))

import zh

ROOT = pathlib.Path(__file__).resolve().parent.parent


class Args:
    hook_files: typing.ClassVar = []
    context = True


class TestAngularPack(unittest.TestCase):
    def _context(self, name, content):
        p = pathlib.Path(tempfile.mkdtemp()) / name
        p.write_text(content, encoding="utf-8")
        a = Args()
        a.hook_files = [str(p)]
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            self.assertEqual(zh.hook(a), 0)
        return buf.getvalue()

    def test_context_prints_angular_rule_ids_for_ts(self):
        out = self._context("a.component.ts", "export class A {}\n")
        self.assertIn("ST-NG-03", out)
        self.assertIn("ST-NG-07", out)

    def test_context_prints_angular_rule_ids_for_html(self):
        out = self._context("a.component.html", "<p>hi</p>\n")
        self.assertIn("ST-NG-06", out)
        self.assertIn("ST-NG-11", out)

    def test_reference_carries_rule_ids(self):
        ref = (ROOT / "skill/slopthreshold_review/references/angular.md")
        text = ref.read_text(encoding="utf-8")
        for needle in ("## ST-NG-02 Standalone components",
                       "## ST-NG-03 OnPush change detection",
                       "## ST-NG-07 Subscriptions and RxJS",
                       "## ST-NG-11 Security"):
            self.assertIn(needle, text)

    def test_guide_carries_angular_section(self):
        guide = (ROOT / "docs/style-guide.md").read_text(encoding="utf-8")
        self.assertIn("## 35. Angular", guide)
        self.assertIn("ST-NG-13", guide)


if __name__ == "__main__":
    unittest.main()
