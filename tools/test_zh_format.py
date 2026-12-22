import contextlib
import io
import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh


def _args(**kw):
    base = {"fix": False, "staged": False, "diff": False}
    base.update(kw)
    return types.SimpleNamespace(**base)


class FormatSlice3Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old = os.getcwd()
        os.chdir(self.tmp)

    def tearDown(self):
        os.chdir(self.old)

    def write(self, name, text=""):
        pathlib.Path(name).write_text(text, encoding="utf-8")

    def test_house_style_shape(self):
        self.assertEqual(zh._format_shape_error(
            {"house_style": ["paren-spacing"]}), "")
        self.assertIn("house_style", zh._format_shape_error(
            {"house_style": ["tabs"]}))
        self.assertIn("format must be", zh._format_shape_error([]))

    def test_house_count_paren_and_alignment(self):
        self.write("A.cs", "var x = f( 1 );\nint   count = 1;\n"
                           "var y =  2;\n")
        out = "\n".join(
            f"A.cs({n},1): error WHITESPACE: fix" for n in (1, 2, 3))
        with mock.patch.dict(zh.ZH_CONFIG, {"format": {
                "house_style": ["paren-spacing",
                                "column-alignment"]}}):
            self.assertEqual(zh._house_format_count(out), 3)
        with mock.patch.dict(zh.ZH_CONFIG, {"format": {
                "house_style": ["paren-spacing"]}}):
            self.assertEqual(zh._house_format_count(out), 1)

    def test_house_only_diagnostics_pass(self):
        self.write("App.csproj")
        self.write("A.cs", "var x = f( 1 );\n")
        out = "A.cs(1,1): error WHITESPACE: fix\n"
        with mock.patch.object(zh.shutil, "which",
                               return_value="/usr/bin/dotnet"), \
                mock.patch.object(zh, "_dotnet_sdk_mismatch",
                                  return_value=""), \
                mock.patch.object(zh, "run", return_value=(1, out)), \
                mock.patch.dict(zh.ZH_CONFIG, {"format": {
                    "house_style": ["paren-spacing"]}}):
            self.assertEqual(zh._format_dotnet(_args()),
                             ("dotnet-format", 0))

    def test_failure_prints_diagnostics(self):
        self.write("App.csproj")
        out = "A.cs(3,1): error WHITESPACE: fix\n"
        buf = io.StringIO()
        with mock.patch.object(zh.shutil, "which",
                               return_value="/usr/bin/dotnet"), \
                mock.patch.object(zh, "_dotnet_sdk_mismatch",
                                  return_value=""), \
                mock.patch.object(zh, "run", return_value=(1, out)), \
                mock.patch.dict(zh.ZH_CONFIG, {}, clear=True), \
                contextlib.redirect_stdout(buf):
            self.assertEqual(zh._format_dotnet(_args()),
                             ("dotnet-format", 1))
        self.assertIn("A.cs(3,1)", buf.getvalue())

    def test_dotnet_missing_warns_not_skips(self):
        self.write("App.csproj")
        with mock.patch.object(zh.shutil, "which",
                               return_value=None):
            name, code = zh._format_dotnet(_args())
        self.assertEqual((name, code),
                         ("dotnet-format-not-installed", 0))
        with mock.patch.object(
                zh, "_format_dotnet",
                return_value=("dotnet-format-not-installed", 0)), \
                mock.patch.object(zh, "_format_prettier",
                                  return_value=[]):
            self.assertEqual(zh.check_format(_args())["status"],
                             "warn")

    def test_sdk_mismatch_named(self):
        self.write("App.csproj",
                   "<TargetFramework>net10.0</TargetFramework>")
        with mock.patch.object(zh, "_installed_dotnet_majors",
                               return_value=[8]):
            detail = zh._dotnet_sdk_mismatch()
        self.assertIn(".NET 10", detail)
        self.assertIn("setup-dotnet 10.x", detail)
        with mock.patch.object(zh, "_installed_dotnet_majors",
                               return_value=[10]):
            self.assertEqual(zh._dotnet_sdk_mismatch(), "")

    def test_required_major_global_json(self):
        self.write("global.json",
                   '{"sdk": {"version": "10.0.100"}}')
        self.assertEqual(zh._required_dotnet_major(), 10)

    def test_adopt_baseline_warns_without_dotnet(self):
        self.write("App.csproj")
        buf = io.StringIO()
        with mock.patch.object(zh.shutil, "which",
                               return_value=None), \
                mock.patch.object(zh, "find_tool",
                                  return_value=None), \
                contextlib.redirect_stdout(buf):
            zh._adopt_baseline_step(pathlib.Path(), False)
        self.assertIn("no format baseline", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
