"""Gap slice L: test-oracle smells + flaky lifecycle.

Unittest style: the CI tool unit-test step runs unittest without
pytest. assertEqual(actual, expected) throughout.
"""

import datetime
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import types as _types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh


def _args(command="test-oracle", **overrides):
    base = {"staged": False, "diff": False, "base": None,
            "command": command}
    base.update(overrides)
    return _types.SimpleNamespace(**base)


FUTURE = (datetime.datetime.now(datetime.timezone.utc).date()
          + datetime.timedelta(days=30)).isoformat()
PAST = (datetime.datetime.now(datetime.timezone.utc).date()
        - datetime.timedelta(days=1)).isoformat()
PY_CLEAN = "def test_adds():\n    assert 1 + 1 == 2\n"
CS_CLEAN = (
    "using Xunit;\n\npublic class CalcTests\n{\n"
    "    [Fact]\n    public void Adds()\n    {\n"
    "        Assert.Equal(2, 1 + 1);\n    }\n}\n")
TS_CLEAN = (
    "it('adds', () => {\n"
    "  expect(1 + 1).toBe(2);\n});\n")


class _TmpRepo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.getcwd()
        os.chdir(self._tmp.name)
        self._config = zh.ZH_CONFIG
        zh.ZH_CONFIG = {}

    def tearDown(self):
        zh.ZH_CONFIG = self._config
        os.chdir(self._old)
        self._tmp.cleanup()

    def write(self, name, text):
        path = pathlib.Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def check_oracle(self, **overrides):
        return zh.check_test_oracle(_args(**overrides))

    def _check_flaky(self):
        return zh.check_flaky(_args(command="flaky"))

    def write_flaky(self, data):
        self.write(zh.FLAKY_REL, json.dumps(data))

    def git(self, *argv):
        subprocess.run(["git", *argv], check=True,  # noqa: S607
                       capture_output=True, text=True)

    def _git_commit_all(self):
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("-c", "user.email=t@example.com",
                 "-c", "user.name=T", "commit", "-qm", "init")


class ConfigOptInTests(_TmpRepo):
    def test_composite_skips_until_declared(self):
        self.write("test_app.py", "def test_x():\n    pass\n")
        res = self.check_oracle(command="pr")
        self.assertEqual(res["status"], "skip")
        self.assertIn("opt-in, default off", res["detail"])

    def test_declared_block_grades_in_pr(self):
        zh.ZH_CONFIG = {"test_oracle": {"enabled": True}}
        self.write("test_app.py", PY_CLEAN)
        res = self.check_oracle(command="pr")
        self.assertEqual(res["status"], "pass")

    def test_enabled_false_skips_pr_direct_still_runs(self):
        zh.ZH_CONFIG = {"test_oracle": {"enabled": False}}
        self.write("test_app.py", PY_CLEAN)
        self.assertEqual(self.check_oracle(command="pr")["status"],
                         "skip")
        self.assertEqual(self.check_oracle()["status"], "pass")

    def test_unknown_key_fails_named(self):
        zh.ZH_CONFIG = {"test_oracle": {"enabeld": True}}
        self.write("test_app.py", PY_CLEAN)
        res = self.check_oracle()
        self.assertEqual(res["status"], "fail")
        self.assertIn("unknown key(s) enabeld", res["detail"])

    def test_non_bool_enabled_fails(self):
        zh.ZH_CONFIG = {"test_oracle": {"enabled": "yes"}}
        res = self.check_oracle()
        self.assertEqual(res["status"], "fail")
        self.assertIn("enabled must be", res["detail"])

    def test_allow_must_be_a_list(self):
        zh.ZH_CONFIG = {"test_oracle": {"allow": "test_app.py"}}
        res = self.check_oracle()
        self.assertEqual(res["status"], "fail")
        self.assertIn("allow must be a list", res["detail"])

    def test_no_test_sources_skips_with_position(self):
        res = self.check_oracle()
        self.assertEqual(res["status"], "skip")
        self.assertIn("position:", res["detail"])

    def test_wiring_granular_and_pr_not_check(self):
        self.assertEqual(zh.GRANULAR["test-oracle"],
                         zh.check_test_oracle)
        self.assertIn("test-oracle", zh.COMPOSITES["pr"])
        self.assertNotIn("test-oracle", zh.COMPOSITES["check"])


class PythonOracleTests(_TmpRepo):
    def check(self, text):
        self.write("test_app.py", text)
        return self.check_oracle()

    def test_clean_passes(self):
        res = self.check(PY_CLEAN)
        self.assertEqual(res["status"], "pass")
        self.assertIn("1 test(s)", res["detail"])

    def test_empty_test_warns(self):
        res = self.check("def test_x():\n    pass\n")
        self.assertEqual(res["status"], "warn")
        self.assertIn("test_x empty-test", res["detail"])

    def test_docstring_only_is_empty(self):
        res = self.check('def test_x():\n    """later"""\n')
        self.assertIn("empty-test", res["detail"])

    def test_assertion_free_warns(self):
        res = self.check(
            "def test_x():\n    result = compute()\n"
            "    print(result)\n")
        self.assertEqual(res["status"], "warn")
        self.assertIn("assertion-free", res["detail"])

    def test_assert_true_is_tautology(self):
        res = self.check("def test_x():\n    assert True\n")
        self.assertIn("tautology", res["detail"])

    def test_assert_same_name_is_tautology(self):
        res = self.check(
            "def test_x():\n    value = compute()\n"
            "    assert value == value\n")
        self.assertIn("tautology", res["detail"])

    def test_assert_equal_same_arg_is_tautology(self):
        res = self.check(
            "class TestCalc:\n"
            "    def test_x(self):\n"
            "        self.assertEqual(total, total)\n")
        self.assertIn("tautology", res["detail"])

    def test_tautology_beside_real_still_warns(self):
        res = self.check(
            "def test_x():\n    assert compute() == 2\n"
            "    assert True\n")
        self.assertEqual(res["status"], "warn")
        self.assertIn("tautology", res["detail"])

    def test_snapshot_only_warns(self):
        res = self.check(
            "def test_x(snapshot):\n"
            "    snapshot.assert_match(compute())\n")
        self.assertIn("snapshot-only", res["detail"])

    def test_snapshot_compare_warns(self):
        res = self.check(
            "def test_x(snapshot):\n"
            "    assert compute() == snapshot\n")
        self.assertIn("snapshot-only", res["detail"])

    def test_snapshot_beside_real_passes(self):
        res = self.check(
            "def test_x(snapshot):\n"
            "    assert compute() == 2\n"
            "    snapshot.assert_match(compute())\n")
        self.assertEqual(res["status"], "pass")

    def test_mock_only_warns(self):
        res = self.check(
            "def test_x(mock):\n    run(mock)\n"
            "    mock.save.assert_called_once()\n")
        self.assertIn("mock-only", res["detail"])

    def test_mock_beside_real_passes(self):
        res = self.check(
            "def test_x(mock):\n"
            "    assert run(mock) == 2\n"
            "    mock.save.assert_called_once()\n")
        self.assertEqual(res["status"], "pass")

    def test_no_assert_async_warns(self):
        res = self.check(
            "async def test_x():\n    await compute()\n")
        self.assertIn("no-assert-async", res["detail"])

    def test_async_with_assert_passes(self):
        res = self.check(
            "async def test_x():\n"
            "    assert await compute() == 2\n")
        self.assertEqual(res["status"], "pass")

    def test_commented_assertion_only_warns(self):
        res = self.check(
            "def test_x():\n    result = compute()\n"
            "    # assert result == 2\n")
        self.assertIn("commented-assertion", res["detail"])
        self.assertNotIn("assertion-free", res["detail"])

    def test_commented_beside_real_warns(self):
        res = self.check(
            "def test_x():\n    assert compute() == 2\n"
            "    # assert compute() == 3\n")
        self.assertEqual(res["status"], "warn")
        self.assertIn("commented-assertion", res["detail"])

    def test_pytest_raises_is_an_oracle(self):
        res = self.check(
            "import pytest\n\ndef test_x():\n"
            "    with pytest.raises(ValueError):\n"
            "        compute()\n")
        self.assertEqual(res["status"], "pass")

    def test_assert_helper_is_an_oracle(self):
        res = self.check(
            "def test_x():\n    assert_total(compute(), 2)\n")
        self.assertEqual(res["status"], "pass")

    def test_nested_helper_assert_does_not_count(self):
        res = self.check(
            "def test_x():\n"
            "    def helper():\n        assert compute() == 2\n"
            "    compute()\n")
        self.assertIn("assertion-free", res["detail"])

    def test_allow_kind_silences(self):
        zh.ZH_CONFIG = {"test_oracle": {
            "allow": ["test_app.py:empty-test"]}}
        res = self.check("def test_x():\n    pass\n")
        self.assertEqual(res["status"], "pass")

    def test_allow_path_silences(self):
        zh.ZH_CONFIG = {"test_oracle": {
            "allow": ["test_app.py"]}}
        res = self.check("def test_x():\n    assert True\n")
        self.assertEqual(res["status"], "pass")


class CSharpOracleTests(_TmpRepo):
    def check(self, body, attr="[Fact]",
              signature="public void Adds()"):
        self.write("CalcTests.cs",
                   "using Xunit;\n\npublic class CalcTests\n{\n"
                   f"    {attr}\n    {signature}\n    {{\n"
                   f"{body}    }}\n}}\n")
        return self.check_oracle()

    def test_clean_passes(self):
        self.write("CalcTests.cs", CS_CLEAN)
        self.assertEqual(self.check_oracle()["status"], "pass")

    def test_empty_warns(self):
        res = self.check("")
        self.assertIn("empty-test", res["detail"])

    def test_assertion_free_warns(self):
        res = self.check("        var total = Calc.Add(1, 1);\n")
        self.assertIn("assertion-free", res["detail"])

    def test_assert_true_true_is_tautology(self):
        res = self.check("        Assert.True(true);\n")
        self.assertIn("tautology", res["detail"])

    def test_assert_equal_same_is_tautology(self):
        res = self.check(
            "        Assert.Equal(total, total);\n")
        self.assertIn("tautology", res["detail"])

    def test_assert_pass_is_tautology(self):
        res = self.check("        Assert.Pass();\n")
        self.assertIn("tautology", res["detail"])

    def test_snapshot_verify_only_warns(self):
        res = self.check(
            "        await Verify(Calc.Render());\n",
            signature="public async Task Renders()")
        self.assertIn("snapshot-only", res["detail"])

    def test_mock_verify_only_warns(self):
        res = self.check(
            "        _mock.Verify(m => m.Save(), Times.Once);\n")
        self.assertIn("mock-only", res["detail"])

    def test_received_only_warns(self):
        res = self.check(
            "        _service.Received(1).Save();\n")
        self.assertIn("mock-only", res["detail"])

    def test_mock_beside_real_passes(self):
        res = self.check(
            "        Assert.Equal(2, Calc.Add(1, 1));\n"
            "        _mock.Verify(m => m.Save(), Times.Once);\n")
        self.assertEqual(res["status"], "pass")

    def test_no_assert_async_warns(self):
        res = self.check(
            "        await Calc.RunAsync();\n",
            signature="public async Task Runs()")
        self.assertIn("no-assert-async", res["detail"])

    def test_commented_assertion_warns(self):
        res = self.check(
            "        var total = Calc.Add(1, 1);\n"
            "        // Assert.Equal(2, total);\n")
        self.assertIn("commented-assertion", res["detail"])

    def test_theory_attribute_graded(self):
        res = self.check("        Assert.True(true);\n",
                         attr="[Theory]")
        self.assertIn("tautology", res["detail"])

    def test_shouldly_is_an_oracle(self):
        res = self.check(
            "        Calc.Add(1, 1).ShouldBe(2);\n")
        self.assertEqual(res["status"], "pass")

    def test_non_test_method_ignored(self):
        self.write("CalcTests.cs",
                   "public class CalcTests\n{\n"
                   "    public void Helper()\n    {\n"
                   "        Calc.Add(1, 1);\n    }\n}\n")
        self.assertEqual(self.check_oracle()["status"], "pass")

    def test_expression_bodied_assert_passes(self):
        self.write("CalcTests.cs",
                   "public class CalcTests\n{\n"
                   "    [Fact]\n"
                   "    public void Adds() => "
                   "Assert.Equal(2, Calc.Add(1, 1));\n}\n")
        self.assertEqual(self.check_oracle()["status"], "pass")


class TypeScriptOracleTests(_TmpRepo):
    def check(self, text):
        self.write("calc.test.ts", text)
        return self.check_oracle()

    def test_clean_passes(self):
        self.assertEqual(self.check(TS_CLEAN)["status"], "pass")

    def test_empty_warns(self):
        res = self.check("it('adds', () => {});\n")
        self.assertIn("empty-test", res["detail"])

    def test_assertion_free_warns(self):
        res = self.check(
            "it('adds', () => {\n  const total = add(1, 1);\n"
            "  console.log(total);\n});\n")
        self.assertIn("assertion-free", res["detail"])

    def test_expect_true_is_tautology(self):
        res = self.check(
            "it('adds', () => {\n"
            "  expect(true).toBe(true);\n});\n")
        self.assertIn("tautology", res["detail"])

    def test_assert_equal_same_is_tautology(self):
        res = self.check(
            "test('adds', () => {\n"
            "  assert.equal(total, total);\n});\n")
        self.assertIn("tautology", res["detail"])

    def test_snapshot_only_warns(self):
        res = self.check(
            "it('renders', () => {\n"
            "  expect(render()).toMatchSnapshot();\n});\n")
        self.assertIn("snapshot-only", res["detail"])

    def test_snapshot_beside_real_passes(self):
        res = self.check(
            "it('renders', () => {\n"
            "  expect(render()).toContain('x');\n"
            "  expect(render()).toMatchSnapshot();\n});\n")
        self.assertEqual(res["status"], "pass")

    def test_mock_only_warns(self):
        res = self.check(
            "it('saves', () => {\n  run(save);\n"
            "  expect(save).toHaveBeenCalledTimes(1);\n});\n")
        self.assertIn("mock-only", res["detail"])

    def test_no_assert_async_warns(self):
        res = self.check(
            "it('loads', async () => {\n"
            "  await load();\n});\n")
        self.assertIn("no-assert-async", res["detail"])

    def test_commented_assertion_warns(self):
        res = self.check(
            "it('adds', () => {\n  const total = add(1, 1);\n"
            "  // expect(total).toBe(2);\n});\n")
        self.assertIn("commented-assertion", res["detail"])

    def test_skipped_test_ignored(self):
        res = self.check("it.skip('later', () => {});\n")
        self.assertEqual(res["status"], "pass")


class DiffIntroducedTests(_TmpRepo):
    def test_committed_smell_warns(self):
        self.write("test_app.py", "def test_x():\n    pass\n")
        self._git_commit_all()
        res = self.check_oracle()
        self.assertEqual(res["status"], "warn")
        self.assertIn("empty-test", res["detail"])
        self.assertNotIn("new/changed", res["detail"])

    def test_untracked_smell_fails(self):
        self.write("test_app.py", PY_CLEAN)
        self._git_commit_all()
        self.write("test_new.py", "def test_y():\n    pass\n")
        res = self.check_oracle()
        self.assertEqual(res["status"], "fail")
        self.assertIn("new/changed", res["detail"])
        self.assertIn("test_y empty-test", res["detail"])

    def test_changed_smell_fails(self):
        self.write("test_app.py", PY_CLEAN)
        self._git_commit_all()
        self.write("test_app.py", "def test_x():\n    pass\n")
        res = self.check_oracle()
        self.assertEqual(res["status"], "fail")

    def test_new_smell_fails_beside_pre_existing(self):
        self.write("test_old.py", "def test_old():\n    pass\n")
        self._git_commit_all()
        self.write("test_new.py",
                   "def test_new():\n    assert True\n")
        res = self.check_oracle()
        self.assertEqual(res["status"], "fail")
        self.assertIn("test_new tautology", res["detail"])
        self.assertIn("test_old empty-test", res["detail"])


class FlakyLifecycleTests(_TmpRepo):
    def quarantine(self, **entry):
        base = {"test": "t::x", "reason": "clock race here",
                "owner": "hassan", "issue": "#12",
                "expires": FUTURE}
        base.update(entry)
        self.write("test_app.py", PY_CLEAN)
        self.write_flaky({
            "history": {"t::x": ["fail", "pass"]},
            "quarantine": [base]})
        return self._check_flaky()

    def test_valid_quarantine_parks(self):
        res = self.quarantine()
        self.assertEqual(res["status"], "warn")
        self.assertIn("quarantined until", res["detail"])

    def test_issue_url_and_repo_shorthand_accepted(self):
        for issue in ("https://example.com/issues/12",
                      "owner/repo#12"):
            res = self.quarantine(issue=issue)
            self.assertEqual(res["status"], "warn", issue)

    def test_missing_owner_fails(self):
        res = self.quarantine(owner="")
        self.assertEqual(res["status"], "fail")
        self.assertIn("needs an owner", res["detail"])

    def test_missing_issue_fails(self):
        res = self.quarantine(issue="")
        self.assertEqual(res["status"], "fail")
        self.assertIn("needs an issue link", res["detail"])

    def test_issue_must_be_a_link(self):
        res = self.quarantine(issue="soon")
        self.assertEqual(res["status"], "fail")
        self.assertIn("needs an issue link", res["detail"])

    def test_expired_quarantine_still_fails(self):
        res = self.quarantine(expires=PAST)
        self.assertEqual(res["status"], "fail")
        self.assertIn("expired", res["detail"])

    def test_flips_below_threshold_no_suggestion(self):
        self.write("test_app.py", PY_CLEAN)
        self.write_flaky({"history": {
            "t::x": ["pass", "fail", "pass"]}})
        res = self._check_flaky()
        self.assertEqual(res["status"], "warn")
        self.assertIn("flipped 2x", res["detail"])
        self.assertNotIn("auto-quarantine", res["detail"])

    def test_flips_at_threshold_suggest_quarantine(self):
        self.write("test_app.py", PY_CLEAN)
        self.write_flaky({"history": {
            "t::x": ["pass", "fail", "pass", "fail"]}})
        res = self._check_flaky()
        self.assertEqual(res["status"], "warn")
        self.assertIn("auto-quarantine suggestion",
                      res["detail"])
        self.assertIn("flips_threshold 3", res["detail"])

    def test_custom_threshold(self):
        self.write("test_app.py", PY_CLEAN)
        self.write_flaky({
            "flips_threshold": 2,
            "history": {"t::x": ["pass", "fail", "pass"]}})
        res = self._check_flaky()
        self.assertIn("auto-quarantine suggestion",
                      res["detail"])

    def test_threshold_from_zh_json(self):
        zh.ZH_CONFIG = {"flaky": {"flips_threshold": 1}}
        self.write("test_app.py", PY_CLEAN)
        self.write_flaky({"history": {"t::x": ["pass", "fail"]}})
        res = self._check_flaky()
        self.assertIn("auto-quarantine suggestion",
                      res["detail"])

    def test_invalid_threshold_fails(self):
        self.write("test_app.py", PY_CLEAN)
        self.write_flaky({"flips_threshold": 0, "history": {}})
        res = self._check_flaky()
        self.assertEqual(res["status"], "fail")
        self.assertIn("flips_threshold must be", res["detail"])

    def test_quarantined_past_threshold_no_suggestion(self):
        self.write("test_app.py", PY_CLEAN)
        self.write_flaky({
            "history": {"t::x": ["pass", "fail", "pass",
                                 "fail", "pass"]},
            "quarantine": [{
                "test": "t::x", "reason": "clock race here",
                "owner": "hassan", "issue": "#12",
                "expires": FUTURE}]})
        res = self._check_flaky()
        self.assertIn("quarantined until", res["detail"])
        self.assertNotIn("auto-quarantine", res["detail"])

    def test_workflow_retry_count_warns(self):
        self.write("test_app.py", PY_CLEAN)
        self.write(".github/workflows/ci.yml",
                   "jobs:\n  test:\n    steps:\n"
                   "      - uses: nick-invision/retry@v3\n"
                   "        with:\n"
                   "          max_attempts: 3\n")
        res = self._check_flaky()
        self.assertEqual(res["status"], "warn")
        self.assertIn("ci-retry x3", res["detail"])

    def test_reruns_flag_warns(self):
        self.write("test_app.py", PY_CLEAN)
        self.write(".github/workflows/ci.yml",
                   "      - run: pytest --reruns 2\n")
        res = self._check_flaky()
        self.assertIn("ci-retry x2", res["detail"])

    def test_retry_action_without_count_warns(self):
        self.write("test_app.py", PY_CLEAN)
        self.write(".github/workflows/ci.yml",
                   "      - uses: some/retry-action@v1\n")
        res = self._check_flaky()
        self.assertIn("ci-retry x1", res["detail"])

    def test_zero_retries_and_comments_pass(self):
        self.write("test_app.py", PY_CLEAN)
        self.write(".github/workflows/ci.yml",
                   "# retries: 3 was masking, removed\n"
                   "      - run: pytest\n"
                   "        env:\n          retries: 0\n")
        res = self._check_flaky()
        self.assertEqual(res["status"], "pass")

    def test_azure_pipelines_retry_warns(self):
        self.write("test_app.py", PY_CLEAN)
        self.write("azure-pipelines.yml",
                   "steps:\n- script: dotnet test\n"
                   "  retryCountOnTaskFailure: 2\n"
                   "- script: pytest --reruns=1\n")
        res = self._check_flaky()
        self.assertIn("azure-pipelines.yml", res["detail"])
        self.assertIn("ci-retry", res["detail"])

    def test_retry_allow_silences(self):
        self.write("test_app.py", PY_CLEAN)
        self.write(".github/workflows/ci.yml",
                   "      - run: pytest --reruns 2\n")
        self.write_flaky({"allow": [
            ".github/workflows/ci.yml:ci-retry"]})
        res = self._check_flaky()
        self.assertEqual(res["status"], "pass")

    def test_retry_only_repo_warns_not_skips(self):
        self.write(".github/workflows/ci.yml",
                   "      - run: pytest --reruns 2\n")
        res = self._check_flaky()
        self.assertEqual(res["status"], "warn")
        self.assertIn("ci-retry", res["detail"])


if __name__ == "__main__":
    unittest.main()
