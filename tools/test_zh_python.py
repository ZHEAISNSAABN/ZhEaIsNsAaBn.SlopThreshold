"""Python support + stack-aware adopt placement.

Unittest style: the CI tool unit-test step runs unittest without pytest.
"""

import importlib.util
import os
import pathlib
import sys
import tempfile
import types
import unittest

TOOLS = pathlib.Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


zh = _load("zh")


def _repo(files):
    tmp = tempfile.mkdtemp()
    root = pathlib.Path(tmp)
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


class PythonKindDetectionTests(unittest.TestCase):
    def test_pyproject_plus_py_files_detected(self):
        root = _repo({"pyproject.toml": "[project]\n", "src/app.py": "x = 1\n"})
        self.assertTrue(zh._detect_python_kind(root))
        self.assertEqual(zh._resolve_adopt_kind(None, root), "python")

    def test_requirements_detected(self):
        root = _repo({"requirements.txt": "ruff\n", "main.py": "x = 1\n"})
        self.assertTrue(zh._detect_python_kind(root))

    def test_dotnet_repo_not_python(self):
        root = _repo({"pyproject.toml": "[project]\n", "app.py": "x = 1\n",
                      "App.csproj": "<Project />\n"})
        self.assertFalse(zh._detect_python_kind(root))
        self.assertEqual(zh._resolve_adopt_kind(None, root), "app")

    def test_explicit_kind_wins(self):
        root = _repo({"pyproject.toml": "[project]\n", "app.py": "x = 1\n"})
        self.assertEqual(zh._resolve_adopt_kind("library", root), "library")
        self.assertEqual(zh._resolve_adopt_kind("python", root), "python")

    def test_src_layout_without_manifest_detected(self):
        root = _repo({"src/app/main.py": "x = 1\n"})
        self.assertTrue(zh._detect_python_kind(root))
        self.assertEqual(zh._stack_roots(root)["python"], ".")
        self.assertTrue(zh._is_python_repo(target=root))

    def test_py_majority_without_manifest_detected(self):
        root = _repo({"a.py": "x = 1\n", "b.py": "x = 1\n",
                      "c.py": "x = 1\n"})
        self.assertTrue(zh._detect_python_kind(root))
        self.assertEqual(zh._python_root(root), ".")

    def test_single_stray_script_not_a_project(self):
        root = _repo({"app.py": "x = 1\n", "README.md": "# hi\n"})
        self.assertFalse(zh._detect_python_kind(root))
        self.assertIsNone(zh._python_root(root))

    def test_requirements_tools_alone_not_python(self):
        root = _repo({"requirements-tools.txt": "slopthreshold\n",
                      "App.csproj": "<Project />\n"})
        self.assertFalse(zh._scan_profile_markers(root)["python"])
        self.assertFalse(zh._detect_python_kind(root))

    def test_vendored_zh_tools_never_count(self):
        root = _repo({"tools/zh.py": "# zh\n",
                      "tools/check_characters.py": "# zh\n",
                      "tools/check_ci_config.py": "# zh\n"})
        self.assertIsNone(zh._inferred_python_root(root))

    def test_no_marker_not_python(self):
        root = _repo({"app.py": "x = 1\n"})
        self.assertFalse(zh._detect_python_kind(root))


class PythonAdoptPlanTests(unittest.TestCase):
    def _plan_dsts(self, kind):
        target = _repo({"pyproject.toml": "[project]\n", "app.py": "x = 1\n"})
        entries, _notes = zh._collect_plan(
            ROOT / "packs", kind, pip_mode=False, target=target)
        return entries, [e["dst"] for e in entries]

    def test_python_plan_has_no_dotnet_artifacts(self):
        _entries, dsts = self._plan_dsts("python")
        for banned in ("Directory.Build.props", "Directory.Build.targets",
                       "Directory.Packages.props", "global.json",
                       "nuget.config", "sonar-drift-allowlist.json",
                       "package.json", ".npmrc"):
            self.assertNotIn(banned, dsts)
        self.assertIn(".editorconfig", dsts)
        self.assertIn("ruff.toml", dsts)
        self.assertIn("docs/STYLE_GUIDE.md", dsts)

    def test_python_editorconfig_is_trimmed(self):
        entries, _dsts = self._plan_dsts("python")
        entry = next(e for e in entries if e["dst"] == ".editorconfig")
        text = zh._entry_bytes(entry).decode()
        self.assertIn("[*.py]", text)
        self.assertIn("[*]", text)
        self.assertNotIn("dotnet_", text)
        self.assertNotIn("[*.cs]", text)
        self.assertLess(len(text.splitlines()), 60)

    def test_library_plan_unchanged(self):
        _entries, dsts = self._plan_dsts("library")
        for expected in ("Directory.Build.props", "global.json",
                         "nuget.config", ".editorconfig", "ruff.toml"):
            self.assertIn(expected, dsts)

    def test_python_ci_workflow_planned(self):
        entries = []
        zh._plan_ci_workflows(ROOT / "packs", entries, kind="python")
        self.assertEqual([e["dst"] for e in entries],
                         [".github/workflows/quality.yml",
                          ".github/workflows/deps-audit.yml"])
        text = zh._entry_bytes(entries[0]).decode()
        self.assertIn("ruff", text)
        self.assertIn("unittest", text)
        self.assertNotIn("setup-dotnet", text)

    def test_dotnet_ci_workflow_not_python(self):
        entries = []
        zh._plan_ci_workflows(ROOT / "packs", entries, kind="app")
        self.assertEqual([e["dst"] for e in entries],
                         [".github/workflows/quality.yml"])
        self.assertIn("setup-dotnet",
                      zh._entry_bytes(entries[0]).decode())


class PythonGateTests(unittest.TestCase):
    def _chdir(self, root):
        old = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, old)

    def test_is_python_repo(self):
        self.assertTrue(zh._is_python_repo(
            {"python": True, "dotnet": False}))
        self.assertFalse(zh._is_python_repo(
            {"python": True, "dotnet": True}))
        self.assertFalse(zh._is_python_repo(
            {"python": False, "dotnet": False}))

    def test_python_ci_detail_pass_and_fail(self):
        root = _repo({
            "pyproject.toml": "[project]\n",
            ".github/workflows/ci.yml":
                "steps:\n  - run: python3 -m ruff check .\n"
                "  - run: python3 -m unittest discover\n"})
        self._chdir(root)
        status, _detail = zh._python_ci_detail()
        self.assertEqual(status, "pass")
        (root / ".github/workflows/ci.yml").write_text(
            "steps:\n  - run: echo hi\n", encoding="utf-8")
        status, detail = zh._python_ci_detail()
        self.assertEqual(status, "fail")
        self.assertIn("ruff", detail)

    def test_python_ci_detail_no_workflows_skips(self):
        root = _repo({"pyproject.toml": "[project]\n"})
        self._chdir(root)
        status, detail = zh._python_ci_detail()
        self.assertEqual(status, "skip")
        self.assertIn("no workflows", detail)

    def test_drift_skips_python_without_sonar(self):
        root = _repo({"pyproject.toml": "[project]\n", "app.py": "x = 1\n"})
        self._chdir(root)
        row = zh.check_drift(types.SimpleNamespace())
        self.assertEqual(row["status"], "skip")
        self.assertIn("python repo without Sonar", row["detail"])

    def test_doctor_stack_row_python(self):
        root = _repo({"pyproject.toml": "[project]\n", "app.py": "x = 1\n"})
        self._chdir(root)
        row = zh._doctor_stack_row()
        self.assertEqual(row["status"], "pass")
        self.assertIn("python", row["detail"])


class PythonSkillReferenceTests(unittest.TestCase):
    def test_reference_exists_and_is_wired(self):
        ref = (ROOT / "skill/slopthreshold_review/references/python.md")
        self.assertTrue(ref.is_file())
        text = ref.read_text(encoding="utf-8")
        for needle in ("Mutable default", "shell=True", "is_relative_to",
                       "CancelledError", "assertEqual(actual"):
            self.assertIn(needle, text)

    def test_reference_covers_error_handling_and_io_bounds(self):
        ref = (ROOT / "skill/slopthreshold_review/references/python.md")
        text = ref.read_text(encoding="utf-8")
        for needle in ("## ST-PY-03 Error handling", "Never swallow",
                       "Partial failure leaves no partial state",
                       "from exc", "idempotent", "backoff with jitter",
                       "Timeout on every external call",
                       "Transient vs permanent",
                       "Log once, at the boundary",
                       "No secrets/PII in logs or exception messages",
                       "## ST-PY-05 Excessive I/O and resource bounds",
                       "N+1 queries", "fetchall()", "pagination",
                       "Repeated open/parse in a loop",
                       "Connection/session reuse",
                       "invalidation story", "Size caps on uploads"):
            self.assertIn(needle, text)
        skill = (ROOT / "skill/slopthreshold_review/SKILL.source.md") \
            .read_text(encoding="utf-8")
        self.assertIn("references/python.md", skill)
        builder = (ROOT / "skill/slopthreshold_review/build_variants.py") \
            .read_text(encoding="utf-8")
        self.assertIn('"python.md"', builder)


class RuffExplicitSelectTests(unittest.TestCase):
    """Adopt ruff template: explicit pinned selection, root/pack parity."""

    def _pack_text(self):
        return (ROOT / "packs/editorconfig-pack/ruff.toml") \
            .read_text(encoding="utf-8")

    def _selected(self, text):
        import re
        block = re.search(r"^select = \[(.*?)\]", text, re.S | re.M).group(1)
        return re.findall(r'"([A-Z]+[0-9]*)"', block)

    def test_select_names_every_family_explicitly(self):
        selected = self._selected(self._pack_text())
        for family in ("E4", "E7", "E9", "F", "C901", "PLR0913",
                       "PLR0912", "PLR0915", "B", "SIM", "S", "ASYNC",
                       "DTZ", "PTH", "TC", "PT", "UP", "RUF", "I"):
            self.assertIn(family, selected)

    def test_no_all_or_extend_select(self):
        text = self._pack_text()
        self.assertNotIn("ALL", self._selected(text))
        self.assertNotIn("extend-select =", text)

    def test_pin_parity_and_default_change_documented(self):
        text = self._pack_text()
        for needle in ("EXPLICIT PINNED SELECTION", "PIN PARITY",
                       "59", "413", "S603"):
            self.assertIn(needle, text)

    def test_unittest_conflicts_ignored_for_tests_only(self):
        text = self._pack_text()
        self.assertIn('"tools/test_*.py"', text)
        self.assertIn('"tests/test_*.py"', text)
        self.assertIn('"tests/**/test_*.py"', text)
        for code in ("PT009", "PT027"):
            self.assertIn(code, text)

    def test_root_and_pack_ruff_toml_identical(self):
        root_text = (ROOT / "ruff.toml").read_text(encoding="utf-8")
        self.assertEqual(root_text, self._pack_text())


class StackPlacementTests(unittest.TestCase):
    """Monorepo adopt: each stack's files at its own root."""

    def _dsts(self, kind, files):
        target = _repo(files)
        entries, notes = zh._collect_plan(
            ROOT / "packs", kind, pip_mode=False, target=target)
        return [e["dst"] for e in entries], notes

    def test_monorepo_frontend_placed_at_frontend_root(self):
        dsts, notes = self._dsts("app", {
            "App.sln": "", "src/App/App.csproj": "<Project />\n",
            "Front/Online/GeneralMotors/angular.json": "{}\n",
            "Front/Online/GeneralMotors/package.json": "{}\n"})
        front = "Front/Online/GeneralMotors/"
        for name in ("package.json", "tsconfig.json", "eslint.config.mjs",
                     ".npmrc", "check-lockfile.mjs"):
            self.assertIn(front + name, dsts)
            self.assertNotIn(name, dsts)
        for name in ("Directory.Build.props", "global.json",
                     "nuget.config", ".editorconfig"):
            self.assertIn(name, dsts)
        self.assertNotIn("ruff.toml", dsts)
        self.assertTrue(any("frontend pack -> Front/Online/"
                            "GeneralMotors/" in n for n in notes))

    def test_nested_solution_root_gets_dotnet_files(self):
        dsts, _notes = self._dsts("app", {
            "Backend/App.sln": "",
            "Front/App/angular.json": "{}\n"})
        self.assertIn("Backend/Directory.Build.props", dsts)
        self.assertIn("Backend/global.json", dsts)
        self.assertNotIn("Directory.Build.props", dsts)
        self.assertIn("Front/App/package.json", dsts)
        self.assertIn(".editorconfig", dsts)

    def test_pure_dotnet_no_frontend_no_ruff(self):
        dsts, notes = self._dsts("app", {"App.sln": ""})
        for banned in ("package.json", "tsconfig.json", "ruff.toml",
                       "eslint.config.mjs"):
            self.assertNotIn(banned, dsts)
        self.assertIn("Directory.Build.props", dsts)
        self.assertTrue(any("ruff.toml skipped" in n for n in notes))

    def test_python_subproject_ruff_at_python_root(self):
        dsts, _notes = self._dsts("app", {
            "App.sln": "", "tools/py/pyproject.toml": "[project]\n"})
        self.assertIn("tools/py/ruff.toml", dsts)
        self.assertNotIn("ruff.toml", dsts)

    def test_frontend_kind_nested_root(self):
        dsts, _notes = self._dsts("frontend", {
            "Web/package.json": "{}\n"})
        self.assertIn("Web/eslint.config.mjs", dsts)
        self.assertNotIn("eslint.config.mjs", dsts)
        self.assertNotIn("Directory.Build.props", dsts)

    def test_single_stack_roots_unchanged(self):
        dsts, _notes = self._dsts("app", {
            "App.sln": "", "package.json": "{}\n",
            "pyproject.toml": "[project]\n"})
        for name in ("Directory.Build.props", "package.json",
                     "ruff.toml", ".editorconfig"):
            self.assertIn(name, dsts)

    def test_stack_roots_detection(self):
        target = _repo({
            "Backend/App.sln": "", "Front/App/angular.json": "{}\n",
            "Front/App/nested/package.json": "{}\n",
            "svc/pyproject.toml": "[project]\n"})
        roots = zh._stack_roots(target)
        self.assertEqual(roots["dotnet"], "Backend")
        self.assertEqual(roots["frontend"], ["Front/App"])
        self.assertEqual(roots["python"], "svc")


if __name__ == "__main__":
    unittest.main()
