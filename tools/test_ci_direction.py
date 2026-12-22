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
