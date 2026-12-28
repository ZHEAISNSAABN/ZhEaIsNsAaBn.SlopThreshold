"""2.9.1 slice 1: doctor smell gating, adopt-plan CI pins/frontend/
Azure handling, tsconfig JSONC. Unittest style (CI runs unittest)."""

import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


zh = _load("zh")


class Slice1Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.cwd = os.getcwd()
        os.chdir(self.root)

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def _prefs(self, smell):
        (self.root / "zh.json").write_text(json.dumps({"adopt": {
            "template": "minimal", "smell": smell,
            "decided_in": "2.9.0", "features": {}}}),
            encoding="utf-8")

    def _quality_entry(self, entries):
        return next(e for e in entries
                    if e["dst"] == ".github/workflows/quality.yml")

    # --- doctor: semi/non-smelly wiring is never a failure ---

    def test_doctor_semi_absent_wiring_and_zh_sh_skips(self):
        self._prefs("semi-smelly")
        row = zh._doctor_wiring_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("semi-smelly", row["detail"])
        self.assertIn("scripts/zh.sh", row["detail"])
        self.assertIn("not a failure", row["detail"])

    def test_doctor_non_smelly_stale_wiring_and_zh_sh_skips(self):
        self._prefs("non-smelly")
        (self.root / ".claude").mkdir()
        (self.root / ".claude" / "settings.json").write_text(
            "{}\n", encoding="utf-8")
        (self.root / "scripts").mkdir()
        (self.root / "scripts" / "zh.sh").write_text(
            "if [\n", encoding="utf-8")
        row = zh._doctor_wiring_row()
        self.assertEqual(row["status"], "skip")
        self.assertIn("non-smelly", row["detail"])

    def test_doctor_smelly_stale_wiring_still_fails(self):
        self._prefs("smelly")
        row = zh._doctor_wiring_row()
        self.assertEqual(row["status"], "fail")

    # --- adopt plan: pins upgraded in place, no duplicate ---

    def test_existing_quality_pins_upgraded_in_place(self):
        workflows = self.root / ".github" / "workflows"
        workflows.mkdir(parents=True)
        (workflows / "quality.yml").write_text(
            "name: mine\njobs:\n  custom:\n    steps:\n"
            "      - run: pip install slopthreshold==2.8.0 "
            "zizmor==1.0.0 && zh check\n", encoding="utf-8")
        entry = zh._adopt_entry(
            None, ".github/workflows/quality.yml",
            content=b"run: pip install slopthreshold==2.9.1 "
                    b"zizmor==1.33.1\n", group="ci-workflows")
        action, merged, notes = zh._classify(entry, self.root, set())
        self.assertEqual(action, "merge")
        text = merged.decode()
        self.assertIn("name: mine", text)
        self.assertIn("custom:", text)
        self.assertIn("slopthreshold==2.9.1", text)
        self.assertIn("zizmor==1.33.1", text)
        self.assertNotIn("2.8.0", text)
        self.assertTrue(any("in place" in n for n in notes))

    def test_existing_quality_without_pin_is_not_duplicated(self):
        workflows = self.root / ".github" / "workflows"
        workflows.mkdir(parents=True)
        (workflows / "quality.yml").write_text(
            "name: mine\njobs: {}\n", encoding="utf-8")
        entry = zh._adopt_entry(
            None, ".github/workflows/quality.yml",
            content=b"name: quality\njobs: {}\n",
            group="ci-workflows")
        with mock.patch.object(zh, "_zh_version",
                               return_value="2.9.1"):
            action, _merged, notes = zh._classify(
                entry, self.root, set())
        self.assertEqual(action, "identical")
        self.assertTrue(any("not duplicated" in n for n in notes))

    # --- generated frontend job only with package.json ---

    def test_frontend_job_only_with_package_json(self):
        entries, notes = [], []
        zh._plan_ci_workflows(ROOT / "packs", entries, kind="app",
                              target=self.root, notes=notes)
        text = zh._entry_bytes(self._quality_entry(entries)).decode()
        self.assertNotIn("\n  frontend:", text)
        self.assertNotIn("frontend", text.split("needs:")[1]
                         .splitlines()[0])
        self.assertIn("\n  backend:", text)
        self.assertTrue(any("package.json" in n for n in notes))

        (self.root / "package.json").write_text("{}\n",
                                                encoding="utf-8")
        entries = []
        zh._plan_ci_workflows(ROOT / "packs", entries, kind="app",
                              target=self.root, notes=[])
        text = zh._entry_bytes(self._quality_entry(entries)).decode()
        self.assertIn("\n  frontend:", text)
        self.assertIn("frontend", text.split("needs:")[1]
                      .splitlines()[0])

    def test_semi_frontend_job_stripped_without_package_json(self):
        entries = []
        zh._plan_ci_workflows(ROOT / "packs", entries, kind="app",
                              smell="semi-smelly", target=self.root,
                              notes=[])
        text = zh._entry_bytes(self._quality_entry(entries)).decode()
        self.assertNotIn("\n  frontend:", text)
        self.assertIn("pip install slopthreshold", text)

    # --- Azure DevOps remote: no GitHub workflow proposal ---

    def test_azure_remote_no_github_workflow_pin_in_place(self):
        subprocess.run([shutil.which("git"), "init", "-q"], cwd=self.root,
                       check=True)
        subprocess.run(
            [shutil.which("git"), "remote", "add", "origin",
             "https://dev.azure.com/org/proj/_git/repo"],
            cwd=self.root, check=True)
        (self.root / "azure-pipelines.yml").write_text(
            "steps:\n  - script: pip install "
            "slopthreshold==2.8.0 && zh check\n", encoding="utf-8")
        entries, notes = [], []
        with mock.patch.object(zh, "_zh_version",
                               return_value="2.9.1"):
            zh._plan_ci_workflows(ROOT / "packs", entries,
                                  kind="app", target=self.root,
                                  notes=notes)
        self.assertFalse(any(e["dst"].startswith(".github/")
                             for e in entries))
        self.assertEqual([e["dst"] for e in entries],
                         ["azure-pipelines.yml"])
        self.assertIn("slopthreshold==2.9.1",
                      zh._entry_bytes(entries[0]).decode())
        self.assertTrue(any("Azure DevOps" in n for n in notes))
        action, merged, _notes = zh._classify(
            entries[0], self.root, set())
        self.assertEqual(action, "merge")
        self.assertIn("slopthreshold==2.9.1", merged.decode())

    def test_azure_ssh_remote_detected_github_not(self):
        subprocess.run([shutil.which("git"), "init", "-q"], cwd=self.root,
                       check=True)
        subprocess.run(
            [shutil.which("git"), "remote", "add", "origin",
             "git@ssh.dev.azure.com:v3/org/proj/repo"],
            cwd=self.root, check=True)
        self.assertTrue(zh._is_azure_devops_remote(self.root))
        subprocess.run(
            [shutil.which("git"), "remote", "set-url", "origin",
             "https://github.com/org/repo.git"],
            cwd=self.root, check=True)
        self.assertFalse(zh._is_azure_devops_remote(self.root))

    # --- tsconfig JSONC ---

    def test_tsconfig_jsonc_inline_block_and_string_markers(self):
        path = self.root / "tsconfig.json"
        path.write_text(
            '{\n'
            '  // leading comment\n'
            '  "compilerOptions": { /* block */ "strict": true, '
            '"baseUrl": "https://example.com/a", }, // inline\n'
            '  "include": ["src/**/*",],\n'
            '}\n', encoding="utf-8")
        data = zh._tsconfig_data(path)
        self.assertIsNotNone(data)
        self.assertIs(data["compilerOptions"]["strict"], True)
        self.assertEqual(data["compilerOptions"]["baseUrl"],
                         "https://example.com/a")
        self.assertEqual(data["include"], ["src/**/*"])
        problems, warnings, strict, _templates = \
            zh._tsconfig_audit(path)
        self.assertEqual((problems, warnings), ([], []))
        self.assertTrue(strict)

    def test_merge_json_existing_tsconfig_jsonc_kept_verbatim(self):
        existing = (b'{\n  // mine\n  "compilerOptions": '
                    b'{"strict": true,},\n}\n')
        incoming = b'{"compilerOptions": {"strict": true}}\n'
        merged, _notes = zh._merge_json(existing, incoming)
        self.assertEqual(merged, existing)


if __name__ == "__main__":
    unittest.main()
