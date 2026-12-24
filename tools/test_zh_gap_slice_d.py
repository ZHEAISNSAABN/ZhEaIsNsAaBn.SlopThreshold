import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import check_ci_config as c


def wf(tmp, name, text):
    d = pathlib.Path(tmp) / ".github" / "workflows"
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text(text, encoding="utf-8")
    return p

BASE = "permissions: {}\n"
class CrossWorkflow(unittest.TestCase):
    def test_workflow_run_artifact_execute_fails(self):
        with tempfile.TemporaryDirectory() as t:
            p = wf(t, "a.yml", BASE + "on:\n  workflow_run:\n    workflows: [CI]\njobs:\n  x:\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n    steps:\n      - uses: actions/download-artifact@aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n      - run: ./artifact/run.sh\n")
            msgs = [m for _, _, m in c._cross_workflow_findings([p])]
            self.assertTrue(any("ST-CI-03" in m and "artifact" in m for m in msgs))
    def test_secrets_inherit_external_fails_local_passes(self):
        with tempfile.TemporaryDirectory() as t:
            p = wf(t, "a.yml", BASE + "on: pull_request\njobs:\n  x:\n    uses: other/repo/.github/workflows/x.yml@aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n    secrets: inherit\n")
            msgs = [m for _, _, m in c._cross_workflow_findings([p])]
            self.assertTrue(any("secrets: inherit" in m for m in msgs))
            p2 = wf(t, "b.yml", BASE + "on: pull_request\njobs:\n  y:\n    uses: ./.github/workflows/local.yml\n    secrets: inherit\n")
            msgs2 = [m for _, _, m in c._cross_workflow_findings([p2])]
            self.assertFalse(any("secrets: inherit" in m for m in msgs2))
    def test_continue_on_error_and_paths_warn(self):
        with tempfile.TemporaryDirectory() as t:
            p = wf(t, "a.yml", BASE + "on:\n  pull_request:\n    paths: ['src/**']\njobs:\n  x:\n    name: Gate\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n    continue-on-error: true\n    steps:\n      - run: echo hi\n")
            msgs = [m for _, _, m in c._cross_workflow_findings([p])]
            self.assertTrue(any("can never block" in m for m in msgs))
            self.assertTrue(any("paths filter" in m for m in msgs))
    def test_push_paths_no_warn(self):
        with tempfile.TemporaryDirectory() as t:
            p = wf(t, "a.yml", BASE + "on:\n  push:\n    paths: ['src/**']\n  pull_request:\njobs:\n  x:\n    name: Gate\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n    steps:\n      - run: echo hi\n")
            msgs = [m for _, _, m in c._cross_workflow_findings([p])]
            self.assertFalse(any("paths filter" in m for m in msgs))
    def test_declared_required_missing_fails_present_passes(self):
        with tempfile.TemporaryDirectory() as t:
            p = wf(t, "a.yml", BASE + "on: pull_request\njobs:\n  x:\n    name: Gate\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n    steps:\n      - run: echo hi\n")
            old = os.getcwd()
            os.chdir(t)
            try:
                pathlib.Path("zh.json").write_text(json.dumps({"ci": {"required_checks": ["Gate", "Renamed"]}}))
                msgs = [m for _, _, m in c._cross_workflow_findings([p])]
                self.assertTrue(any("Renamed" in m for m in msgs))
                self.assertFalse(any("'Gate'" in m for m in msgs))
            finally:
                os.chdir(old)
    def test_duplicate_job_names_warn(self):
        with tempfile.TemporaryDirectory() as t:
            body = BASE + "on: pull_request\njobs:\n  x:\n    name: Gate\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n    steps:\n      - run: echo hi\n"
            msgs = [m for _, _, m in c._cross_workflow_findings([wf(t, "a.yml", body), wf(t, "b.yml", body)])]
            self.assertTrue(any("ambiguous" in m for m in msgs))

if __name__ == "__main__":
    unittest.main()
