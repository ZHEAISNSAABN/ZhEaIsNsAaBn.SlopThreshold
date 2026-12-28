"""Coverage for zh.json config loading, Ruff lint/hook paths, and the
linear-regex fixes (licence split, PKG_RE). Unittest style: the CI tool
unit-test step runs unittest without pytest."""

import importlib.util
import json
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
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


zh = _load("zh")
health = _load("check_package_health")
tags = _load("validate_guide_tags")


class LoadZhConfigTests(unittest.TestCase):
    def _with_config(self, content):
        tmp = tempfile.mkdtemp()
        tools_dir = pathlib.Path(tmp) / "tools"
        tools_dir.mkdir()
        fake_zh = tools_dir / "zh.py"
        fake_zh.write_text("# placeholder\n", encoding="utf-8")
        if content is not None:
            (pathlib.Path(tmp) / "zh.json").write_text(content, encoding="utf-8")
        old_cwd = os.getcwd()
        os.chdir(tmp)
        self.addCleanup(os.chdir, old_cwd)
        with mock.patch.object(zh, "__file__", str(fake_zh)):
            return zh._load_zh_config()

    def test_valid_config_loads(self):
        cfg = self._with_config(json.dumps({"chars_allow": ["docs/**"], "drift_args": ["--x"]}))
        self.assertEqual(cfg["chars_allow"], ["docs/**"])
        self.assertEqual(cfg["drift_args"], ["--x"])

    def test_invalid_json_returns_empty(self):
        self.assertEqual(self._with_config("{not json"), {})

    def test_bom_config_loads(self):
        # A UTF-8 BOM (Windows editors) must not empty the config.
        cfg = self._with_config("\ufeff" + json.dumps({"chars_allow": ["docs/**"]}))
        self.assertEqual(cfg["chars_allow"], ["docs/**"])

    def test_invalid_json_reports_error_not_silence(self):
        tmp = tempfile.mkdtemp()
        tools_dir = pathlib.Path(tmp) / "tools"
        tools_dir.mkdir()
        fake_zh = tools_dir / "zh.py"
        fake_zh.write_text("# placeholder\n", encoding="utf-8")
        (pathlib.Path(tmp) / "zh.json").write_text("{not json", encoding="utf-8")
        old_cwd = os.getcwd()
        os.chdir(tmp)
        self.addCleanup(os.chdir, old_cwd)
        with mock.patch.object(zh, "__file__", str(fake_zh)):
            config, error, path = zh._zh_config_state()
            row = zh._doctor_config_row()
        self.assertEqual(config, {})
        self.assertTrue(error)
        self.assertIsNotNone(path)
        self.assertEqual(row["status"], "fail")
        self.assertIn("failed to parse", row["detail"])

    def test_missing_config_returns_empty(self):
        self.assertEqual(self._with_config(None), {})

    def test_cwd_fallback_for_pip_layout(self):
        # Pip layout: zh.py inside site-packages, no zh.json beside it;
        # the repo-root zh.json is found via the working directory.
        tmp = tempfile.mkdtemp()
        pkg_dir = pathlib.Path(tmp) / "site-packages" / "slopthreshold"
        pkg_dir.mkdir(parents=True)
        fake_zh = pkg_dir / "zh.py"
        fake_zh.write_text("# placeholder\n", encoding="utf-8")
        repo = pathlib.Path(tmp) / "repo"
        repo.mkdir()
        (repo / "zh.json").write_text(json.dumps({"chars_allow": ["src/**"]}), encoding="utf-8")
        old_cwd = os.getcwd()
        os.chdir(repo)
        self.addCleanup(os.chdir, old_cwd)
        with mock.patch.object(zh, "__file__", str(fake_zh)):
            cfg = zh._load_zh_config()
        self.assertEqual(cfg["chars_allow"], ["src/**"])


class PassFailResultTests(unittest.TestCase):
    def test_all_pass(self):
        self.assertEqual(zh._pass_fail_result("x", [("a", 0)])["status"], "pass")

    def test_failure_named(self):
        out = zh._pass_fail_result("x", [("a", 0), ("b", 1)])
        self.assertEqual(out["status"], "fail")
        self.assertIn("b", out["detail"])


class LintRuffTests(unittest.TestCase):
    def _args(self):
        return types.SimpleNamespace(staged=False, fix=False)

    def test_no_files_skips(self):
        with mock.patch.object(zh, "_lint_files", return_value=[]):
            self.assertIsNone(zh._lint_ruff(self._args(), []))

    def test_ruff_missing_warns_entry_not_silent_skip(self):
        with mock.patch.object(zh, "_lint_files", return_value=["tools/x.py"]), \
             mock.patch.object(zh.shutil, "which", return_value=None), \
             mock.patch.object(zh, "_module_available", return_value=False):
            self.assertEqual(zh._lint_ruff(self._args(), []),
                             ("ruff-not-installed", 0))

    def test_clean_passes(self):
        with mock.patch.object(zh, "_lint_files", return_value=["tools/x.py"]), \
             mock.patch.object(zh, "_module_available", return_value=True), \
             mock.patch.object(zh, "run", return_value=(0, "")):
            self.assertEqual(zh._lint_ruff(self._args(), []), ("ruff", 0))

    def test_findings_fail(self):
        with mock.patch.object(zh, "_lint_files", return_value=["tools/x.py"]), \
             mock.patch.object(zh, "_module_available", return_value=True), \
             mock.patch.object(zh, "run", return_value=(1, "x.py:1:1 F401")):
            self.assertEqual(zh._lint_ruff(self._args(), []), ("ruff", 1))


class HookRuffTests(unittest.TestCase):
    def test_non_python_files_skip(self):
        self.assertEqual(zh._hook_ruff_findings(["README.md"]), [])

    def test_ruff_unavailable_skips(self):
        with mock.patch.object(zh, "_module_available", return_value=False):
            self.assertEqual(zh._hook_ruff_findings(["tools/x.py"]), [])

    def test_clean_file_no_findings(self):
        with mock.patch.object(zh, "_module_available", return_value=True), \
             mock.patch.object(zh, "run", return_value=(0, "")):
            self.assertEqual(zh._hook_ruff_findings(["tools/x.py"]), [])

    def test_findings_returned(self):
        with mock.patch.object(zh, "_module_available", return_value=True), \
             mock.patch.object(zh, "run", return_value=(1, "x.py:1:1 F401\n\n")):
            self.assertEqual(zh._hook_ruff_findings(["tools/x.py"]), ["x.py:1:1 F401"])


class LicenceSplitTests(unittest.TestCase):
    def test_permissive_and(self):
        self.assertTrue(health._licence_is_permissive("MIT AND Apache-2.0"))

    def test_permissive_or_parens(self):
        self.assertTrue(health._licence_is_permissive("(MIT OR BSD-3-Clause)"))

    def test_copyleft_rejected(self):
        self.assertFalse(health._licence_is_permissive("MIT AND GPL-3.0"))

    def test_extra_whitespace_normalized(self):
        self.assertTrue(health._licence_is_permissive("MIT   AND\t Apache-2.0"))


class FindPackagesTests(unittest.TestCase):
    def test_dotnet_package(self):
        self.assertEqual(tags.find_packages("`ZhEaIsNsAaBn.LayerResponse`"), ["ZhEaIsNsAaBn.LayerResponse"])

    def test_npm_package(self):
        self.assertEqual(tags.find_packages("`@zheaisnsaabn/page-model`"), ["@zheaisnsaabn/page-model"])

    def test_trailing_dot_rejected(self):
        self.assertEqual(tags.find_packages("`ZhEaIsNsAaBn.`"), [])

    def test_double_dot_and_unquoted_rejected(self):
        self.assertEqual(tags.find_packages("`ZhEaIsNsAaBn..LayerResponse` and ZhEaIsNsAaBn.Sql"), [])

    def test_mixed_text_order(self):
        text = "use `ZhEaIsNsAaBn.Sql` with `@zheaisnsaabn/page-builder`, not `Other.Package`"
        self.assertEqual(tags.find_packages(text), ["ZhEaIsNsAaBn.Sql", "@zheaisnsaabn/page-builder"])


class FirstRunFixTests(unittest.TestCase):
    """ApiTestHub first-external-run fixes: taxonomy wiring, monorepo
    discovery, honest skips, not-adopted drift."""

    def _repo(self, files):
        root = pathlib.Path(tempfile.mkdtemp())
        for rel, content in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        old = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, old)
        return root

    def test_language_args_from_config(self):
        with mock.patch.object(zh, "ZH_CONFIG", {"languages": ["en", "ar"]}):
            self.assertEqual(zh._chars_language_args(),
                             ["--language", "en", "--language", "ar"])

    def test_chars_detail_groups_buckets(self):
        out = ("ERROR invisible/bidi/BOM (ST-FMT-14): 2 in 1 file(s)\n"
               "  fix: remove\n"
               "WARN language (ST-FMT-15): 9 char(s) in 2 file(s)\n"
               "checked 3 file(s), 2 error(s), 9 warning(s)")
        detail = zh._chars_detail(out)
        self.assertIn("ERROR invisible", detail)
        self.assertIn("checked 3 file(s)", detail)
        self.assertNotIn("fix:", detail)

    def test_health_targets_find_nested_package_json(self):
        self._repo({
            "Directory.Packages.props": "<Project />\n",
            "web/app/package.json": "{}\n",
            "web/app/node_modules/x/package.json": "{}\n",
        })
        targets = zh._health_targets(False, [])
        self.assertIn(["--props", "Directory.Packages.props"], targets)
        self.assertIn(["--npm", "web/app/package.json"], targets)
        self.assertEqual(len(targets), 2)

    def test_health_targets_staged_scopes_to_staged_pins(self):
        self._repo({"web/app/package.json": "{}\n", "package.json": "{}\n"})
        targets = zh._health_targets(True, ["web/app/package.json"])
        self.assertEqual(targets, [["--npm", "web/app/package.json"]])

    def test_node_roots_and_lint_hint_name_nested_app(self):
        self._repo({"web/app/package.json": "{}\n"})
        self.assertEqual(zh._node_app_roots(), ["web/app"])
        self.assertEqual(zh._lint_skip_hint(), "run npm ci in web/app first")

    def test_honest_skip_without_workflow_step(self):
        self._repo({".github/workflows/ci.yml": "name: CI\n"})
        detail = zh._not_checked_detail("gitleaks", "gitleaks", "secrets")
        self.assertIn("not checked", detail)
        self.assertNotIn("CI enforces", detail)

    def test_honest_skip_with_workflow_step(self):
        self._repo({".github/workflows/ci.yml": "steps:\n  - run: gitleaks detect\n"})
        detail = zh._not_checked_detail("gitleaks", "gitleaks", "secrets")
        self.assertIn("workflow step runs it", detail)

    def test_drift_skips_before_adoption(self):
        self._repo({"src/a.cs": "// ok\n"})
        out = zh.check_drift(types.SimpleNamespace())
        self.assertEqual(out["status"], "skip")
        self.assertIn("zh adopt", out["detail"])

    def test_run_missing_tool_is_a_result_not_a_crash(self):
        # Windows first-run: probing an absent optional tool raised
        # FileNotFoundError out of run() and crashed zh doctor.
        code, out = zh.run(["zh-no-such-tool-xyz", "--version"])
        self.assertEqual(code, 127)
        self.assertIn("could not run", out)

    def test_windows_shim_cmd_wraps_cmd_shims(self):
        with mock.patch.dict(os.environ, {"COMSPEC": "C:\\Windows\\cmd.exe"}):
            cmd = zh._windows_shim_cmd("C:\\nodejs\\npx.cmd", ["--version"])
        self.assertEqual(cmd, ["C:\\Windows\\cmd.exe", "/c",
                               "C:\\nodejs\\npx.cmd", "--version"])

    def test_doctor_skips_missing_tools_without_crashing(self):
        self._repo({"src/a.cs": "// ok\n"})
        with mock.patch.object(zh.shutil, "which", return_value=None):
            out = zh.doctor(types.SimpleNamespace(json=True))
        self.assertEqual(out, 0)

    def test_doctor_failed_version_probe_is_skip(self):
        self._repo({"src/a.cs": "// ok\n"})
        seen = {}

        def fake_run(cmd, cwd=None):
            seen["cmd"] = cmd
            return 127, "could not run"

        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/npx"), \
             mock.patch.object(zh, "run", side_effect=fake_run):
            code = zh.doctor(types.SimpleNamespace(json=True))
        self.assertEqual(code, 0)
        self.assertEqual(seen["cmd"], ["/usr/bin/npx", "--version"])

    def test_tags_skip_names_adopt(self):
        self._repo({"src/a.cs": "// ok\n"})
        out = zh.check_tags(types.SimpleNamespace(guide=None))
        self.assertEqual(out["status"], "skip")
        self.assertIn("zh adopt", out["detail"])


if __name__ == "__main__":
    unittest.main()


class AdoptPlanTests(unittest.TestCase):
    """Adopt plan/apply: never silently overwrite an existing repo."""

    def _repo(self, files):
        root = pathlib.Path(tempfile.mkdtemp())
        for rel, content in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        old = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, old)
        return root

    def _adopt(self, **kw):
        args = types.SimpleNamespace(kind="app", pip=True, plan=False, force=False,
                                     template="full", smell="smelly")
        for key, value in kw.items():
            setattr(args, key, value)
        return zh.adopt(args)

    def _existing_repo(self):
        return self._repo({
            "Directory.Packages.props": (
                "<Project>\n  <ItemGroup>\n"
                '    <PackageVersion Include="Custom.Package" Version="1.2.3" />\n'
                '    <PackageVersion Include="SonarAnalyzer.CSharp" Version="9.0.0" />\n'
                "  </ItemGroup>\n</Project>\n"),
            "package.json": json.dumps({
                "name": "existing-app",
                "scripts": {"start": "ng serve"},
                "devDependencies": {"eslint": "9.0.0"},
            }),
            ".editorconfig": "root = true\n\n[*.cs]\nindent_size = 8\ncustom_key = keep\n",
            "docs/STYLE_GUIDE.md": "# My project guide\n\nGC rules live here.\n",
            "global.json": '{"sdk": {"version": "8.0.100"}}\n',
            "README.md": "# Existing readme\n",
            ".gitignore": "bin/\n",
        })

    def test_existing_pins_survive_and_missing_pins_are_added(self):
        root = self._existing_repo()
        self.assertEqual(self._adopt(), 0)
        props = (root / "Directory.Packages.props").read_text()
        self.assertIn('Include="Custom.Package" Version="1.2.3"', props)
        self.assertIn('Include="SonarAnalyzer.CSharp" Version="9.0.0"', props)
        self.assertIn("Meziantou.Analyzer", props)
        self.assertIn("ManagePackageVersionsCentrally", props)
        backup = root / ".slopthreshold" / "backup" / "Directory.Packages.props"
        self.assertTrue(backup.is_file())
        self.assertNotIn("Meziantou", backup.read_text())

    def test_package_json_merge_keeps_existing_scripts_and_versions(self):
        root = self._existing_repo()
        self._adopt()
        pkg = json.loads((root / "package.json").read_text())
        self.assertEqual(pkg["scripts"]["start"], "ng serve")
        self.assertIn("lint", pkg["scripts"])
        self.assertEqual(pkg["devDependencies"]["eslint"], "9.0.0")
        self.assertIn("typescript", pkg["devDependencies"])

    def test_editorconfig_merge_keeps_existing_values(self):
        root = self._existing_repo()
        self._adopt()
        text = (root / ".editorconfig").read_text()
        self.assertIn("indent_size = 8", text)
        self.assertIn("custom_key = keep", text)
        self.assertIn("dotnet_naming_rule", text)

    def test_conflicts_are_staged_not_overwritten(self):
        root = self._existing_repo()
        self._adopt()
        self.assertIn("GC rules live here",
                      (root / "docs" / "STYLE_GUIDE.md").read_text())
        self.assertIn("8.0.100", (root / "global.json").read_text())
        staging = root / ".slopthreshold" / "adopt-staging"
        self.assertTrue((staging / "docs" / "STYLE_GUIDE.md").is_file())
        self.assertTrue((staging / "global.json").is_file())
        brief = (root / ".slopthreshold" / "ADOPT-MERGE.md").read_text()
        self.assertIn("global.json", brief)
        self.assertIn("SonarAnalyzer.CSharp: kept existing 9.0.0", brief)
        self.assertEqual((root / "README.md").read_text(), "# Existing readme\n")
        self.assertFalse((staging / "README.md").exists())

    def test_gitignore_and_pin_merge(self):
        root = self._existing_repo()
        self._adopt(template="full", smell="smelly")
        self.assertIn(".venv-tools/", (root / ".gitignore").read_text())
        self.assertIn("bin/", (root / ".gitignore").read_text())
        self.assertIn("slopthreshold==",
                      (root / "requirements-tools.txt").read_text())

    def test_plan_mode_writes_nothing(self):
        root = self._existing_repo()
        self.assertEqual(self._adopt(plan=True), 0)
        self.assertFalse((root / ".slopthreshold").exists())
        self.assertNotIn("Meziantou",
                         (root / "Directory.Packages.props").read_text())

    def test_frontend_pack_skipped_without_node_app(self):
        root = self._repo({"src/a.cs": "// ok\n"})
        self._adopt()
        self.assertFalse((root / "package.json").exists())
        self.assertTrue((root / "Directory.Packages.props").is_file())

    def test_dirty_file_is_staged_not_merged(self):
        root = self._existing_repo()
        git = shutil.which("git")
        subprocess.run([git, "init", "-q"], check=True)
        subprocess.run([git, "config", "user.email", "t@t"], check=True)
        subprocess.run([git, "config", "user.name", "t"], check=True)
        subprocess.run([git, "add", "-A"], check=True)
        subprocess.run([git, "commit", "-qm", "init"], check=True)
        props = root / "Directory.Packages.props"
        props.write_text(props.read_text() + "<!-- local edit -->\n")
        self._adopt()
        self.assertIn("local edit", props.read_text())
        self.assertNotIn("Meziantou", props.read_text())
        self.assertTrue((root / ".slopthreshold" / "adopt-staging"
                         / "Directory.Packages.props").is_file())

    def test_hooks_written_with_lf(self):
        root = self._repo({"src/a.cs": "// ok\n"})
        self._adopt()
        hook = (root / ".githooks" / "pre-commit").read_bytes()
        self.assertNotIn(b"\r\n", hook)

    def test_doctor_warns_about_staged_files(self):
        root = self._existing_repo()
        self._adopt()
        row = zh._doctor_adopt_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("ADOPT-MERGE", row["detail"])
        self.assertTrue((root / ".slopthreshold").is_dir())


class DoctorRobustnessTests(unittest.TestCase):
    def _repo(self):
        root = pathlib.Path(tempfile.mkdtemp())
        old_cwd = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, old_cwd)
        return root

    def test_starter_guide_warns(self):
        root = self._repo()
        (root / "docs").mkdir()
        (root / "docs" / "STYLE_GUIDE.md").write_text(
            "# <Project> \u2014 Style Guide\n\n- **Purpose:** <one or two sentences>\n",
            encoding="utf-8")
        row = zh._doctor_guide_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("starter template", row["detail"])

    def test_filled_guide_passes(self):
        root = self._repo()
        (root / "docs").mkdir()
        (root / "docs" / "STYLE_GUIDE.md").write_text(
            "# GeneralClaims \u2014 Style Guide\n\n- **Purpose:** Tracking.\n",
            encoding="utf-8")
        self.assertEqual(zh._doctor_guide_row()["status"], "pass")

    def test_config_row_reports_loaded_patterns(self):
        root = self._repo()
        (root / "tools").mkdir()
        fake_zh = root / "tools" / "zh.py"
        fake_zh.write_text("# placeholder\n", encoding="utf-8")
        (root / "zh.json").write_text(
            json.dumps({"chars_allow": ["a/**", "b/**"], "languages": ["ar"]}),
            encoding="utf-8")
        with mock.patch.object(zh, "__file__", str(fake_zh)):
            row = zh._doctor_config_row()
        self.assertEqual(row["status"], "pass")
        self.assertIn("2 chars_allow", row["detail"])

    def test_enforcement_skips_without_strict_sections(self):
        self._repo()
        self.assertEqual(zh._doctor_enforcement_row()["status"], "skip")

    def _dotnet_repo(self, extra_props):
        root = self._repo()
        (root / ".editorconfig").write_text(
            "root = true\n\n[*.cs]\ndotnet_diagnostic.CS1591.severity = error\n",
            encoding="utf-8")
        (root / "Directory.Build.props").write_text(
            "<Project><PropertyGroup>"
            "<GenerateDocumentationFile>true</GenerateDocumentationFile>"
            + extra_props +
            "</PropertyGroup></Project>\n", encoding="utf-8")
        (root / "Probe.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            "<TargetFramework>net10.0</TargetFramework>"
            "</PropertyGroup></Project>\n", encoding="utf-8")
        return root

    @unittest.skipUnless(shutil.which("dotnet"), "dotnet required")
    def test_enforcement_probe_passes_when_strict(self):
        self._dotnet_repo("")
        row = zh._doctor_enforcement_row()
        self.assertEqual(row["status"], "pass", row["detail"])

    @unittest.skipUnless(shutil.which("dotnet"), "dotnet required")
    def test_enforcement_probe_fails_when_inert(self):
        # WarningsNotAsErrors downgrades the editorconfig error
        # severity: the probe build passes and doctor must call it.
        self._dotnet_repo("<WarningsNotAsErrors>CS1591</WarningsNotAsErrors>")
        row = zh._doctor_enforcement_row()
        self.assertEqual(row["status"], "fail", row["detail"])
        self.assertIn("inert", row["detail"])


class CpmMigrationTests(unittest.TestCase):
    def _repo(self):
        root = pathlib.Path(tempfile.mkdtemp())
        old_cwd = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, old_cwd)
        (root / "src").mkdir()
        (root / "src" / "App.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><ItemGroup>'
            '<PackageReference Include="Serilog" Version="4.0.0" />'
            '<PackageReference Include="Dapper" Version="2.1.35" />'
            "</ItemGroup></Project>\n", encoding="utf-8")
        (root / "src" / "Other.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><ItemGroup>'
            '<PackageReference Include="Serilog" Version="4.0.0" />'
            '<PackageReference Include="Drifty" Version="1.0.0" />'
            "</ItemGroup></Project>\n", encoding="utf-8")
        (root / "src" / "Third.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><ItemGroup>'
            '<PackageReference Include="Drifty" Version="2.0.0" />'
            "</ItemGroup></Project>\n", encoding="utf-8")
        return root

    def test_inline_versions_detected_with_drift(self):
        root = self._repo()
        versions, _files = zh._inline_package_versions(root)
        self.assertEqual(versions["Serilog"], {"4.0.0"})
        self.assertEqual(versions["Drifty"], {"1.0.0", "2.0.0"})
        row = zh._doctor_packages_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("Drifty", row["detail"])

    def test_migration_centralizes_and_strips(self):
        root = self._repo()
        migrated, drifted, conflicts, aborted = zh._migrate_cpm(root)
        self.assertEqual(conflicts, {})
        self.assertEqual(aborted, "")
        self.assertEqual(dict(migrated), {"Serilog": "4.0.0", "Dapper": "2.1.35"})
        self.assertEqual(drifted, {"Drifty": {"1.0.0", "2.0.0"}})
        props = (root / "Directory.Packages.props").read_text()
        self.assertIn('<PackageVersion Include="Serilog" Version="4.0.0" />', props)
        self.assertIn("ManagePackageVersionsCentrally", props)
        app = (root / "src" / "App.csproj").read_text()
        self.assertNotIn("Version=", app)
        other = (root / "src" / "Other.csproj").read_text()
        self.assertIn('<PackageReference Include="Drifty" Version="1.0.0" />', other)
        self.assertTrue((root / ".slopthreshold" / "backup" / "src" / "App.csproj").is_file())


class CoverageGapTests(unittest.TestCase):
    def _repo(self):
        root = pathlib.Path(tempfile.mkdtemp())
        old_cwd = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, old_cwd)
        return root

    def test_config_row_skip_without_file(self):
        root = self._repo()
        (root / "tools").mkdir()
        fake_zh = root / "tools" / "zh.py"
        fake_zh.write_text("# placeholder\n", encoding="utf-8")
        with mock.patch.object(zh, "__file__", str(fake_zh)):
            row = zh._doctor_config_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("no zh.json", row["detail"])

    def test_packages_row_central_passes(self):
        root = self._repo()
        (root / "App.csproj").write_text(
            '<Project><ItemGroup><PackageReference Include="Serilog" />'
            "</ItemGroup></Project>\n", encoding="utf-8")
        (root / "Directory.Packages.props").write_text(
            '<Project><PropertyGroup><ManagePackageVersionsCentrally>true'
            '</ManagePackageVersionsCentrally></PropertyGroup><ItemGroup>'
            '<PackageVersion Include="Serilog" '
            'Version="4.0.0" /></ItemGroup></Project>\n', encoding="utf-8")
        row = zh._doctor_packages_row()
        self.assertEqual(row["status"], "pass")
        self.assertIn("central", row["detail"])

    def test_packages_row_inline_without_props(self):
        root = self._repo()
        (root / "App.csproj").write_text(
            '<Project><ItemGroup><PackageReference Include="Serilog" '
            'Version="4.0.0" /></ItemGroup></Project>\n', encoding="utf-8")
        row = zh._doctor_packages_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("--migrate-cpm", row["detail"])

    def test_packages_row_no_projects(self):
        self._repo()
        self.assertEqual(zh._doctor_packages_row()["status"], "skip")

    def test_cpm_brief_lines_all_branches(self):
        versions = {"Serilog": {"4.0.0"}, "Drifty": {"1.0.0", "2.0.0"}}
        lines = zh._cpm_brief_lines(versions, [("Serilog", "4.0.0")],
                                    {"Drifty": {"1.0.0", "2.0.0"}})
        text = "\n".join(lines)
        self.assertIn("Migrated 1 inline version", text)
        self.assertIn("Drifty: 1.0.0, 2.0.0", text)
        lines = zh._cpm_brief_lines(versions, [], {})
        self.assertIn("human-only option `zh adopt --migrate-cpm`",
                      "\n".join(lines))

    def test_adopt_cpm_step_without_flag(self):
        root = self._repo()
        (root / "App.csproj").write_text(
            '<Project><ItemGroup><PackageReference Include="Serilog" '
            'Version="4.0.0" /></ItemGroup></Project>\n', encoding="utf-8")
        lines = zh._adopt_cpm_step(root, types.SimpleNamespace(migrate_cpm=False))
        self.assertTrue(lines)
        self.assertFalse((root / "Directory.Packages.props").exists())

    def test_adopt_cpm_step_with_flag(self):
        root = self._repo()
        (root / "App.csproj").write_text(
            '<Project><ItemGroup><PackageReference Include="Serilog" '
            'Version="4.0.0" /></ItemGroup></Project>\n', encoding="utf-8")
        lines = zh._adopt_cpm_step(root, types.SimpleNamespace(migrate_cpm=True))
        self.assertIn("Migrated 1", "\n".join(lines))
        self.assertTrue((root / "Directory.Packages.props").exists())

    def test_adopt_cpm_step_no_inline(self):
        root = self._repo()
        self.assertEqual(
            zh._adopt_cpm_step(root, types.SimpleNamespace(migrate_cpm=True)), [])

    def test_health_targets_include_csproj_scan(self):
        root = self._repo()
        (root / "App.csproj").write_text("<Project />\n", encoding="utf-8")
        targets = zh._health_targets(False, [])
        self.assertIn(["--scan-csproj", "."], targets)

    def test_enforcement_skips_without_dotnet(self):
        root = self._repo()
        (root / ".editorconfig").write_text(
            "[*.cs]\ndotnet_diagnostic.CS1591.severity = error\n",
            encoding="utf-8")
        with mock.patch.object(zh, "_dotnet_exe", return_value=None):
            row = zh._doctor_enforcement_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("dotnet not found on PATH or in ~/.dotnet",
                      row["detail"])

    def test_enforcement_skips_unreachable_section(self):
        root = self._repo()
        (root / ".editorconfig").write_text(
            "[*.cs]\ndotnet_diagnostic.CA9999.severity = error\n",
            encoding="utf-8")
        (root / "App.csproj").write_text("<Project />\n", encoding="utf-8")
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/dotnet"):
            row = zh._doctor_enforcement_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("not reachable", row["detail"])

    @unittest.skipUnless(shutil.which("dotnet"), "dotnet required")
    def test_enforcement_inconclusive_on_broken_build(self):
        root = self._repo()
        (root / ".editorconfig").write_text(
            "root = true\n\n[*.cs]\ndotnet_diagnostic.CS1591.severity = error\n",
            encoding="utf-8")
        (root / "App.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            "<TargetFramework>net10.0</TargetFramework>"
            "<GenerateDocumentationFile>true</GenerateDocumentationFile>"
            "</PropertyGroup></Project>\n", encoding="utf-8")
        (root / "Broken.cs").write_text("this is not csharp\n", encoding="utf-8")
        row = zh._doctor_enforcement_row()
        self.assertEqual(row["status"], "skip", row["detail"])
        self.assertIn("inconclusive", row["detail"])
        self.assertFalse((root / "ZhEnforcementProbe.cs").exists())


class FreshReviewFixTests(unittest.TestCase):
    """Regressions from the 2026-12-08 fresh-session review of PR #58."""

    def _repo(self):
        root = pathlib.Path(tempfile.mkdtemp())
        old_cwd = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, old_cwd)
        return root

    def test_config_wrong_shape_is_error(self):
        self.assertIn("must be a JSON object", zh._zh_config_shape_error([1, 2]))
        self.assertIn("chars_allow", zh._zh_config_shape_error({"chars_allow": "a/**"}))
        self.assertEqual(zh._zh_config_shape_error({"chars_allow": ["a/**"]}), "")

    def test_inline_refs_all_forms(self):
        text = (
            '<PackageReference Version="1.0.0" Include="AttrFirst" />'
            "<PackageReference Include='Single' Version='2.0.0' />"
            '<PackageReference Include="Elem"><Version>3.0.0</Version></PackageReference>'
            '<PackageReference Update="Upd" Version="4.0.0" />'
            '<PackageReference Include="Ovr" VersionOverride="5.0.0" />'
            '<PackageReference Include="Cond" Condition="\'$(X)\' == \'a>b\'" Version="6.0.0" />'
        )
        refs = dict(zh._inline_refs(text))
        self.assertEqual(refs, {"AttrFirst": "1.0.0", "Single": "2.0.0",
                                "Elem": "3.0.0", "Upd": "4.0.0", "Cond": "6.0.0"})

    def test_inline_refs_element_version_whitespace(self):
        text = (
            '<PackageReference Include="Pad"><Version> 1.0.0 </Version></PackageReference>'
            '<PackageReference Include="Blank"><Version> </Version></PackageReference>'
            '<PackageReference Include="Empty"><Version></Version></PackageReference>'
        )
        self.assertEqual(dict(zh._inline_refs(text)), {"Pad": "1.0.0"})

    def test_strip_preserves_override_and_removes_element(self):
        text = ('<PackageReference Include="A" VersionOverride="9.0.0" />'
                '<PackageReference Include="B"><Version>1.0.0</Version></PackageReference>')
        out = zh._strip_inline_version(text, "A")
        self.assertIn('VersionOverride="9.0.0"', out)
        out = zh._strip_inline_version(text, "b")
        self.assertNotIn("<Version>", out)

    def test_migration_central_conflict_not_stripped(self):
        root = self._repo()
        (root / "App.csproj").write_text(
            '<Project><ItemGroup><PackageReference Include="Serilog" '
            'Version="4.0.0" /></ItemGroup></Project>\n', encoding="utf-8")
        (root / "Directory.Packages.props").write_text(
            '<Project><ItemGroup><PackageVersion Include="Serilog" '
            'Version="3.0.0" /></ItemGroup></Project>\n', encoding="utf-8")
        migrated, _drifted, conflicts, aborted = zh._migrate_cpm(root)
        self.assertEqual(migrated, [])
        self.assertEqual(conflicts, {"Serilog": ("4.0.0", "3.0.0")})
        self.assertEqual(aborted, "")
        self.assertIn('Version="4.0.0"', (root / "App.csproj").read_text())

    def test_migration_aborts_on_dirty_file(self):
        root = self._repo()
        (root / "App.csproj").write_text(
            '<Project><ItemGroup><PackageReference Include="Serilog" '
            'Version="4.0.0" /></ItemGroup></Project>\n', encoding="utf-8")
        with mock.patch.object(zh, "_dirty_among", return_value=["App.csproj"]):
            migrated, _drifted, _conflicts, aborted = zh._migrate_cpm(root)
        self.assertEqual(migrated, [])
        self.assertIn("uncommitted", aborted)
        self.assertIn('Version="4.0.0"', (root / "App.csproj").read_text())
        self.assertFalse((root / "Directory.Packages.props").exists())

    def test_packages_row_half_migrated_skips(self):
        root = self._repo()
        (root / "App.csproj").write_text(
            '<Project><ItemGroup><PackageReference Include="Serilog" '
            'Version="4.0.0" /></ItemGroup></Project>\n', encoding="utf-8")
        (root / "Directory.Packages.props").write_text(
            '<Project><PropertyGroup><ManagePackageVersionsCentrally>true'
            '</ManagePackageVersionsCentrally></PropertyGroup></Project>\n',
            encoding="utf-8")
        row = zh._doctor_packages_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("remain inline", row["detail"])

    def test_guide_row_unreadable_skips(self):
        root = self._repo()
        (root / "docs").mkdir()
        guide = root / "docs" / "STYLE_GUIDE.md"
        guide.write_text("# Guide\n", encoding="utf-8")
        with mock.patch.object(pathlib.Path, "read_text",
                               side_effect=OSError("denied")):
            row = zh._doctor_guide_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("unreadable", row["detail"])

    def test_probe_skips_when_diagnostic_cannot_fire(self):
        root = self._repo()
        (root / ".editorconfig").write_text(
            "[*.cs]\ndotnet_diagnostic.IDE0005.severity = error\n",
            encoding="utf-8")
        (root / "App.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            "<TargetFramework>net10.0</TargetFramework>"
            "</PropertyGroup></Project>\n", encoding="utf-8")
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/dotnet"):
            row = zh._doctor_enforcement_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("EnforceCodeStyleInBuild", row["detail"])

    def test_probe_never_overwrites_existing_file(self):
        root = self._repo()
        (root / ".editorconfig").write_text(
            "[*.cs]\ndotnet_diagnostic.CS1591.severity = error\n",
            encoding="utf-8")
        (root / "App.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            "<TargetFramework>net10.0</TargetFramework>"
            "<GenerateDocumentationFile>true</GenerateDocumentationFile>"
            "</PropertyGroup></Project>\n", encoding="utf-8")
        probe = root / "ZhEnforcementProbe.cs"
        probe.write_text("// mine\n", encoding="utf-8")
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/dotnet"):
            row = zh._doctor_enforcement_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("already exists", row["detail"])
        self.assertEqual(probe.read_text(), "// mine\n")

    def test_probe_hit_requires_probe_filename(self):
        root = self._repo()
        (root / ".editorconfig").write_text(
            "[*.cs]\ndotnet_diagnostic.CS1591.severity = error\n",
            encoding="utf-8")
        (root / "App.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            "<TargetFramework>net10.0</TargetFramework>"
            "<GenerateDocumentationFile>true</GenerateDocumentationFile>"
            "</PropertyGroup></Project>\n", encoding="utf-8")
        with mock.patch.object(zh.shutil, "which", return_value="/usr/bin/dotnet"), \
                mock.patch.object(zh, "run",
                                  return_value=(1, "Other.cs(1,1): error CS1591: x")):
            row = zh._doctor_enforcement_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("inconclusive", row["detail"])

    def test_editorconfig_glob_semantics(self):
        self.assertTrue(zh._editorconfig_glob_match("**/*.cs", "Program.cs"))
        self.assertTrue(zh._editorconfig_glob_match("**/*.cs", "src/Program.cs"))
        self.assertTrue(zh._editorconfig_glob_match("*.cs", "src/Program.cs"))
        self.assertTrue(zh._editorconfig_glob_match("src/*.cs", "src/Program.cs"))
        self.assertFalse(zh._editorconfig_glob_match("src/*.cs", "src/sub/Program.cs"))
        self.assertTrue(zh._editorconfig_glob_match("*.{cs,fs}", "Program.fs"))
        self.assertTrue(zh._editorconfig_glob_match("?.cs", "a.cs"))
        self.assertFalse(zh._editorconfig_glob_match("?.cs", "ab.cs"))
        self.assertTrue(zh._editorconfig_glob_match("[abc].cs", "b.cs"))
        self.assertTrue(zh._editorconfig_glob_match("[!abc].cs", "d.cs"))
        self.assertFalse(zh._editorconfig_glob_match("[!abc].cs", "b.cs"))
        self.assertTrue(zh._editorconfig_glob_match("a{b.cs", "a{b.cs"))
        self.assertTrue(zh._editorconfig_glob_match("a[b.cs", "a[b.cs"))

    def test_strict_sections_include_project_dir_editorconfig(self):
        root = self._repo()
        sub = root / "src" / "App"
        sub.mkdir(parents=True)
        (sub / "App.csproj").write_text("<Project />\n", encoding="utf-8")
        (sub / ".editorconfig").write_text(
            "[*.cs]\ndotnet_diagnostic.CS1591.severity = error\n",
            encoding="utf-8")
        self.assertEqual(zh._strict_editorconfig_sections(),
                         [(sub, "*.cs", {"CS1591"})])

    def _git_repo(self):
        root = self._repo()
        git = shutil.which("git")
        for cmd in ([git, "init", "-q"], [git, "config", "user.email", "t@t"],
                    [git, "config", "user.name", "T"]):
            subprocess.run(cmd, cwd=root, check=True, capture_output=True)
        (root / "app.py").write_text("x = 1\n", encoding="utf-8")
        (root / "docs").mkdir()
        (root / "docs" / "style-guide.md").write_text(
            "- **ST-ERR-03 [REQUIRED]** Never swallow errors silently.\n"
            "- **ST-API-01 [DEFAULT]** Unrelated rule text.\n",
            encoding="utf-8")
        git = shutil.which("git")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        subprocess.run([git, "commit", "-qm", "base"], cwd=root,
                       check=True, capture_output=True)
        return root

    def _pack_args(self, root, **overrides):
        values = {"base": "HEAD", "out": str(root / "pack.md"),
                  "max_bytes": None}
        values.update(overrides)
        return types.SimpleNamespace(**values)

    def test_review_pack_writes_diff_and_governing_rules(self):
        root = self._git_repo()
        (root / "app.py").write_text(
            "x = 1\n# follows ST-ERR-03\ntry:\n    pass\nexcept Exception:\n    pass\n",
            encoding="utf-8")
        self.assertEqual(zh.review_pack(self._pack_args(root)), 0)
        pack = (root / "pack.md").read_text(encoding="utf-8")
        self.assertIn("Fresh-session review pack", pack)
        self.assertIn("+except Exception:", pack)
        self.assertIn("Never swallow errors silently", pack)
        self.assertNotIn("Unrelated rule text", pack)
        self.assertIn("zh check", pack)
        self.assertIn("ST-API-01", pack)  # rule index lists every rule

    def test_review_pack_no_changes_is_setup_error(self):
        root = self._git_repo()
        self.assertEqual(zh.review_pack(self._pack_args(root)), 2)
        self.assertFalse((root / "pack.md").exists())

    def test_review_pack_cap_omits_and_names_files(self):
        root = self._git_repo()
        (root / "app.py").write_text("x = 1\n" + "y = 2\n" * 50,
                                     encoding="utf-8")
        (root / "notes.md").write_text("hello\n" * 50, encoding="utf-8")
        args = self._pack_args(root, max_bytes=200)
        self.assertEqual(zh.review_pack(args), 1)  # omissions fail loudly
        pack = (root / "pack.md").read_text(encoding="utf-8")
        self.assertIn("omitted", pack)
        self.assertIn("notes.md", pack)
        self.assertNotIn("+hello", pack)  # omitted diff is really absent

    def test_review_pack_base_includes_uncommitted_edits(self):
        root = self._git_repo()
        git = shutil.which("git")
        subprocess.run([git, "branch", "base"], cwd=root, check=True,
                       capture_output=True)
        (root / "app.py").write_text("x = 2\n", encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        subprocess.run([git, "commit", "-qm", "change"], cwd=root,
                       check=True, capture_output=True)
        (root / "app.py").write_text("x = 3\n", encoding="utf-8")
        args = self._pack_args(root, base="base")
        self.assertEqual(zh.review_pack(args), 0)
        pack = (root / "pack.md").read_text(encoding="utf-8")
        self.assertIn("+x = 2", pack)   # committed part
        self.assertIn("+x = 3", pack)   # working-tree part
        self.assertIn("Commits since base: 1", pack)

    def test_review_pack_untracked_secret_and_binary_skipped(self):
        root = self._git_repo()
        (root / ".env").write_text("SECRET=1\n", encoding="utf-8")
        (root / "blob.bin").write_bytes(b"\x00\x01\x02")
        (root / "new.py").write_text("z = 9\n", encoding="utf-8")
        self.assertEqual(zh.review_pack(self._pack_args(root)), 0)
        pack = (root / "pack.md").read_text(encoding="utf-8")
        self.assertNotIn("SECRET=1", pack)
        self.assertIn("secret-shaped", pack)
        self.assertIn("binary file", pack)
        self.assertIn("+z = 9", pack)

    def test_review_pack_regeneration_excludes_own_output(self):
        root = self._git_repo()
        (root / "app.py").write_text("x = 5\n", encoding="utf-8")
        args = self._pack_args(root)
        self.assertEqual(zh.review_pack(args), 0)
        self.assertEqual(zh.review_pack(args), 0)
        pack = (root / "pack.md").read_text(encoding="utf-8")
        self.assertNotIn("### pack.md", pack)

    def test_review_pack_subdirectory_invocation(self):
        root = self._git_repo()
        (root / "app.py").write_text("x = 7\n", encoding="utf-8")
        sub = root / "sub"
        sub.mkdir()
        os.chdir(sub)
        args = self._pack_args(root)
        self.assertEqual(zh.review_pack(args), 0)
        pack = (root / "pack.md").read_text(encoding="utf-8")
        self.assertIn("+x = 7", pack)

    def test_review_pack_staged_secret_never_packed(self):
        root = self._git_repo()
        git = shutil.which("git")
        (root / "secrets").mkdir()
        (root / "secrets" / "prod.txt").write_text("TOKEN=abc\n",
                                                   encoding="utf-8")
        subprocess.run([git, "add", "secrets/prod.txt"], cwd=root,
                       check=True, capture_output=True)
        self.assertEqual(zh.review_pack(self._pack_args(root)), 0)
        pack = (root / "pack.md").read_text(encoding="utf-8")
        self.assertNotIn("TOKEN=abc", pack)
        self.assertIn("secret-shaped path", pack)

    def test_review_pack_subdirectory_default_output(self):
        root = self._git_repo()
        (root / "app.py").write_text("x = 11\n", encoding="utf-8")
        sub = root / "sub"
        sub.mkdir()
        os.chdir(sub)
        args = types.SimpleNamespace(base="HEAD", out=None, max_bytes=None)
        self.assertEqual(zh.review_pack(args), 0)
        self.assertTrue((root / ".slopthreshold" / "review-pack.md").is_file())
        self.assertFalse((sub / ".slopthreshold").exists())

    def test_review_pack_diff_section_within_cap(self):
        root = self._git_repo()
        (root / "app.py").write_text("x = 1\n" + "y = 2\n" * 500,
                                     encoding="utf-8")
        args = self._pack_args(root, max_bytes=1000)
        zh.review_pack(args)
        pack = (root / "pack.md").read_text(encoding="utf-8")
        diff_section = pack.split("## Diff", 1)[1].split("## Guide", 1)[0]
        self.assertLessEqual(len(diff_section.encode()), 1100)
        self.assertIn("truncated by pack cap", diff_section)

    def test_changed_pins_from_staged_props(self):
        root = self._git_repo()
        git = shutil.which("git")
        (root / "Directory.Packages.props").write_text(
            '<Project><ItemGroup>'
            '<PackageVersion Include="Serilog" Version="3.0.0" />'
            '<PackageVersion Include="Dapper" Version="2.0.0" />'
            '</ItemGroup></Project>\n', encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        subprocess.run([git, "commit", "-qm", "pins"], cwd=root,
                       check=True, capture_output=True)
        (root / "Directory.Packages.props").write_text(
            '<Project><ItemGroup>'
            '<PackageVersion Include="Serilog" Version="4.0.0" />'
            '<PackageVersion Include="Dapper" Version="2.0.0" />'
            '<PackageVersion Include="Polly" Version="8.0.0" />'
            '</ItemGroup></Project>\n', encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        changed, total = zh._changed_pins(["Directory.Packages.props"])
        self.assertEqual(changed, [("Polly", "8.0.0"), ("Serilog", "4.0.0")])
        self.assertEqual(total, 3)

    def test_props_pins_bom_and_encoding_declaration(self):
        pins = zh._props_pins(
            '\ufeff<?xml version="1.0" encoding="utf-8"?>\n'
            '<Project><ItemGroup>'
            '<PackageVersion Include="Serilog" Version="4.0.0" />'
            '</ItemGroup></Project>')
        self.assertEqual(pins, {"Serilog": "4.0.0"})

    def test_props_pins_malformed_raises(self):
        with self.assertRaises(ValueError):
            zh._props_pins('<Project><PackageVersion Include="X"')

    def test_changed_pins_staged_deletion_and_property_versions(self):
        root = self._git_repo()
        git = shutil.which("git")
        (root / "Directory.Packages.props").write_text(
            '<Project><ItemGroup>'
            '<PackageVersion Include="Serilog" Version="$(SerilogVersion)" />'
            '<PackageVersion Include="Dapper" Version="2.0.0" />'
            '</ItemGroup></Project>\n', encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        subprocess.run([git, "commit", "-qm", "pins"], cwd=root,
                       check=True, capture_output=True)
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        changed, _total = zh._changed_pins(["Directory.Packages.props"])
        # Moved-pins-only: staged text equals HEAD and the property
        # did not move, so unchanged pins grade nothing.
        self.assertEqual(changed, [])
        subprocess.run([git, "rm", "-q", "Directory.Packages.props"],
                       cwd=root, check=True, capture_output=True)
        changed, total = zh._changed_pins(["Directory.Packages.props"])
        self.assertEqual((changed, total), ([], 0))

    def test_changed_pins_staged_property_bump_alone(self):
        root = self._git_repo()
        git = shutil.which("git")
        (root / "Directory.Build.props").write_text(
            "<Project><PropertyGroup>"
            "<SerilogVersion>3.0.0</SerilogVersion>"
            "</PropertyGroup></Project>\n", encoding="utf-8")
        (root / "Directory.Packages.props").write_text(
            '<Project><ItemGroup>'
            '<PackageVersion Include="Serilog" Version="$(SerilogVersion)" />'
            '<PackageVersion Include="Dapper" Version="2.0.0" />'
            '</ItemGroup></Project>\n', encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        subprocess.run([git, "commit", "-qm", "pins"], cwd=root,
                       check=True, capture_output=True)
        (root / "Directory.Build.props").write_text(
            "<Project><PropertyGroup>"
            "<SerilogVersion>4.0.0</SerilogVersion>"
            "</PropertyGroup></Project>\n", encoding="utf-8")
        subprocess.run([git, "add", "Directory.Build.props"], cwd=root,
                       check=True, capture_output=True)
        changed, total = zh._changed_pins(["Directory.Build.props"])
        self.assertEqual(changed, [("Serilog", "4.0.0")])
        self.assertEqual(total, 2)

    def test_changed_lines_parses_hunks(self):
        root = self._git_repo()
        git = shutil.which("git")
        (root / "a.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        subprocess.run([git, "commit", "-qm", "base"], cwd=root,
                       check=True, capture_output=True)
        (root / "a.txt").write_text("one\nTWO\nthree\nfour\n", encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        changed = zh._changed_lines(True)
        self.assertEqual(changed.get("a.txt"), {2, 4})

    def test_changed_lines_deletion_only_file_kept(self):
        root = self._git_repo()
        git = shutil.which("git")
        (root / "a.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        subprocess.run([git, "commit", "-qm", "base"], cwd=root,
                       check=True, capture_output=True)
        (root / "a.txt").write_text("one\nthree\n", encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        changed = zh._changed_lines(True)
        self.assertIn("a.txt", changed)

    def test_changed_pins_vs_base(self):
        root = self._git_repo()
        git = shutil.which("git")
        (root / "Directory.Packages.props").write_text(
            '<Project><ItemGroup>'
            '<PackageVersion Include="Serilog" Version="3.0.0" />'
            '</ItemGroup></Project>\n', encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        subprocess.run([git, "commit", "-qm", "pins"], cwd=root,
                       check=True, capture_output=True)
        (root / "Directory.Packages.props").write_text(
            '<Project><ItemGroup>'
            '<PackageVersion Include="Serilog" Version="4.0.0" />'
            '</ItemGroup></Project>\n', encoding="utf-8")
        changed, total, _base, _degraded, errors, _drift = zh._changed_pins_vs_base("HEAD")
        self.assertEqual(errors, [])
        self.assertEqual(changed, [("Serilog", "4.0.0")])
        self.assertEqual(total, 1)

    def test_neutral_guide_wrong_shape_is_error(self):
        self.assertIn("must be true or false",
                      zh._zh_config_shape_error({"neutral_guide": "yes"}))
        self.assertEqual(zh._zh_config_shape_error({"neutral_guide": True}), "")

    def test_check_tags_passes_neutral_flag_from_config(self):
        captured = {}

        def fake_run(cmd, cwd=None):
            captured["cmd"] = cmd
            return 0, "tags ok"

        with (mock.patch.object(zh, "ZH_CONFIG", {"neutral_guide": True}),
              mock.patch.object(zh, "find_tool", return_value="validator.py"),
              mock.patch.object(zh, "find_guide", return_value="docs/STYLE_GUIDE.md"),
              mock.patch.object(zh, "run", fake_run)):
            outcome = zh.check_tags(types.SimpleNamespace(guide=None))
        self.assertEqual(outcome["status"], "pass")
        self.assertIn("--neutral", captured["cmd"])

    def test_pins_in_text_csproj_inline_refs(self):
        pins = zh._pins_in_text(
            "App.csproj",
            '<PackageReference Include="Serilog" Version="4.0.0" />')
        self.assertEqual(pins, {"Serilog": "4.0.0"})

    def test_changed_pins_ignores_non_pin_files(self):
        self.assertEqual(zh._changed_pins(["README.md"]), ([], 0))

    def test_changed_pins_new_staged_props_grades_every_pin(self):
        root = self._git_repo()
        git = shutil.which("git")
        (root / "Directory.Packages.props").write_text(
            '<Project><ItemGroup>'
            '<PackageVersion Include="Serilog" Version="4.0.0" />'
            '</ItemGroup></Project>\n', encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        changed, total = zh._changed_pins(["Directory.Packages.props"])
        self.assertEqual(changed, [("Serilog", "4.0.0")])
        self.assertEqual(total, 1)

    def test_changed_pins_unparsable_baseline_grades_every_pin(self):
        root = self._git_repo()
        git = shutil.which("git")
        (root / "Directory.Packages.props").write_text(
            "<Project><PackageVersion Include=\"X\"\n", encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        subprocess.run([git, "commit", "-qm", "broken pins"], cwd=root,
                       check=True, capture_output=True)
        (root / "Directory.Packages.props").write_text(
            '<Project><ItemGroup>'
            '<PackageVersion Include="Serilog" Version="4.0.0" />'
            '</ItemGroup></Project>\n', encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        changed, _total = zh._changed_pins(["Directory.Packages.props"])
        self.assertEqual(changed, [("Serilog", "4.0.0")])

    def test_changed_pins_malformed_staged_props_raises(self):
        root = self._git_repo()
        git = shutil.which("git")
        (root / "Directory.Packages.props").write_text(
            "<Project><PackageVersion Include=\"X\"\n", encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        with self.assertRaises(RuntimeError):
            zh._changed_pins(["Directory.Packages.props"])

    def test_changed_pins_git_show_index_failure_raises(self):
        def fake_run(cmd, cwd=None):
            if cmd[:2] == ["git", "show"]:
                return 1, "fatal"
            return 0, ""

        with mock.patch.object(zh, "run", fake_run), self.assertRaises(RuntimeError):
            zh._changed_pins(["Directory.Packages.props"])

    def test_changed_pins_git_show_head_failure_raises(self):
        props = ('<Project><ItemGroup>'
                 '<PackageVersion Include="Serilog" Version="4.0.0" />'
                 '</ItemGroup></Project>')

        def fake_run(cmd, cwd=None):
            if cmd[:2] == ["git", "show"] and cmd[2].startswith(":"):
                return 0, props
            if cmd[:2] == ["git", "show"]:
                return 1, "fatal"
            return 0, ""

        with mock.patch.object(zh, "run", fake_run), self.assertRaises(RuntimeError):
            zh._changed_pins(["Directory.Packages.props"])

    def test_check_health_staged_malformed_props_fails(self):
        root = self._git_repo()
        git = shutil.which("git")
        (root / "Directory.Packages.props").write_text(
            "<Project><PackageVersion Include=\"X\"\n", encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        with (mock.patch.object(zh, "find_tool", return_value="health.py"),
              mock.patch.object(zh, "staged_files",
                                return_value=["Directory.Packages.props"])):
            outcome = zh.check_health(types.SimpleNamespace(staged=True))
        self.assertEqual(outcome["status"], "fail")

    def test_check_health_staged_grades_changed_pins(self):
        root = self._git_repo()
        git = shutil.which("git")
        (root / "Directory.Packages.props").write_text(
            '<Project><ItemGroup>'
            '<PackageVersion Include="Serilog" Version="3.0.0" />'
            '</ItemGroup></Project>\n', encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        subprocess.run([git, "commit", "-qm", "pins"], cwd=root,
                       check=True, capture_output=True)
        (root / "Directory.Packages.props").write_text(
            '<Project><ItemGroup>'
            '<PackageVersion Include="Serilog" Version="4.0.0" />'
            '</ItemGroup></Project>\n', encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        with (mock.patch.object(zh, "find_tool", return_value="health.py"),
              mock.patch.object(zh, "staged_files",
                                return_value=["Directory.Packages.props"]),
              mock.patch.object(zh, "_health_results",
                                return_value=("pass", ["graded"]))):
            outcome = zh.check_health(types.SimpleNamespace(staged=True))
        self.assertEqual(outcome["status"], "pass")
        self.assertIn("1 changed NuGet pin(s) graded", outcome["detail"])

    def test_staged_text_raises_when_show_fails_but_path_exists(self):
        def fake_run(cmd):
            if cmd[1] == "show":
                return 1, ""
            return 0, ""

        with (mock.patch.object(zh, "run", side_effect=fake_run),
              self.assertRaises(RuntimeError)):
            zh._staged_text("Directory.Packages.props", "HEAD")

    def test_staged_health_npm_and_unchanged_paths(self):
        root = self._git_repo()
        git = shutil.which("git")
        (root / "package.json").write_text(
            '{"dependencies": {"left-pad": "^1.0.0"}}\n', encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        args = types.SimpleNamespace(staged=True)
        with mock.patch.object(zh, "find_tool", return_value="health.py"), \
                mock.patch.object(zh, "_health_results",
                                  return_value=("pass", ["ok"])) as results:
            outcome = zh.check_health(args)
        self.assertEqual(outcome["status"], "pass")
        targets = results.call_args[0][1]
        self.assertIn(["--npm", "package.json"], targets)


    def test_props_pins_all_xml_forms(self):
        pins = zh._props_pins(
            '<Project><ItemGroup>'
            '<PackageVersion Version="1.0.0" Include="AttrFirst" />'
            "<PackageVersion Include='Single' Version='2.0.0' />"
            '<PackageVersion Include="Elem"><Version>3.0.0</Version></PackageVersion>'
            '<PackageVersion Update="Upd" Version="4.0.0" />'
            '</ItemGroup></Project>')
        self.assertEqual(pins, {"AttrFirst": "1.0.0", "Single": "2.0.0",
                                "Elem": "3.0.0", "Upd": "4.0.0"})

    def test_review_pack_rejects_nonpositive_cap(self):
        root = self._git_repo()
        (root / "app.py").write_text("x = 8\n", encoding="utf-8")
        args = self._pack_args(root, max_bytes=0)
        self.assertEqual(zh.review_pack(args), 2)

    def test_review_pack_rejects_unknown_or_option_like_base(self):
        root = self._git_repo()
        (root / "app.py").write_text("x = 2\n", encoding="utf-8")
        for bad in ("no-such-ref", "--upload-pack=touch", "-x", "a..b"):
            args = self._pack_args(root, base=bad)
            self.assertEqual(zh.review_pack(args), 2, bad)
            self.assertFalse((root / "pack.md").exists(), bad)

    def test_review_pack_base_by_commit_sha(self):
        root = self._git_repo()
        git = shutil.which("git")
        head = subprocess.run([git, "rev-parse", "HEAD"], cwd=root,
                              check=True, capture_output=True,
                              text=True).stdout.strip()
        (root / "app.py").write_text("x = 2\n", encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        subprocess.run([git, "commit", "-qm", "change"], cwd=root,
                       check=True, capture_output=True)
        for ref in (head, head[:8]):
            args = self._pack_args(root, base=ref)
            self.assertEqual(zh.review_pack(args), 0, ref)
            pack = (root / "pack.md").read_text(encoding="utf-8")
            self.assertIn("+x = 2", pack)

    def test_review_pack_out_outside_repo_rejected(self):
        root = self._git_repo()
        (root / "app.py").write_text("x = 2\n", encoding="utf-8")
        escape = root.parent / f"escape-{root.name}.md"
        self.addCleanup(lambda: escape.unlink(missing_ok=True))
        for out in (str(escape), f"../escape-{root.name}.md"):
            args = self._pack_args(root, out=out)
            self.assertEqual(zh.review_pack(args), 2, out)
            self.assertFalse(escape.exists(), out)

    def test_review_pack_out_segment_allowlist(self):
        root = self._git_repo()
        (root / "app.py").write_text("x = 2\n", encoding="utf-8")
        for bad in ("sub/../pack.md", "../pack.md", "sub/../../pack.md",
                    "pack|md", ".hidden/../pack.md"):
            args = self._pack_args(root, out=bad)
            self.assertEqual(zh.review_pack(args), 2, bad)
        args = self._pack_args(root, out=str(root / "pack|md"))
        self.assertEqual(zh.review_pack(args), 2)
        args = self._pack_args(root, out=".slopthreshold/my pack.md")
        self.assertEqual(zh.review_pack(args), 0)
        self.assertTrue((root / ".slopthreshold" / "my pack.md").is_file())

    def test_review_pack_invalid_base_tombstone_omits_value(self):
        root = self._git_repo()
        (root / "app.py").write_text("x = 2\n", encoding="utf-8")
        (root / "pack.md").write_text(
            "# Fresh-session review pack (mechanical - no author prose)\nold\n",
            encoding="utf-8")
        args = self._pack_args(root, base="--upload-pack=touch")
        self.assertEqual(zh.review_pack(args), 2)
        pack = (root / "pack.md").read_text(encoding="utf-8")
        self.assertIn("Invalid --base ref.", pack)
        self.assertNotIn("upload-pack", pack)

    def test_review_pack_out_relative_inside_repo(self):
        root = self._git_repo()
        (root / "app.py").write_text("x = 2\n", encoding="utf-8")
        sub = root / "sub"
        sub.mkdir()
        os.chdir(sub)
        args = self._pack_args(root, out="pack.md")
        self.assertEqual(zh.review_pack(args), 0)
        self.assertTrue((sub / "pack.md").is_file())

    def test_review_pack_tombstones_stale_pack(self):
        root = self._git_repo()
        (root / "pack.md").write_text(
            "# Fresh-session review pack (mechanical - no author prose)\nold\n",
            encoding="utf-8")
        self.assertEqual(zh.review_pack(self._pack_args(root)), 2)
        pack = (root / "pack.md").read_text(encoding="utf-8")
        self.assertIn("# No review pack generated", pack)
        self.assertIn("No changes vs HEAD", pack)

    def test_review_pack_not_a_git_repo(self):
        root = self._repo()
        (root / "pack.md").write_text(
            "# Fresh-session review pack (mechanical - no author prose)\nold\n",
            encoding="utf-8")
        args = types.SimpleNamespace(base="HEAD", out="pack.md",
                                     max_bytes=None)
        self.assertEqual(zh.review_pack(args), 2)
        self.assertIn("Not a git repository",
                      (root / "pack.md").read_text(encoding="utf-8"))

    def test_review_pack_write_failure_is_setup_error(self):
        root = self._git_repo()
        (root / "app.py").write_text("x = 2\n", encoding="utf-8")
        (root / "pack.md").mkdir()
        self.assertEqual(zh.review_pack(self._pack_args(root)), 2)

    def test_review_pack_rename_in_base_diff(self):
        root = self._git_repo()
        git = shutil.which("git")
        subprocess.run([git, "branch", "base"], cwd=root, check=True,
                       capture_output=True)
        subprocess.run([git, "mv", "app.py", "renamed.py"], cwd=root,
                       check=True, capture_output=True)
        subprocess.run([git, "commit", "-qm", "rename"], cwd=root,
                       check=True, capture_output=True)
        args = self._pack_args(root, base="base")
        self.assertEqual(zh.review_pack(args), 0)
        pack = (root / "pack.md").read_text(encoding="utf-8")
        self.assertIn("| renamed.py |", pack)
        self.assertIn("rename to renamed.py", pack)

    def test_review_pack_missing_guide_and_missing_rule(self):
        root = self._git_repo()
        (root / "docs" / "style-guide.md").write_text(
            "- **ST-ERR-03 [REQUIRED]** Never swallow errors silently.\n"
            "  Continuation line stays with its rule.\n",
            encoding="utf-8")
        git = shutil.which("git")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        subprocess.run([git, "commit", "-qm", "guide"], cwd=root,
                       check=True, capture_output=True)
        (root / "app.py").write_text(
            "# ST-ERR-03 and ST-ZZZ-99\nx = 2\n", encoding="utf-8")
        self.assertEqual(zh.review_pack(self._pack_args(root)), 0)
        pack = (root / "pack.md").read_text(encoding="utf-8")
        self.assertIn("Continuation line stays with its rule", pack)
        self.assertIn("not found in the guide: ST-ZZZ-99", pack)

    def test_review_pack_without_guide(self):
        root = self._repo()
        git = shutil.which("git")
        for cmd in ([git, "init", "-q"], [git, "config", "user.email", "t@t"],
                    [git, "config", "user.name", "T"]):
            subprocess.run(cmd, cwd=root, check=True, capture_output=True)
        (root / "app.py").write_text("x = 1\n", encoding="utf-8")
        subprocess.run([git, "add", "-A"], cwd=root, check=True,
                       capture_output=True)
        subprocess.run([git, "commit", "-qm", "base"], cwd=root,
                       check=True, capture_output=True)
        (root / "app.py").write_text("x = 2\n", encoding="utf-8")
        self.assertEqual(zh.review_pack(self._pack_args(root)), 0)
        pack = (root / "pack.md").read_text(encoding="utf-8")
        self.assertIn("No readable style guide", pack)

    def test_review_pack_verify_commands_cover_stacks(self):
        root = self._git_repo()
        (root / "App.csproj").write_text("<Project />\n", encoding="utf-8")
        (root / "package.json").write_text(
            '{"scripts": {"test": "node --test"}}', encoding="utf-8")
        (root / "tools").mkdir()
        (root / "tools" / "test_dummy.py").write_text("x = 1\n",
                                                      encoding="utf-8")
        (root / "app.py").write_text("x = 2\n", encoding="utf-8")
        self.assertEqual(zh.review_pack(self._pack_args(root)), 0)
        pack = (root / "pack.md").read_text(encoding="utf-8")
        self.assertIn("dotnet build", pack)
        self.assertIn("npm test", pack)
        self.assertIn("Python test command", pack)

    def test_review_pack_incomplete_diff_fails_loudly(self):
        root = self._git_repo()
        (root / "app.py").write_text("x = 2\n", encoding="utf-8")
        with mock.patch.object(zh, "_pack_file_diff",
                               return_value=("(diff unavailable)", False)):
            self.assertEqual(zh.review_pack(self._pack_args(root)), 1)
        pack = (root / "pack.md").read_text(encoding="utf-8")
        self.assertIn("could not be diffed", pack)

    def test_review_pack_git_failure_is_setup_error(self):
        root = self._git_repo()
        (root / "app.py").write_text("x = 2\n", encoding="utf-8")
        with mock.patch.object(zh, "_pack_changed_files", return_value=None):
            self.assertEqual(zh.review_pack(self._pack_args(root)), 2)

    def test_pack_helpers(self):
        root = self._git_repo()
        self.assertEqual(zh._pack_sum_counts("2", "3"), "5")
        self.assertEqual(zh._pack_sum_counts("-", "-"), "-")
        self.assertEqual(zh._pack_sort_key(("a.py", "1", "0"))[0], 0)
        self.assertEqual(zh._pack_sort_key(("test_a.py", "1", "0"))[0], 1)
        self.assertEqual(zh._pack_sort_key(("notes.md", "1", "0"))[0], 2)
        self.assertEqual(zh._pack_sort_key(("package-lock.json", "1", "0"))[0], 3)
        self.assertEqual(zh._pack_resolve_base(root, "HEAD"), ("HEAD", "HEAD"))
        self.assertIsNone(zh._pack_resolve_base(root, "nope"))
        self.assertIsNone(zh._pack_resolve_base(root, "--help"))
        inside = zh._pack_out_path(root, "pack.md")
        self.assertEqual(inside, (root / "pack.md").resolve())
        self.assertIsNone(zh._pack_out_path(root, "../escape.md"))
        header = zh._pack_header(root, "HEAD", "HEAD", [], [], ["x.py"])
        self.assertTrue(any("could not be diffed" in ln for ln in header))

    def test_pack_untracked_diff_edges(self):
        root = self._git_repo()
        (root / "big.py").write_text("y = 1\n" * 100, encoding="utf-8")
        text, ok = zh._pack_untracked_diff(root, "big.py", 50)
        self.assertTrue(ok)
        self.assertIn("truncated by pack cap", text)
        (root / "lossy.py").write_bytes(b"x = '\xff'\n")
        text, ok = zh._pack_untracked_diff(root, "lossy.py", 1000)
        self.assertTrue(ok)
        self.assertIn("lossy", text)
        text, ok = zh._pack_untracked_diff(root, "missing.py", 100)
        self.assertTrue(ok)
        self.assertIn("not a regular file", text)
        try:
            (root / "link.py").symlink_to("app.py")
        except OSError:
            self.skipTest("symlinks unavailable")
        text, ok = zh._pack_untracked_diff(root, "link.py", 100)
        self.assertTrue(ok)
        self.assertIn("symlink to", text)

    def test_pack_git_failure_branches(self):
        root = self._git_repo()
        with mock.patch.object(zh, "_pack_git", return_value=(1, "")):
            self.assertIsNone(zh._pack_numstat(root, "HEAD"))
            _text, ok = zh._pack_file_diff(root, "HEAD", "app.py", "1")
            self.assertFalse(ok)
            self.assertIsNone(zh._pack_resolve_base(root, "main"))
            self.assertIsNone(
                zh._pack_changed_files(root, "HEAD", root / "pack.md"))
        with mock.patch.object(zh, "_pack_git",
                               side_effect=[(0, ""), (1, "")]):
            self.assertIsNone(
                zh._pack_changed_files(root, "HEAD", root / "pack.md"))
        sha = "a" * 40
        refs = f"garbage line\nrefs/heads/main {sha}\n"

        def fake_git(_root, git_args):
            return (0, refs) if git_args[0] == "for-each-ref" else (0, "")

        with mock.patch.object(zh, "_pack_git", side_effect=fake_git):
            self.assertEqual(zh._pack_resolve_base(root, "main"), (sha, "main"))
            self.assertEqual(zh._pack_resolve_base(root, sha), (sha, sha))
            self.assertEqual(zh._pack_resolve_base(root, sha[:8]), (sha, sha))

    def test_pack_untracked_read_failure(self):
        root = self._git_repo()
        (root / "big.py").write_text("y = 1\n", encoding="utf-8")
        original = pathlib.Path.open

        def flaky(self, *args, **kwargs):
            if self.name == "big.py":
                raise OSError("unreadable")
            return original(self, *args, **kwargs)

        with mock.patch.object(zh.pathlib.Path, "open", flaky):
            text, ok = zh._pack_untracked_diff(root, "big.py", 100)
        self.assertFalse(ok)
        self.assertIn("cannot read file", text)

    def test_pack_rules_guide_states(self):
        root = self._git_repo()
        with mock.patch.object(zh, "_pack_guide_lines", return_value=None):
            _r, _i, missing, found = zh._pack_rules(root, "see ST-ERR-03")
        self.assertFalse(found)
        self.assertEqual(missing, ["ST-ERR-03"])
        with mock.patch.object(zh, "_pack_guide_lines", return_value=[]):
            _r, _i, _m, found = zh._pack_rules(root, "see ST-ERR-03")
        self.assertFalse(found)

    def test_pack_guide_unreadable(self):
        root = self._git_repo()
        original = pathlib.Path.read_text

        def flaky(self, *args, **kwargs):
            if self.name == "style-guide.md":
                raise OSError("unreadable")
            return original(self, *args, **kwargs)

        with mock.patch.object(zh.pathlib.Path, "read_text", flaky):
            self.assertEqual(zh._pack_guide_lines(root), [])

    def test_pack_check_output_truncates(self):
        root = self._git_repo()
        noisy = "\n".join(["SKIP demo"] + [f"line {i}" for i in range(200)])
        with mock.patch.object(zh, "run", return_value=(1, noisy)):
            sections = zh._pack_check_output(root)
        joined = "\n".join(sections)
        self.assertIn("truncated by pack cap", joined)
        self.assertIn("NOT VERIFIED", joined)

    def test_pack_verify_commands_npm_unreadable(self):
        root = self._git_repo()
        (root / "package.json").write_text('{"test": 1}', encoding="utf-8")
        original = pathlib.Path.read_text

        def flaky(self, *args, **kwargs):
            if self.name == "package.json":
                raise OSError("unreadable")
            return original(self, *args, **kwargs)

        with mock.patch.object(zh.pathlib.Path, "read_text", flaky):
            commands = zh._pack_verify_commands(root)
        self.assertFalse(any("npm test" in c for c in commands))

    def test_pack_write_and_tombstone_refuse_escape(self):
        root = self._git_repo()
        outside = root.parent / f"outside-{root.name}.md"
        self.addCleanup(lambda: outside.unlink(missing_ok=True))
        error = zh._pack_write(root, outside, "pack")
        self.assertIn("escapes", error)
        self.assertFalse(outside.exists())
        outside.write_text(
            "# Fresh-session review pack (mechanical - no author prose)\nold\n",
            encoding="utf-8")
        zh._pack_tombstone(root, outside, "reason")
        self.assertIn("old", outside.read_text(encoding="utf-8"))

    def test_pack_write_inside_root(self):
        root = self._git_repo()
        target = root / "sub" / "pack.md"
        self.assertEqual(zh._pack_write(root, target, "pack body"), "")
        self.assertEqual(target.read_text(encoding="utf-8"), "pack body")
        self.assertFalse((root / "sub" / "pack.md.tmp").exists())
        error = zh._pack_write(root, root, "pack body")
        self.assertTrue(error)

    def test_pack_numstat_entry_and_ref_diff(self):
        root = self._git_repo()
        entry, nxt = zh._pack_numstat_entry(["1", "2"], [], 0)
        self.assertIsNone(entry)
        self.assertEqual(nxt, 0)
        entry, nxt = zh._pack_numstat_entry(
            ["0", "0", ""], ["old.py", "new.py"], 0)
        self.assertEqual(entry, ("new.py", "0", "0", "old.py"))
        self.assertEqual(nxt, 2)
        with mock.patch.object(zh, "_pack_git", return_value=(0, "  \n")):
            text, ok = zh._pack_ref_diff(root, "HEAD", [":(literal)app.py"],
                                         False)
        self.assertEqual((text, ok), ("", True))
        with mock.patch.object(zh, "_pack_git", return_value=(1, "")):
            text, ok = zh._pack_ref_diff(root, "HEAD", [":(literal)app.py"],
                                         False)
        self.assertFalse(ok)

    def test_pack_tombstone_failure_warns(self):
        root = self._git_repo()
        stale = root / "pack.md"
        stale.write_text(
            "# Fresh-session review pack (mechanical - no author prose)\nold\n",
            encoding="utf-8")
        with mock.patch.object(zh, "_pack_write", return_value="disk full"):
            zh._pack_tombstone(root, stale, "reason")
        self.assertIn("old", stale.read_text(encoding="utf-8"))
        original = pathlib.Path.read_text

        def flaky(self, *args, **kwargs):
            if self.name == "pack.md":
                raise OSError("unreadable")
            return original(self, *args, **kwargs)

        with mock.patch.object(zh.pathlib.Path, "read_text", flaky):
            zh._pack_tombstone(root, stale, "reason")

    def test_case_insensitive_package_grouping(self):
        root = self._repo()
        (root / "A.csproj").write_text(
            '<Project><ItemGroup><PackageReference Include="Serilog" '
            'Version="4.0.0" /></ItemGroup></Project>\n', encoding="utf-8")
        (root / "B.csproj").write_text(
            '<Project><ItemGroup><PackageReference Include="serilog" '
            'Version="4.0.0" /></ItemGroup></Project>\n', encoding="utf-8")
        versions, _files = zh._inline_package_versions(root)
        self.assertEqual(versions, {"Serilog": {"4.0.0"}})
