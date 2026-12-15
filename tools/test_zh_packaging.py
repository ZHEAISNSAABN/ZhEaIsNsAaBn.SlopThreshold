"""Packaging/EOL gate (zh packaging, ST-DEP-14).

Unittest style: the CI tool unit-test step runs unittest without
pytest. ZH_TODAY pins the clock so EOL verdicts are stable.
"""

import importlib.util
import json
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
    spec = importlib.util.spec_from_file_location(
        name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


zh = _load("zh")

PYPROJECT = (
    '[project]\nname = "demo"\nversion = "1.0.0"\n'
    'readme = "README.md"\nlicense = "MIT"\n'
    'requires-python = ">=3.12"\n')


def _args(**overrides):
    base = {"staged": False, "command": "packaging"}
    base.update(overrides)
    return types.SimpleNamespace(**base)


class PackagingGateTests(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.cwd)
        for patcher in (
                mock.patch.object(zh, "ZH_CONFIG", {}),
                mock.patch.dict(os.environ,
                                {"ZH_TODAY": "2026-12-15"})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_complete_pyproject_passes(self):
        self.write("pyproject.toml", PYPROJECT)
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "pass")
        self.assertIn("ST-DEP-14", res["detail"])

    def test_missing_metadata_fails(self):
        self.write("pyproject.toml",
                   '[project]\nname = "demo"\n')
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("version missing", res["detail"])
        self.assertIn("license missing", res["detail"])

    def test_eol_python_floor_fails(self):
        self.write("pyproject.toml", PYPROJECT.replace(
            ">=3.12", ">=3.9"))
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("python3.9 is end-of-life", res["detail"])

    def test_eol_within_six_months_warns(self):
        with mock.patch.dict(os.environ,
                             {"ZH_TODAY": "2027-06-01"}):
            self.write("pyproject.toml", PYPROJECT.replace(
                ">=3.12", ">=3.11"))
            res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "warn")
        self.assertIn("within six months", res["detail"])

    def test_allow_with_reason_excuses_eol(self):
        self.write("pyproject.toml", PYPROJECT.replace(
            ">=3.12", ">=3.10"))
        self.write(".slopthreshold/packaging.json", json.dumps(
            {"allow": {"python3.10":
                       "supports older distro python"}}))
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "pass")
        self.assertIn("allowed", res["detail"])

    def test_allow_without_reason_fails(self):
        self.write("pyproject.toml", PYPROJECT)
        self.write(".slopthreshold/packaging.json", json.dumps(
            {"allow": {"python3.10": "legacy"}}))
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("needs a reason", res["detail"])

    def test_package_json_eol_node_fails(self):
        self.write("package.json", json.dumps({
            "name": "demo", "version": "1.0.0", "license": "MIT",
            "engines": {"node": ">=18"}}))
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("node18 is end-of-life", res["detail"])

    def test_package_json_private_skips_license(self):
        self.write("package.json", json.dumps({
            "name": "demo", "version": "1.0.0", "private": True,
            "engines": {"node": ">=24"}}))
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "pass")

    def test_csproj_eol_tfm_fails(self):
        self.write("src/App/App.csproj",
                   "<Project><PropertyGroup>"
                   "<TargetFramework>net6.0</TargetFramework>"
                   "</PropertyGroup></Project>")
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("net6.0 is end-of-life", res["detail"])

    def test_csproj_multi_target_grades_each(self):
        self.write("App.csproj",
                   "<Project><PropertyGroup>"
                   "<TargetFrameworks>net8.0;net10.0"
                   "</TargetFrameworks>"
                   "</PropertyGroup></Project>")
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("net8.0 is end-of-life", res["detail"])

    def test_dockerfile_latest_fails_pinned_passes(self):
        self.write("Dockerfile", "FROM python:latest\n")
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("not pinned", res["detail"])
        self.write("Dockerfile",
                   "FROM python:3.12-slim AS build\n"
                   "FROM build\n")
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "pass")

    def test_workflow_unpinned_action_fails(self):
        self.write(".github/workflows/ci.yml",
                   "steps:\n  - uses: actions/checkout@v4\n")
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("ST-CI-01", res["detail"])
        self.write(".github/workflows/ci.yml",
                   "steps:\n  - uses: actions/checkout@"
                   + "a" * 40 + "\n  - uses: ./.github/actions/x\n"
                   "  - uses: $/.github/workflows/y.yml\n")
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "pass")

    def test_composite_skips_until_opted_in(self):
        self.write("pyproject.toml", PYPROJECT)
        res = zh.check_packaging(_args(command="check"))
        self.assertEqual(res["status"], "skip")
        self.assertIn("pending decision", res["detail"])

    def test_no_targets_skips(self):
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "skip")

    def test_adopt_group_registered(self):
        group = zh._feature_group_by_id("packaging")
        self.assertIsNotNone(group)
        self.assertEqual(group["placement"]["semi-smelly"],
                         "committed")
        self.assertFalse(group["templates"]["stealth"])
        self.assertFalse(zh._legacy_decisions()["packaging"])

    def test_doctor_row_and_bad_config(self):
        self.assertEqual(zh._doctor_packaging_row()["status"],
                         "pass")
        self.write(".slopthreshold/packaging.json", "{not json")
        self.assertEqual(zh._doctor_packaging_row()["status"],
                         "warn")
        self.write("pyproject.toml", PYPROJECT)
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("does not parse", res["detail"])

    def test_no_project_table_and_missing_floor_warn(self):
        self.write("pyproject.toml", "[build-system]\n")
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "warn")
        self.assertIn("no [project] table", res["detail"])
        self.write("pyproject.toml", PYPROJECT.replace(
            'requires-python = ">=3.12"\n', ""))
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "warn")
        self.assertIn("requires-python floor missing",
                      res["detail"])

    def test_dynamic_metadata_counts_present(self):
        self.write("pyproject.toml",
                   '[project]\nname = "demo"\n'
                   'dynamic = ["version", "readme", "license"]\n'
                   'requires-python = ">=3.12"\n')
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "pass")

    def test_netstandard_and_props_and_digest(self):
        self.write("Directory.Build.props",
                   "<Project><PropertyGroup>"
                   "<TargetFramework>netstandard2.0"
                   "</TargetFramework>"
                   "</PropertyGroup></Project>")
        self.write("Dockerfile",
                   "FROM python@sha256:" + "a" * 64 + "\n")
        res = zh.check_packaging(_args())
        self.assertEqual(res["status"], "pass")
        self.assertIn("no EOL date", res["detail"])

    def test_staged_irrelevant_skips(self):
        self.write("pyproject.toml", PYPROJECT)
        with mock.patch.object(zh, "staged_files",
                               return_value=["src/app.py"]):
            res = zh.check_packaging(_args(staged=True))
        self.assertEqual(res["status"], "skip")
        with mock.patch.object(zh, "staged_files",
                               return_value=["pyproject.toml"]):
            res = zh.check_packaging(_args(staged=True))
        self.assertEqual(res["status"], "pass")

    def test_opt_in_via_feature_and_config(self):
        self.write("pyproject.toml", PYPROJECT)
        with mock.patch.object(zh, "ZH_CONFIG", {"adopt": {
                "features": {"packaging": True}}}):
            res = zh.check_packaging(_args(command="check"))
        self.assertEqual(res["status"], "pass")


if __name__ == "__main__":
    unittest.main()
