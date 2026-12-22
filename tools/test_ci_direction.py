"""Tests for the direction-aware CI gate (tools/ci_direction.py)."""

import unittest

import ci_direction as direction


class DecideTests(unittest.TestCase):
    def decide(self, **overrides):
        facts = dict(event="pull_request", head_ref="Prod",
                     base_ref="Dev", same_repo=True, base_ancestor=True,
                     head_on_branch=True, required_green=True)
        facts.update(overrides)
        return direction.decide(**facts)[0]

    def test_backward_sync_with_proof_skips(self):
        self.assertEqual(self.decide(), "sync")
        self.assertEqual(self.decide(head_ref="UAT", base_ref="Dev"), "sync")
        self.assertEqual(self.decide(head_ref="Prod", base_ref="UAT"), "sync")

    def test_forward_merges_run_full(self):
        self.assertEqual(self.decide(head_ref="Dev", base_ref="UAT"), "full")
        self.assertEqual(self.decide(head_ref="UAT", base_ref="Prod"), "full")
        self.assertEqual(self.decide(head_ref="Dev", base_ref="Prod"), "full")

    def test_feature_branch_runs_full(self):
        self.assertEqual(self.decide(head_ref="fix/x", base_ref="Dev"), "full")

    def test_push_and_dispatch_run_full(self):
        self.assertEqual(self.decide(event="push"), "full")
        self.assertEqual(self.decide(event="workflow_dispatch"), "full")

    def test_new_combined_content_runs_full(self):
        self.assertEqual(self.decide(base_ancestor=False), "full")

    def test_unproven_head_runs_full(self):
        self.assertEqual(self.decide(head_on_branch=False), "full")
        self.assertEqual(self.decide(required_green=False), "full")
        self.assertEqual(self.decide(same_repo=False), "full")


class RequiredChecksTests(unittest.TestCase):
    def runs(self, conclusion="success", run_id="111"):
        return [{"name": name, "conclusion": conclusion,
                 "details_url": f"https://github.com/o/r/actions/runs/{run_id}/job/1"}
                for name in direction.REQUIRED_CHECKS]

    def test_all_green_outside_current_run(self):
        self.assertTrue(direction.required_checks_green(self.runs(), "222"))

    def test_current_run_success_does_not_prove_itself(self):
        self.assertFalse(direction.required_checks_green(self.runs(), "111"))

    def test_missing_or_failed_check_is_not_proof(self):
        self.assertFalse(direction.required_checks_green(self.runs()[:3], "222"))
        self.assertFalse(direction.required_checks_green(
            self.runs(conclusion="failure"), "222"))
        self.assertFalse(direction.required_checks_green([], "222"))

    def test_in_progress_rerun_keeps_earlier_proof(self):
        runs = self.runs() + self.runs(conclusion=None, run_id="222")
        self.assertTrue(direction.required_checks_green(runs, "222"))


if __name__ == "__main__":
    unittest.main()


class MainTests(unittest.TestCase):
    def run_main(self, env):
        import os
        import tempfile
        from pathlib import Path
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            full_env = dict(env)
            full_env["GITHUB_OUTPUT"] = str(Path(tmp) / "out")
            full_env["GITHUB_STEP_SUMMARY"] = str(Path(tmp) / "sum")
            with mock.patch.dict(os.environ, full_env, clear=True):
                self.assertEqual(direction.main(), 0)
            return Path(full_env["GITHUB_OUTPUT"]).read_text(encoding="utf-8")

    def test_push_writes_full_mode(self):
        out = self.run_main({"GITHUB_EVENT_NAME": "push"})
        self.assertIn("mode=full", out)
        self.assertIn('sonar_runner=["self-hosted", "home"]', out)

    def test_proven_sync_writes_sync_mode_and_ubuntu_runner(self):
        from unittest import mock
        env = {"GITHUB_EVENT_NAME": "pull_request", "HEAD_REF": "Prod",
               "BASE_REF": "Dev", "HEAD_SHA": "a" * 40,
               "BASE_SHA": "b" * 40, "HEAD_REPO": "o/r",
               "GITHUB_REPOSITORY": "o/r", "GH_TOKEN": "x",
               "GITHUB_RUN_ID": "999"}
        green = [{"name": name, "conclusion": "success",
                  "details_url": "https://github.com/o/r/actions/runs/111/job/1"}
                 for name in direction.REQUIRED_CHECKS]
        with mock.patch.object(direction, "_git_ok", return_value=True), \
                mock.patch.object(direction, "_fetch_check_runs",
                                  return_value=green):
            out = self.run_main(env)
        self.assertIn("mode=sync", out)
        self.assertIn('sonar_runner="ubuntu-latest"', out)

    def test_proof_error_falls_back_to_full(self):
        from unittest import mock
        env = {"GITHUB_EVENT_NAME": "pull_request", "HEAD_REF": "Prod",
               "BASE_REF": "Dev", "HEAD_SHA": "a" * 40,
               "BASE_SHA": "b" * 40, "HEAD_REPO": "o/r",
               "GITHUB_REPOSITORY": "o/r", "GH_TOKEN": "x"}
        with mock.patch.object(direction, "_git_ok",
                               side_effect=RuntimeError("boom")):
            out = self.run_main(env)
        self.assertIn("mode=full", out)


class HelperTests(unittest.TestCase):
    def test_fetch_rejects_unvalidated_parts(self):
        with self.assertRaises(ValueError):
            direction._fetch_check_runs("o/r;rm", "a" * 40, "x")
        with self.assertRaises(ValueError):
            direction._fetch_check_runs("o/r", "not-a-sha", "x")

    def test_git_ok_without_git(self):
        from unittest import mock
        with mock.patch.object(direction.shutil, "which", return_value=None):
            self.assertFalse(direction._git_ok("status"))

    def test_git_ok_reports_exit_code(self):
        from unittest import mock
        done = mock.Mock(returncode=0)
        with mock.patch.object(direction.shutil, "which",
                               return_value="/usr/bin/git"), \
                mock.patch.object(direction.subprocess, "run",
                                  return_value=done):
            self.assertTrue(direction._git_ok("status"))


class FetchTests(unittest.TestCase):
    def test_fetch_pages_until_short_batch(self):
        import io
        import json
        from unittest import mock
        payload = json.dumps({"check_runs": [{"name": "x"}]}).encode()
        with mock.patch.object(direction.urllib.request, "urlopen",
                               return_value=io.BytesIO(payload)):
            runs = direction._fetch_check_runs("o/r", "a" * 40, "token")
        self.assertEqual(runs, [{"name": "x"}])
