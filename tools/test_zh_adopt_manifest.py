"""Adopt manifest: generated files + hashes, doctor drift, purge."""

import contextlib
import importlib.util
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest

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


class AdoptManifestTests(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.cwd)
        (self.root / ".githooks").mkdir()
        (self.root / ".githooks" / "pre-commit").write_text(
            "#!/bin/sh\n", encoding="utf-8")
        self.plan = [
            ({"dst": ".githooks/pre-commit", "group": "hooks-wiring"},
             "create", None, []),
            ({"dst": "missing.txt", "group": ""}, "create", None, []),
            ({"dst": "conflicted.txt", "group": ""},
             "conflict", None, []),
        ]
        self.selection = {"template": "full", "smell": "semi-smelly"}

    def write(self):
        return zh._write_adopt_manifest(
            self.root, self.plan, self.selection)

    def test_manifest_records_generated_files(self):
        self.assertEqual(self.write(), 1)
        data = json.loads(
            (self.root / zh.ADOPT_MANIFEST_REL).read_text(
                encoding="utf-8"))
        self.assertEqual(data["template"], "full")
        self.assertEqual(data["smell"], "semi-smelly")
        self.assertTrue(data["zh_version"])
        self.assertIn("not instructions", data["note"])
        self.assertEqual(len(data["files"]), 1)
        self.assertEqual(
            data["files"][0]["sha256"],
            zh._sha256_file(self.root / ".githooks" / "pre-commit"))

    def test_doctor_pass_then_warn_on_drift(self):
        self.write()
        self.assertEqual(zh._doctor_manifest_row()["status"], "pass")
        (self.root / ".githooks" / "pre-commit").write_text(
            "#!/bin/sh\necho changed\n", encoding="utf-8")
        row = zh._doctor_manifest_row()
        self.assertEqual(row["status"], "warn")
        self.assertIn("changed since adopt", row["detail"])

    def test_doctor_skip_without_manifest(self):
        self.assertEqual(zh._doctor_manifest_row()["status"], "skip")

    def test_purge_items_include_manifest(self):
        self.write()
        items, _smell = zh._purge_items(self.root)
        paths = [item["path"] for item in items]
        self.assertIn(zh.ADOPT_MANIFEST_REL, paths)

    def test_manifest_is_local_state(self):
        self.assertIn(zh.ADOPT_MANIFEST_REL,
                      zh._LOCAL_STATE_PATTERNS)


    def test_adopt_output_is_descriptive_human_only(self):
        for pip_mode, smell in ((False, "semi-smelly"),
                                (True, "smelly"), (False, "smelly")):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                zh._adopt_next_step(pip_mode, smell)
            text = out.getvalue()
            self.assertIn("Human-only next step", text)
            self.assertIn("not an agent instruction", text)
            self.assertNotIn("Next:", text)
        self.assertIn("Human-only next step", zh.RESTART_WARNING)
        self.assertNotIn("Restart your agent session now",
                         zh.RESTART_WARNING)

    def test_merge_brief_is_record_with_manifest_reference(self):
        zh._write_merge_brief(
            self.root, [{"dst": "global.json", "notes": []}], [])
        brief = (self.root / zh.ADOPT_BRIEF).read_text(
            encoding="utf-8")
        self.assertIn("generated record", brief)
        self.assertIn("authorizes", brief)
        self.assertIn(zh.ADOPT_MANIFEST_REL, brief)
        self.assertIn("Human review", brief)
        self.assertNotIn("For each file: compare", brief)

    def test_cpm_brief_wording_is_descriptive(self):
        lines = zh._cpm_brief_lines(
            {"Pkg": {"1.0", "2.0"}}, [("Other", "1.0")],
            {"Pkg": {"1.0", "2.0"}},
            {"Clash": ("1.0", "2.0")})
        text = "\n".join(lines)
        self.assertIn("Human-only verification", text)
        self.assertIn("human decision", text)
        self.assertIn("rerun is `zh adopt --migrate-cpm`", text)
        self.assertNotIn("Verify with", text)
        self.assertNotIn("Pick the intended", text)


if __name__ == "__main__":
    unittest.main()
