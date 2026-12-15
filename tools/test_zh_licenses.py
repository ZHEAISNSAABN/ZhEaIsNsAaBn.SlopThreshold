"""License allow-list gate (zh licenses, ST-DEP-13).

Unittest style: the CI tool unit-test step runs unittest without
pytest.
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


def _args(**overrides):
    base = {"staged": False, "command": "licenses"}
    base.update(overrides)
    return types.SimpleNamespace(**base)


class LicenseGateTests(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.cwd)
        patcher = mock.patch.object(zh, "ZH_CONFIG", {})
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def python_repo(self, license_expr):
        self.write("pyproject.toml",
                   '[project]\nname = "demo"\n'
                   'dependencies = ["widget"]\n')
        self.write(
            ".venv/lib/python3.12/site-packages/"
            "widget-1.0.dist-info/METADATA",
            f"Name: widget\nLicense-Expression: {license_expr}\n")

    def test_permissive_passes(self):
        self.python_repo("MIT")
        res = zh.check_licenses(_args())
        self.assertEqual(res["status"], "pass")

    def test_copyleft_fails(self):
        self.python_repo("GPL-3.0-only")
        res = zh.check_licenses(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("copyleft", res["detail"])
        self.assertIn("ST-DEP-13", res["detail"])

    def test_unknown_warns_not_fails(self):
        self.write("pyproject.toml",
                   '[project]\nname = "demo"\n'
                   'dependencies = ["not-installed-pkg"]\n')
        res = zh.check_licenses(_args())
        self.assertEqual(res["status"], "warn")
        self.assertIn("unknown offline", res["detail"])

    def test_or_expression_one_allowed_branch_passes(self):
        self.python_repo("GPL-3.0-only OR MIT")
        self.assertEqual(zh.check_licenses(_args())["status"],
                         "pass")

    def test_and_expression_copyleft_fails(self):
        self.python_repo("MIT AND GPL-3.0-only")
        self.assertEqual(zh.check_licenses(_args())["status"],
                         "fail")

    def test_package_exception_with_reason_passes(self):
        self.python_repo("AGPL-3.0-only")
        self.write(".slopthreshold/licenses.json", json.dumps({
            "allow_packages": {
                "widget": "internal tool only, never shipped"}}))
        res = zh.check_licenses(_args())
        self.assertEqual(res["status"], "pass")
        self.assertIn("allowed by exception", res["detail"])

    def test_package_exception_without_reason_fails(self):
        self.python_repo("AGPL-3.0-only")
        self.write(".slopthreshold/licenses.json", json.dumps({
            "allow_packages": {"widget": "ok"}}))
        res = zh.check_licenses(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("needs a reason", res["detail"])

    def test_allow_list_extension_via_zh_json(self):
        self.python_repo("Zlib")
        with mock.patch.object(zh, "ZH_CONFIG", {
                "licenses": {"allow": ["Zlib"]}}):
            res = zh.check_licenses(_args())
        self.assertEqual(res["status"], "pass")

    def test_unlisted_known_license_fails(self):
        self.python_repo("Zlib")
        res = zh.check_licenses(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("not on the allow-list", res["detail"])

    def test_node_modules_license(self):
        self.write("package.json", json.dumps(
            {"dependencies": {"left-pad": "1.0.0"}}))
        self.write("node_modules/left-pad/package.json",
                   json.dumps({"license": "SSPL-1.0"}))
        res = zh.check_licenses(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("copyleft", res["detail"])

    def test_nuget_nuspec_license(self):
        self.write("App.csproj",
                   '<Project><ItemGroup>'
                   '<PackageReference Include="Widget" '
                   'Version="1.0.0" /></ItemGroup></Project>')
        cache = self.root / "nuget"
        self.write("nuget/widget/1.0.0/widget.nuspec",
                   "<package><metadata><license "
                   'type="expression">Apache-2.0</license>'
                   "</metadata></package>")
        with mock.patch.dict(os.environ,
                             {"NUGET_PACKAGES": str(cache)}):
            res = zh.check_licenses(_args())
        self.assertEqual(res["status"], "pass")

    def test_composite_skips_until_opted_in(self):
        self.python_repo("GPL-3.0-only")
        res = zh.check_licenses(_args(command="check"))
        self.assertEqual(res["status"], "skip")
        self.assertIn("pending decision", res["detail"])

    def test_no_declared_deps_skips(self):
        res = zh.check_licenses(_args())
        self.assertEqual(res["status"], "skip")

    def test_adopt_group_pending_default_off(self):
        group = zh._feature_group_by_id("licenses")
        self.assertEqual(group["since"], "2.6.0")
        self.assertFalse(zh._legacy_decisions()["licenses"])
        self.assertEqual(group["placement"]["semi-smelly"],
                         "committed")
        self.assertEqual(group["placement"]["non-smelly"], "local")


if __name__ == "__main__":
    unittest.main()
