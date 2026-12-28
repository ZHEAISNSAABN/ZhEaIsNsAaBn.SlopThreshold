"""Python type gate (zh types): checker choice, strict-on-changed,
exemptions ratchet, bare type-ignore, py.typed, adopt + doctor.

Unittest style: the CI tool unit-test step runs unittest without pytest.
"""

import importlib.util
import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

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


def _args(**overrides):
    base = {"staged": False, "diff": False, "base": None}
    base.update(overrides)
    return types.SimpleNamespace(**base)


class TypesCheckTests(unittest.TestCase):
    def _chdir(self, root):
        old = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, old)

    def test_skip_when_no_python_project(self):
        self._chdir(_repo({"README.md": "hi\n"}))
        row = zh.check_types(_args())
        self.assertEqual(row["status"], "skip")
        self.assertIn("no Python project detected", row["detail"])

    def test_types_in_granular_and_composites(self):
        self.assertIn("types", zh.GRANULAR)
        for composite in ("check", "pr", "release"):
            self.assertIn("types", zh.COMPOSITES[composite])

    def test_skip_with_reason_when_checker_missing(self):
        root = _repo({"pyproject.toml": "[project]\n", "app.py": "x = 1\n",
                      ".github/workflows/ci.yml":
                      "steps:\n  - run: python3 -m mypy .\n"})
        self._chdir(root)
        with mock.patch.object(zh, "_checker_available",
                               return_value=False), \
                mock.patch.object(zh, "_health_base_ref",
                                  return_value=("base123", False)), \
                mock.patch.object(zh, "run", return_value=(0, "")):
            row = zh.check_types(_args())
        self.assertEqual(row["status"], "skip")
        self.assertIn("mypy not installed locally; a workflow step "
                      "runs it", row["detail"])

    def test_strict_on_changed_invocation(self):
        root = _repo({"pyproject.toml": "[project]\n",
                      "app.py": "x: int = 1\n"})
        self._chdir(root)
        diff = ("diff --git a/app.py b/app.py\n+++ b/app.py\n"
                "@@ -0,0 +1 @@\n+x: int = 1\n")
        calls = []

        def fake_run(cmd, cwd=None):
            calls.append(cmd)
            if cmd[0] == "git" and "diff" in cmd:
                return 0, diff
            return 0, ""

        with mock.patch.object(
                zh, "_checker_available",
                side_effect=lambda name: name == "mypy"), \
                mock.patch.object(zh, "_health_base_ref",
                                  return_value=("base123", False)), \
                mock.patch.object(zh, "run", side_effect=fake_run):
            row = zh.check_types(_args())
        self.assertEqual(row["status"], "pass")
        strict = [c for c in calls if "--strict" in c]
        self.assertEqual(len(strict), 1)
        self.assertIn("--warn-unused-ignores", strict[0])
        self.assertIn("app.py", strict[0])

    def test_bare_type_ignore_on_changed_line_fails(self):
        root = _repo({"pyproject.toml": "[project]\n",
                      "app.py": "x = f()  # type: ignore\n"
                                "y = g()  # type: ignore[attr-defined]\n"})
        self._chdir(root)
        problems = zh._bare_type_ignore_problems({"app.py": {1, 2}})
        self.assertEqual(len(problems), 1)
        self.assertIn("app.py:1", problems[0])
        self.assertEqual(
            zh._bare_type_ignore_problems({"app.py": {2}}), [])

    def test_bare_type_ignore_in_string_not_flagged(self):
        root = _repo({"pyproject.toml": "[project]\n",
                      "app.py": "HELP = 'write # type: ignore[code]'\n"
                                "NOTE = '# type: ignore'\n"})
        self._chdir(root)
        self.assertEqual(
            zh._bare_type_ignore_problems({"app.py": {1, 2}}), [])

    def test_exempted_file_skips_strict_pass(self):
        self.assertTrue(zh._is_type_exempt(
            "legacy/mod.py", {"legacy/mod.py": "shim"}))
        self.assertTrue(zh._is_type_exempt(
            "legacy/sub/mod.py", {"legacy": "vendored"}))
        self.assertFalse(zh._is_type_exempt(
            "app.py", {"legacy/mod.py": "shim"}))


class ExemptionRatchetTests(unittest.TestCase):
    def _ratchet(self, current, base_text):
        with mock.patch.object(zh, "_health_base_ref",
                               return_value=("base123", False)), \
                mock.patch.object(zh, "run",
                                  return_value=(0, base_text)):
            return zh._exemption_ratchet_problems(current, None)

    def test_growth_fails(self):
        problems = self._ratchet(
            {"a.py": "old", "b.py": "new"}, "a.py  # old\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("grew vs base123", problems[0])
        self.assertIn("b.py", problems[0])

    def test_shrink_and_same_pass(self):
        self.assertEqual(
            self._ratchet({"a.py": "old"},
                          "a.py  # old\nb.py  # gone\n"), [])
        self.assertEqual(
            self._ratchet({"a.py": "old"}, "a.py  # old\n"), [])
        self.assertEqual(self._ratchet({}, "a.py  # old\n"), [])

    def test_reason_comment_required(self):
        entries, problems = zh._parse_type_exemptions(
            "# header\nlegacy.py\nother.py  # vendor shim\n")
        self.assertEqual(entries, {"legacy.py": "",
                                   "other.py": "vendor shim"})
        self.assertEqual(len(problems), 1)
        self.assertIn("no reason comment", problems[0])


class CheckerChoiceTests(unittest.TestCase):
    def test_pyright_configured_and_available_wins(self):
        root = _repo({"pyproject.toml": "[tool.pyright]\n"})
        with mock.patch.object(zh, "_checker_available",
                               return_value=True):
            checker, config = zh._type_checker(str(root))
        self.assertEqual(checker, "pyright")
        self.assertEqual(config["pyright"], "pyproject.toml [tool.pyright]")

    def test_pyright_configured_but_missing_falls_back_to_mypy(self):
        root = _repo({"pyrightconfig.json": "{}\n"})
        with mock.patch.object(
                zh, "_checker_available",
                side_effect=lambda name: name == "mypy"):
            checker, _config = zh._type_checker(str(root))
        self.assertEqual(checker, "mypy")

    def test_mypy_default_and_config_detection(self):
        root = _repo({"mypy.ini": "[mypy]\n"})
        with mock.patch.object(zh, "_checker_available",
                               return_value=True):
            checker, config = zh._type_checker(str(root))
        self.assertEqual(checker, "mypy")
        self.assertEqual(config["mypy"], "mypy.ini")
        root = _repo({"pyproject.toml": "[tool.mypy]\nstrict = true\n"})
        self.assertEqual(zh._type_config(str(root))["mypy"],
                         "pyproject.toml [tool.mypy]")


class PyTypedTests(unittest.TestCase):
    def _root(self, pyproject, typed=False):
        files = {"pyproject.toml": pyproject,
                 "pkg/__init__.py": ""}
        if typed:
            files["pkg/py.typed"] = ""
        return _repo(files)

    def test_note_only_for_undeclared_package(self):
        root = self._root("[project]\nname = 'pkg'\n")
        with mock.patch.dict(zh.ZH_CONFIG, {}, clear=True):
            problems, notes = zh._py_typed_findings(str(root))
        self.assertEqual(problems, [])
        self.assertEqual(len(notes), 1)
        self.assertIn("py.typed", notes[0])

    def test_failure_for_declared_library(self):
        root = self._root("[project]\nname = 'pkg'\n")
        with mock.patch.dict(zh.ZH_CONFIG, {"kind": "library"},
                             clear=True):
            problems, _notes = zh._py_typed_findings(str(root))
        self.assertEqual(len(problems), 1)
        root = self._root("[project]\nname = 'pkg'\n"
                          "[tool.slopthreshold]\n")
        with mock.patch.dict(zh.ZH_CONFIG, {}, clear=True):
            problems, _notes = zh._py_typed_findings(str(root))
        self.assertEqual(len(problems), 1)

    def test_typed_package_and_app_pass(self):
        root = self._root("[project]\nname = 'pkg'\n", typed=True)
        with mock.patch.dict(zh.ZH_CONFIG, {"kind": "library"},
                             clear=True):
            self.assertEqual(zh._py_typed_findings(str(root)), ([], []))
        root = self._root("[tool.ruff]\n")
        self.assertEqual(zh._py_typed_findings(str(root)), ([], []))


class TypesAdoptTests(unittest.TestCase):
    def _plan(self, files, kind="python"):
        target = _repo(files)
        entries, notes = zh._collect_plan(
            ROOT / "packs", kind, pip_mode=False, target=target)
        return [e["dst"] for e in entries], notes

    def test_adopt_plan_includes_mypy_ini_and_exemptions(self):
        dsts, _notes = self._plan(
            {"pyproject.toml": "[project]\n", "app.py": "x = 1\n"})
        self.assertIn("mypy.ini", dsts)
        self.assertIn(".slopthreshold/type-exemptions.txt", dsts)

    def test_existing_config_respected_no_mypy_ini(self):
        dsts, notes = self._plan(
            {"pyproject.toml": "[project]\n[tool.mypy]\n",
             "app.py": "x = 1\n"})
        self.assertNotIn("mypy.ini", dsts)
        self.assertTrue(any("respected" in n for n in notes))
        dsts, _notes = self._plan(
            {"pyproject.toml": "[tool.pyright]\n", "app.py": "x = 1\n"})
        self.assertNotIn("mypy.ini", dsts)

    def test_monorepo_mypy_ini_at_python_subroot(self):
        dsts, _notes = self._plan(
            {"App.sln": "", "svc/pyproject.toml": "[project]\n"},
            kind="app")
        self.assertIn("svc/mypy.ini", dsts)
        self.assertNotIn("mypy.ini", dsts)

    def test_committed_mypy_ini_alone_detects_python_types(self):
        # Semi-smelly commits mypy.ini as contract; a manifest-less
        # repo (no pyproject/requirements) must still detect the
        # python-types gate on re-adopt instead of skipping it.
        dsts, notes = self._plan(
            {"mypy.ini": "[mypy]\n", "app.py": "x = 1\n"},
            kind="app")
        self.assertFalse(
            any("python-types skipped" in n for n in notes))
        self.assertTrue(any("existing mypy.ini respected" in n
                            for n in notes))
        self.assertIn(".slopthreshold/type-exemptions.txt", dsts)

    def test_no_python_no_type_files(self):
        dsts, notes = self._plan({"App.sln": ""}, kind="app")
        self.assertNotIn("mypy.ini", dsts)
        self.assertNotIn(".slopthreshold/type-exemptions.txt", dsts)
        self.assertTrue(any("python-types skipped" in n for n in notes))

    def test_new_group_is_pending_decision_default_off(self):
        prefs = {"template": "full", "smell": "smelly",
                 "features": {"gitignore": True}}
        pending = [g["id"] for g in zh._pending_groups(prefs)]
        self.assertIn("python-types", pending)
        self.assertFalse(zh._recorded_decisions(prefs)["python-types"])
        group = zh._feature_group_by_id("python-types")
        self.assertEqual(group["since"], "2.5.0")
        self.assertEqual(zh._placement("python-types", "semi-smelly"),
                         "committed")
        self.assertEqual(zh._placement("python-types", "non-smelly"),
                         "local")
        self.assertFalse(zh._template_decisions("stealth")
                         ["python-types"])
        self.assertTrue(zh._template_decisions("minimal")
                        ["python-types"])


class TypesDoctorAndTemplateTests(unittest.TestCase):
    def _chdir(self, root):
        old = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, old)

    def test_doctor_types_row(self):
        root = _repo({"pyproject.toml": "[project]\n", "mypy.ini": "[mypy]\n",
                      ".slopthreshold/type-exemptions.txt":
                      "legacy.py  # shim\n"})
        self._chdir(root)
        with mock.patch.object(
                zh, "_checker_available",
                side_effect=lambda name: name == "mypy"):
            row = zh._doctor_types_row()
        self.assertEqual(row["check"], "types")
        self.assertEqual(row["status"], "pass")
        self.assertIn("mypy available", row["detail"])
        self.assertIn("config mypy.ini", row["detail"])
        self.assertIn("1 exemption(s)", row["detail"])
        with mock.patch.object(zh, "_checker_available",
                               return_value=False):
            row = zh._doctor_types_row()
        self.assertEqual(row["status"], "skip")

    def test_doctor_types_row_no_python(self):
        self._chdir(_repo({"README.md": "hi\n"}))
        row = zh._doctor_types_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("no Python project", row["detail"])

    def test_ci_template_mypy_pin_parity(self):
        text = (ROOT / "packs/three-layer-wiring/.github/workflows"
                "/quality-python.yml").read_text(encoding="utf-8")
        self.assertIn(zh.MYPY_PIN, text)
        self.assertIn("zh.py types --base", text)
        self.assertIn("fetch-depth: 0", text)


if __name__ == "__main__":
    unittest.main()
