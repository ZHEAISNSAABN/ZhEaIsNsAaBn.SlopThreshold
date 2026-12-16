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


class PinFeedFilteringTests(unittest.TestCase):
    def _context(self, referenced=(), pack_refs=(), house=False):
        zh._ADOPT_CONTEXT.update({
            "referenced": {r.lower() for r in referenced},
            "pack_refs": {r.lower() for r in pack_refs},
            "house_mode": house, "neutral": False, "set": True})
        self.addCleanup(zh._ADOPT_CONTEXT.update,
                        {"referenced": set(), "pack_refs": set(),
                         "house_mode": False, "neutral": False, "set": False})

    def test_house_pin_skipped_outside_house_mode(self):
        self._context(referenced={"Serilog"})
        existing = b"<Project>\n</Project>\n"
        incoming = (b"<Project><ItemGroup>"
                    b'<PackageVersion Include="ZhEaIsNsAaBn.LayerResponse" Version="0.9.0" />'
                    b'<PackageVersion Include="Serilog" Version="4.0.0" />'
                    b'<PackageVersion Include="Unreferenced" Version="1.0.0" />'
                    b"</ItemGroup></Project>")
        merged, notes = zh._merge_packages_props(existing, incoming)
        text = merged.decode()
        self.assertIn("Serilog", text)
        self.assertNotIn("LayerResponse", text)
        self.assertNotIn("Unreferenced", text)
        self.assertTrue(any("house package skipped" in n for n in notes))

    def test_house_pin_added_in_house_mode(self):
        self._context(house=True)
        merged, _notes = zh._merge_packages_props(
            b"<Project>\n</Project>\n",
            b'<Project><PackageVersion Include="ZhEaIsNsAaBn.LayerResponse" Version="0.9.0" /></Project>')
        self.assertIn("LayerResponse", merged.decode())

    def test_nuget_merge_preserves_sources_and_skips_brand_feed(self):
        self._context()
        existing = (b'<configuration><packageSources>'
                    b'<add key="acig" value="https://pkgs.dev.azure.com/acig/feed" />'
                    b'</packageSources></configuration>')
        incoming = (b'<configuration><packageSources>'
                    b'<add key="github" value="https://nuget.pkg.github.com/ZHEAISNSAABN/index.json" />'
                    b'<add key="nuget.org" value="https://api.nuget.org/v3/index.json" />'
                    b'</packageSources></configuration>')
        merged, notes = zh._merge_nuget_config(existing, incoming)
        text = merged.decode()
        self.assertIn("pkgs.dev.azure.com", text)
        self.assertIn("api.nuget.org", text)
        self.assertNotIn("nuget.pkg.github.com", text)
        self.assertTrue(any("brand feed skipped" in n for n in notes))


class AdoptTests(unittest.TestCase):
    def _adopt(self, pip, **kw):
        tmp = tempfile.mkdtemp()
        source = _fake_pack_source(pathlib.Path(tmp) / "packs")
        target = pathlib.Path(tmp) / "repo"
        target.mkdir()
        old_cwd = os.getcwd()
        os.chdir(target)
        self.addCleanup(os.chdir, old_cwd)
        args = types.SimpleNamespace(kind="library", pip=pip, **kw)
        with mock.patch.object(zh, "pack_source", return_value=source), \
             mock.patch.object(zh, "_zh_version", return_value="2.1.0.dev99"):
            rc = zh.adopt(args)
        self.assertEqual(rc, 0)
        return target

    def test_pip_model_pins_instead_of_copying(self):
        target = self._adopt(pip=True, template="full", smell="smelly")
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


class BuildPropsMergeTests(unittest.TestCase):
    def test_merge_never_forces_framework_or_test_identity(self):
        existing = b"<Project>\n  <PropertyGroup>\n    <Nullable>enable</Nullable>\n  </PropertyGroup>\n</Project>\n"
        incoming = (b"<Project><PropertyGroup>"
                    b"<TargetFramework>net10.0</TargetFramework>"
                    b"<IsTestProject>true</IsTestProject>"
                    b"<LangVersion>latest</LangVersion>"
                    b"</PropertyGroup></Project>")
        merged, notes = zh._merge_build_props(existing, incoming)
        text = merged.decode()
        self.assertNotIn("TargetFramework", text)
        self.assertNotIn("IsTestProject", text)
        self.assertIn("<LangVersion>latest</LangVersion>", text)
        self.assertTrue(any("TargetFramework" in n for n in notes))

    def test_conditional_group_stays_conditional(self):
        existing = b"<Project>\n</Project>\n"
        incoming = (b'<Project><PropertyGroup Condition="\'$(IsTestProject)\' == \'true\'">'
                    b"<GenerateDocumentationFile>false</GenerateDocumentationFile>"
                    b"</PropertyGroup></Project>")
        merged, _notes = zh._merge_build_props(existing, incoming)
        self.assertIn("Condition=\"'$(IsTestProject)' == 'true'\"",
                      merged.decode())

    def test_strip_identity_props(self):
        data = (b"<Project><PropertyGroup>"
                b"<TargetFramework>net10.0</TargetFramework>"
                b"<Nullable>enable</Nullable>"
                b"</PropertyGroup></Project>")
        text = zh._strip_identity_props(data).decode()
        self.assertNotIn("net10.0", text)
        self.assertIn("Nullable", text)


class IdentityDiscoveryTests(unittest.TestCase):
    def test_repo_declares_identity_from_csproj(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "Lib.csproj").write_text(
                "<Project><PropertyGroup>"
                "<TargetFrameworks>net8.0;net10.0</TargetFrameworks>"
                "</PropertyGroup></Project>", encoding="utf-8")
            self.assertTrue(zh._repo_declares_identity_props(root))

    def test_repo_without_identity_declaration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "Lib.csproj").write_text(
                "<Project><PropertyGroup><Nullable>enable</Nullable>"
                "</PropertyGroup></Project>", encoding="utf-8")
            self.assertFalse(zh._repo_declares_identity_props(root))

    def test_ungrouped_and_existing_properties(self):
        existing = (b"<Project><PropertyGroup>"
                    b"<LangVersion>12</LangVersion>"
                    b"</PropertyGroup></Project>")
        incoming = (b"<Project><LangVersion>latest</LangVersion>"
                    b"<TreatWarningsAsErrors>true</TreatWarningsAsErrors>"
                    b"</Project>")
        merged, notes = zh._merge_build_props(existing, incoming)
        text = merged.decode()
        self.assertIn("<LangVersion>12</LangVersion>", text)
        self.assertNotIn("latest", text)
        self.assertIn("<TreatWarningsAsErrors>true</TreatWarningsAsErrors>",
                      text)
        self.assertTrue(any("added 1" in n for n in notes))
