import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh

PROPS = ('<Project><ItemGroup>'
         '<PackageVersion Include="Serilog" Version="3.0.0" />'
         '<PackageVersion Include="Refit" Version="7.0.0" />'
         '</ItemGroup></Project>\n')


def _args(**kw):
    base = {"diff": True, "staged": False, "base": None,
            "full": False}
    base.update(kw)
    return types.SimpleNamespace(**base)


class HealthDepsDiffScopeTests(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name)
        os.chdir(self.root)
        git = shutil.which("git")
        subprocess.run([git, "init", "-q"], check=True)
        subprocess.run([git, "config", "user.email", "a@b.c"],
                       check=True)
        subprocess.run([git, "config", "user.name", "a"], check=True)
        (self.root / "sub").mkdir()
        (self.root / "sub" / "Directory.Packages.props").write_text(
            PROPS, encoding="utf-8")
        (self.root / "sub" / "app.cs").write_text(
            "class App {}\n", encoding="utf-8")
        subprocess.run([git, "add", "-A"], check=True)
        subprocess.run([git, "commit", "-qm", "base"], check=True)

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def test_nested_unchanged_pins_not_changed_vs_head(self):
        changed, total, _b, _d, errors, _drift = \
            zh._changed_pins_vs_base("HEAD")
        self.assertEqual(errors, [])
        self.assertEqual(changed, [])
        self.assertEqual(total, 2)

    def test_windows_separator_pin_path_reads_base(self):
        # On Windows discovery yields backslash paths; git show
        # HEAD:sub\file fails, so every pin looked changed/new.
        outcome = zh._pins_vs_base_file(
            "sub\\Directory.Packages.props", "HEAD", {}, {})
        self.assertFalse(isinstance(outcome, str))
        new_pins, old_pins = outcome
        self.assertEqual(new_pins, old_pins)
        self.assertEqual(len(old_pins), 2)

    def test_discovered_paths_use_forward_slashes(self):
        found = zh._discover_files("Directory.Packages.props")
        self.assertEqual(found, ["sub/Directory.Packages.props"])

    def test_nuget_admission_unchanged_nested_pins(self):
        problems, notes = zh._nuget_admission("HEAD")
        self.assertEqual(problems, [])
        self.assertEqual(notes, [])

    def test_health_diff_skips_without_manifest_change(self):
        (self.root / "sub" / "app.cs").write_text(
            "class App { int X; }\n", encoding="utf-8")
        with mock.patch.object(
                zh, "_health_results",
                side_effect=AssertionError("graded pins")):
            outcome = zh.check_health(_args())
        self.assertEqual(outcome["status"], "skip")
        self.assertIn("no manifest", outcome["detail"])

    def test_deps_diff_skips_without_manifest_change(self):
        (self.root / "sub" / "app.cs").write_text(
            "class App { int X; }\n", encoding="utf-8")
        with mock.patch.object(
                zh, "_package_admission",
                side_effect=AssertionError("admitted packages")):
            outcome = zh.check_deps(_args())
        self.assertEqual(outcome["status"], "skip")
        self.assertIn("no manifest", outcome["detail"])


if __name__ == "__main__":
    unittest.main()
