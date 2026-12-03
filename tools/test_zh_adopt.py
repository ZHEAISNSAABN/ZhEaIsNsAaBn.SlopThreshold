"""Coverage for zh adopt: vendored copy model vs the pip pin model.
Unittest style: the CI tool unit-test step runs unittest without pytest."""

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


def _fake_pack_source(root):
    (root / "editorconfig-pack").mkdir(parents=True)
    (root / "editorconfig-pack" / ".editorconfig").write_text("root = true\n", encoding="utf-8")
    hooks = root / "three-layer-wiring" / ".githooks"
    hooks.mkdir(parents=True)
    (hooks / "pre-commit").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    scripts = root / "three-layer-wiring" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "zh.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    (scripts / "install-tools.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    starters = root / "project-guide-starters"
    starters.mkdir(parents=True)
    (starters / "library-STYLE_GUIDE.md").write_text("# Guide\n", encoding="utf-8")
    (root / "tools").mkdir()
    (root / "tools" / "validate_guide_tags.py").write_text("# x\n", encoding="utf-8")
    return root


class AdoptTests(unittest.TestCase):
    def _adopt(self, pip):
        tmp = tempfile.mkdtemp()
        source = _fake_pack_source(pathlib.Path(tmp) / "packs")
        target = pathlib.Path(tmp) / "repo"
        target.mkdir()
        old_cwd = os.getcwd()
        os.chdir(target)
        self.addCleanup(os.chdir, old_cwd)
        args = types.SimpleNamespace(kind="library", pip=pip)
        with mock.patch.object(zh, "pack_source", return_value=source), \
             mock.patch.object(zh, "_zh_version", return_value="2.1.0.dev99"):
            rc = zh.adopt(args)
        self.assertEqual(rc, 0)
        return target

    def test_pip_model_pins_instead_of_copying(self):
        target = self._adopt(pip=True)
        self.assertFalse((target / "tools").exists())
        pin = (target / "requirements-tools.txt").read_text(encoding="utf-8")
        self.assertEqual(pin, "slopthreshold==2.1.0.dev99\n")
        self.assertIn(".venv-tools/", (target / ".gitignore").read_text(encoding="utf-8"))
        self.assertTrue((target / "scripts" / "zh.sh").is_file())
        self.assertTrue((target / "scripts" / "install-tools.sh").is_file())
        self.assertTrue((target / ".githooks" / "pre-commit").is_file())

    def test_vendored_model_still_copies_tools(self):
        target = self._adopt(pip=False)
        self.assertTrue((target / "tools" / "zh.py").is_file())
        self.assertTrue((target / "tools" / "validate_guide_tags.py").is_file())
        self.assertFalse((target / "requirements-tools.txt").exists())
        self.assertTrue((target / "scripts" / "zh.sh").is_file())


class DoctorPinTests(unittest.TestCase):
    def _pin_row(self, req_content, installed):
        tmp = tempfile.mkdtemp()
        old_cwd = os.getcwd()
        os.chdir(tmp)
        self.addCleanup(os.chdir, old_cwd)
        if req_content is not None:
            (pathlib.Path(tmp) / "requirements-tools.txt").write_text(req_content, encoding="utf-8")
        with mock.patch.object(zh, "_zh_version", return_value=installed):
            return zh._doctor_pin_row()

    def test_no_requirements_is_vendored(self):
        row = self._pin_row(None, "2.1.0.dev99")
        self.assertEqual(row["status"], "skip")
        self.assertIn("vendored", row["detail"])

    def test_matching_pin_passes(self):
        row = self._pin_row("slopthreshold==2.1.0.dev99\n", "2.1.0.dev99")
        self.assertEqual(row["status"], "pass")

    def test_stale_pin_skips_with_hint(self):
        row = self._pin_row("slopthreshold==2.1.0.dev1\n", "2.1.0.dev99")
        self.assertEqual(row["status"], "skip")
        self.assertIn("install-tools", row["detail"])


if __name__ == "__main__":
    unittest.main()
