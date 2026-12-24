"""Python dependency truth (zh deps): deptry/built-in import check,
lockfile freshness, anti-slopsquat new-package gate, adopt + doctor.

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
    base = {"staged": False, "diff": False, "base": None,
            "online": False}
    base.update(overrides)
    return types.SimpleNamespace(**base)


def _fake_run(diff="", base_files=None, uv_code=0, deptry=None):
    """git/uv/deptry stub: manifests tracked, diff/base as given."""
    base_files = base_files or {}

    def run(cmd, cwd=None):
        if cmd[0] == "git" and "ls-files" in cmd:
            return 0, cmd[-1]
        if cmd[0] == "git" and "diff" in cmd:
            return 0, diff
        if cmd[0] == "git" and "show" in cmd:
            path = cmd[2].split(":", 1)[1]
            if path in base_files:
                return 0, base_files[path]
            return 1, ""
        if cmd[0] == "uv":
            return uv_code, "" if uv_code == 0 else "lock is stale"
        if deptry is not None and "deptry" in " ".join(cmd):
            return deptry
        return 0, ""

    return run


class DepsCheckTests(unittest.TestCase):
    def _chdir(self, root):
        old = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, old)

    def _check(self, root, run=None, deptry_available=False, **kw):
        self._chdir(root)
        with mock.patch.object(
                zh, "_checker_available",
                side_effect=lambda name: deptry_available
                and name == "deptry"), \
                mock.patch.object(zh, "_health_base_ref",
                                  return_value=("base123", False)), \
                mock.patch.object(zh, "run",
                                  side_effect=run or _fake_run()), \
                mock.patch("shutil.which", return_value=None):
            return zh.check_deps(_args(**kw))

    def test_skip_when_no_python_project(self):
        self._chdir(_repo({"README.md": "hi\n"}))
        row = zh.check_deps(_args())
        self.assertEqual(row["status"], "skip")
        self.assertIn("no Python project detected", row["detail"])

    def test_deps_in_granular_and_composites(self):
        self.assertIn("deps", zh.GRANULAR)
        for composite in ("check", "pr", "release"):
            self.assertIn("deps", zh.COMPOSITES[composite])

    def test_undeclared_import_fails_with_mapping_guess(self):
        root = _repo({
            "pyproject.toml":
                "[project]\nname = 'pkg'\n"
                "dependencies = [\"requests>=2\",  # HTTP client\n]\n",
            "app.py": "import yaml\nimport requests\n"})
        row = self._check(root)
        self.assertEqual(row["status"], "fail")
        self.assertIn("imported but not declared: yaml", row["detail"])
        self.assertIn("declare pyyaml", row["detail"])

    def test_declared_unused_warns_not_fails(self):
        root = _repo({
            "pyproject.toml":
                "[project]\nname = 'pkg'\n"
                "dependencies = [\"requests>=2\", \"click>=8\"]\n",
            "uv.lock": "version = 1\n",
            "app.py": "import requests\n"})
        row = self._check(root)
        self.assertEqual(row["status"], "pass")
        self.assertIn("warn: declared but never imported: click",
                      row["detail"])
        self.assertIn("warn only", row["detail"])
        self.assertIn("transitive-only imports are not detected",
                      row["detail"])

    def test_import_name_mapping_passes(self):
        root = _repo({
            "pyproject.toml":
                "[project]\nname = 'pkg'\n"
                "dependencies = [\"PyYAML>=6\", \"Pillow>=10\", "
                "\"scikit-learn>=1\"]\n",
            "app.py": "import yaml\nfrom PIL import Image\n"
                      "import sklearn\n"})
        row = self._check(root)
        self.assertEqual(row["status"], "pass")

    def test_dev_dep_imported_in_shipped_code_fails(self):
        root = _repo({
            "pyproject.toml":
                "[project]\nname = 'pkg'\ndependencies = []\n"
                "[dependency-groups]\ndev = [\"pytest>=8\"]\n",
            "app.py": "import pytest\n",
            "tests/test_app.py": "import pytest\n"})
        row = self._check(root)
        self.assertEqual(row["status"], "fail")
        self.assertIn("dev dependency pytest imported in shipped",
                      row["detail"])

    def test_dev_dep_in_tests_only_passes(self):
        root = _repo({
            "pyproject.toml":
                "[project]\nname = 'pkg'\ndependencies = []\n"
                "[dependency-groups]\ndev = [\"pytest>=8\"]\n",
            "app.py": "x = 1\n",
            "tests/test_app.py": "import pytest\n"})
        row = self._check(root)
        self.assertEqual(row["status"], "pass")

    def test_deptry_findings_fail_with_codes(self):
        root = _repo({
            "pyproject.toml":
                "[project]\nname = 'pkg'\n"
                "dependencies = [\"requests>=2\"]\n",
            "app.py": "import requests\n"})
        run = _fake_run(deptry=(1, "DEP001 requests missing\n"
                                   "DEP003 urllib3 transitive\n"))
        row = self._check(root, run=run, deptry_available=True)
        self.assertEqual(row["status"], "fail")
        self.assertIn("deptry findings (DEP001 x1, DEP003 x1)",
                      row["detail"])

    def test_deptry_clean_passes(self):
        root = _repo({
            "pyproject.toml":
                "[project]\nname = 'pkg'\n"
                "dependencies = [\"requests>=2\"]\n",
            "app.py": "import requests\n"})
        run = _fake_run(deptry=(0, "Success! No dependency issues"))
        row = self._check(root, run=run, deptry_available=True)
        self.assertEqual(row["status"], "pass")
        self.assertIn("deptry clean", row["detail"])


class LockfileTests(unittest.TestCase):
    def _chdir(self, root):
        old = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, old)

    def _findings(self, files, uv=None, uv_code=0, config=None):
        root = _repo(files)
        self._chdir(root)
        declared = zh._declared_deps(".")
        with mock.patch.dict(zh.ZH_CONFIG, config or {}, clear=True), \
                mock.patch("shutil.which", return_value=uv), \
                mock.patch.object(zh, "run",
                                  side_effect=_fake_run(
                                      uv_code=uv_code)):
            return zh._lockfile_findings(".", declared)

    def test_app_without_lockfile_fails(self):
        problems, _notes, state = self._findings({
            "requirements.txt": "requests>=2  # HTTP client\n",
            "app.py": "import requests\n"})
        self.assertEqual(state, "no lockfile")
        self.assertEqual(len(problems), 1)
        self.assertIn("no lockfile for an app", problems[0])

    def test_library_without_lockfile_notes(self):
        problems, notes, _state = self._findings({
            "pyproject.toml":
                "[project]\nname = 'pkg'\n"
                "dependencies = [\"requests>=2\"]\n",
            "app.py": "import requests\n"})
        self.assertEqual(problems, [])
        self.assertTrue(any("library" in n for n in notes))

    def test_declared_app_kind_overrides_project_name(self):
        problems, _notes, _state = self._findings({
            "pyproject.toml":
                "[project]\nname = 'pkg'\n"
                "dependencies = [\"requests>=2\"]\n",
            "app.py": "import requests\n"},
            config={"kind": "app"})
        self.assertEqual(len(problems), 1)

    def test_no_deps_no_lockfile_required(self):
        problems, notes, _state = self._findings({
            "pyproject.toml": "[project]\nname = 'pkg'\n",
            "app.py": "x = 1\n"})
        self.assertEqual(problems, [])
        self.assertTrue(any("not required" in n for n in notes))

    def test_uv_lock_fresh_and_stale(self):
        files = {"pyproject.toml":
                 "[project]\nname = 'pkg'\n"
                 "dependencies = [\"requests>=2\"]\n",
                 "uv.lock": "version = 1\n", "app.py": "x = 1\n"}
        problems, notes, state = self._findings(files, uv="/usr/bin/uv")
        self.assertEqual(problems, [])
        self.assertEqual(state, "uv.lock")
        self.assertTrue(any("fresh" in n for n in notes))
        problems, _notes, _state = self._findings(
            files, uv="/usr/bin/uv", uv_code=1)
        self.assertEqual(len(problems), 1)
        self.assertIn("uv.lock is stale", problems[0])

    def test_uv_lock_unverified_without_uv(self):
        problems, notes, _state = self._findings({
            "pyproject.toml":
                "[project]\nname = 'pkg'\n"
                "dependencies = [\"requests>=2\"]\n",
            "uv.lock": "version = 1\n", "app.py": "x = 1\n"}, uv=None)
        self.assertEqual(problems, [])
        self.assertTrue(any("freshness unverified" in n
                            for n in notes))

    def test_pinned_requirements_is_lockfile_equivalent(self):
        problems, notes, state = self._findings({
            "requirements.txt": "requests==2.32.3  # HTTP client\n",
            "app.py": "import requests\n"})
        self.assertEqual(problems, [])
        self.assertEqual(state, "requirements.txt pinned")
        self.assertTrue(any("lockfile-equivalent" in n for n in notes))


class NewPackageGateTests(unittest.TestCase):
    def _chdir(self, root):
        old = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, old)

    def _check(self, files, diff, base_files, **kw):
        root = _repo(files)
        self._chdir(root)
        run = _fake_run(diff=diff, base_files=base_files)
        with mock.patch.object(zh, "_checker_available",
                               return_value=False), \
                mock.patch.object(zh, "_health_base_ref",
                                  return_value=("base123", False)), \
                mock.patch.object(zh, "run", side_effect=run), \
                mock.patch("shutil.which", return_value=None), \
                mock.patch.dict(os.environ, {}, clear=True):
            return zh.check_deps(_args(**kw))

    _BASE = ("[project]\nname = 'pkg'\n"
             "dependencies = [\"requests>=2\",  # HTTP client\n]\n")
    _DIFF = ("diff --git a/pyproject.toml b/pyproject.toml\n"
             "+++ b/pyproject.toml\n@@ -3 +3,2 @@\n+{line}\n")

    def _files(self, line):
        return {"pyproject.toml":
                "[project]\nname = 'pkg'\ndependencies = [\n"
                "\"requests>=2\",  # HTTP client\n"
                + line + "\n]\n",
                "app.py": "import requests\nimport httpx\n"}

    def test_new_package_without_purpose_fails(self):
        line = "\"httpx>=0.27\","
        row = self._check(self._files(line),
                          self._DIFF.format(line=line),
                          {"pyproject.toml": self._BASE})
        self.assertEqual(row["status"], "fail")
        self.assertIn("new package httpx has no purpose comment",
                      row["detail"])

    def test_new_package_with_purpose_passes_offline(self):
        line = "\"httpx>=0.27\",  # async HTTP client"
        row = self._check(self._files(line),
                          self._DIFF.format(line=line),
                          {"pyproject.toml": self._BASE})
        self.assertEqual(row["status"], "pass")
        self.assertIn("existence unverified offline", row["detail"])

    def test_version_bump_is_not_a_new_package(self):
        line = "\"requests>=2.32\","
        files = {"pyproject.toml":
                 "[project]\nname = 'pkg'\n"
                 "dependencies = [\n" + line + "\n]\n",
                 "app.py": "import requests\n"}
        row = self._check(files, self._DIFF.format(line=line),
                          {"pyproject.toml": self._BASE})
        self.assertEqual(row["status"], "pass")
        self.assertNotIn("purpose comment", row["detail"])

    def test_slopsquat_new_package_fails_despite_purpose(self):
        line = "\"reqeusts>=2\",  # HTTP client library"
        files = {"pyproject.toml":
                 "[project]\nname = 'pkg'\ndependencies = [\n"
                 + line + "\n]\n",
                 "app.py": "x = 1\n"}
        row = self._check(files, self._DIFF.format(line=line),
                          {"pyproject.toml": self._BASE})
        self.assertEqual(row["status"], "fail")
        self.assertIn("one edit from popular requests", row["detail"])

    def test_online_existence_check(self):
        line = "\"httpx>=0.27\",  # async HTTP client"
        root = _repo(self._files(line))
        self._chdir(root)
        run = _fake_run(diff=self._DIFF.format(line=line),
                        base_files={"pyproject.toml": self._BASE})
        with mock.patch.object(zh, "_checker_available",
                               return_value=False), \
                mock.patch.object(zh, "_health_base_ref",
                                  return_value=("base123", False)), \
                mock.patch.object(zh, "run", side_effect=run), \
                mock.patch("shutil.which", return_value=None), \
                mock.patch.object(zh, "_pypi_exists",
                                  return_value=False):
            row = zh.check_deps(_args(online=True))
        self.assertEqual(row["status"], "fail")
        self.assertIn("does not exist on PyPI", row["detail"])

    def test_near_name_rules(self):
        problems, _notes = zh._near_name_findings("reqeusts")
        self.assertEqual(len(problems), 1)
        problems, _notes = zh._near_name_findings("requests2")
        self.assertEqual(len(problems), 1)
        problems, _notes = zh._near_name_findings("req-uests")
        self.assertEqual(len(problems), 1)
        problems, notes = zh._near_name_findings("rqests")
        self.assertEqual(problems, [])
        self.assertEqual(len(notes), 1)
        self.assertEqual(zh._near_name_findings("requests"), ([], []))
        self.assertEqual(
            zh._near_name_findings("requests-oauthlib"), ([], []))

    def test_popular_list_is_embedded_top_packages(self):
        self.assertGreaterEqual(len(set(zh._POPULAR_PACKAGES)), 200)
        for name in ("requests", "django", "numpy", "httpx"):
            self.assertIn(name, zh._POPULAR_PACKAGES)


class DepsAdoptAndDoctorTests(unittest.TestCase):
    def _chdir(self, root):
        old = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, old)

    def test_adopt_plan_python_full_includes_scheduled_audit(self):
        target = _repo({"pyproject.toml": "[project]\n",
                        "app.py": "x = 1\n"})
        selection = zh._selection(
            "full", "smelly", zh._template_decisions("full"), "flags")
        entries, _notes = zh._collect_plan(
            ROOT / "packs", "python", pip_mode=False, target=target,
            selection=selection)
        dsts = [e["dst"] for e in entries]
        self.assertIn(".github/workflows/quality.yml", dsts)
        self.assertIn(".github/workflows/deps-audit.yml", dsts)
        audit = next(e for e in entries
                     if e["dst"].endswith("deps-audit.yml"))
        self.assertEqual(audit["group"], "ci-workflows")
        text = zh._entry_bytes(audit).decode()
        self.assertIn("schedule:", text)
        self.assertIn("cron:", text)
        self.assertIn(zh.PIP_AUDIT_PIN, text)

    def test_adopt_plan_semi_smelly_ci_pip_installs_zh(self):
        # Semi-smelly commits CI but places no vendored tools/:
        # the workflow pip-installs zh instead (2026-12-16).
        target = _repo({"pyproject.toml": "[project]\n",
                        "app.py": "x = 1\n"})
        selection = zh._selection(
            "full", "semi-smelly", zh._template_decisions("full"),
            "flags")
        entries, notes = zh._collect_plan(
            ROOT / "packs", "python", pip_mode=False, target=target,
            selection=selection)
        dsts = [e["dst"] for e in entries]
        self.assertIn(".github/workflows/deps-audit.yml", dsts)
        self.assertIn(".github/workflows/quality.yml", dsts)
        for entry in entries:
            if entry["dst"].startswith(".github/workflows/"):
                text = zh._entry_bytes(entry).decode()
                self.assertNotIn("tools/", text, entry["dst"])
        quality = next(
            e for e in entries
            if e["dst"] == ".github/workflows/quality.yml")
        self.assertIn("pip install slopthreshold",
                      zh._entry_bytes(quality).decode())
        self.assertTrue(any("semi-smelly" in n for n in notes))

    def test_dotnet_plan_gets_no_python_audit_workflow(self):
        entries = []
        zh._plan_ci_workflows(ROOT / "packs", entries, kind="app")
        self.assertEqual([e["dst"] for e in entries],
                         [".github/workflows/quality.yml"])

    def test_quality_template_pip_audit_pin_parity(self):
        workflows = (ROOT / "packs/three-layer-wiring/.github"
                     "/workflows")
        quality = (workflows / "quality-python.yml").read_text(
            encoding="utf-8")
        self.assertIn(zh.PIP_AUDIT_PIN, quality)
        self.assertIn("pip-audit -r requirements.txt", quality)
        self.assertNotIn("python3 -m pip-audit", quality)
        self.assertIn(zh.RUFF_PIN, quality)
        audit = (workflows / "deps-audit-python.yml").read_text(
            encoding="utf-8")
        self.assertNotIn("python3 -m pip-audit", audit)
        self.assertIn(zh.PIP_AUDIT_PIN, audit)
        self.assertIn("actions/checkout@", audit)
        self.assertIn("actions/setup-python@", audit)

    def test_doctor_deps_row(self):
        root = _repo({"pyproject.toml": "[project]\nname = 'pkg'\n",
                      "uv.lock": "version = 1\n", "app.py": "x = 1\n"})
        self._chdir(root)
        with mock.patch.object(zh, "_checker_available",
                               return_value=False), \
                mock.patch("shutil.which", return_value=None):
            row = zh._doctor_deps_row()
        self.assertEqual(row["check"], "deps")
        self.assertEqual(row["status"], "pass")
        self.assertIn("lockfile: uv.lock", row["detail"])
        self.assertIn("deptry not installed", row["detail"])
        self.assertIn("pip-audit not installed", row["detail"])

    def test_doctor_deps_row_no_python(self):
        self._chdir(_repo({"README.md": "hi\n"}))
        row = zh._doctor_deps_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("no Python project", row["detail"])


if __name__ == "__main__":
    unittest.main()
