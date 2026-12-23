"""Mutation gate (zh mutation, ST-GATE-11).

Unittest style: the CI tool unit-test step runs unittest without
pytest. Engines are mocked - no real mutmut/Stryker run in CI.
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
    base = {"staged": False, "command": "mutation",
            "base": None, "diff": False}
    base.update(overrides)
    return types.SimpleNamespace(**base)


class MutationGateTests(unittest.TestCase):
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

    def test_composite_skips_until_opted_in(self):
        result = zh.check_mutation(_args(command="release"))
        self.assertEqual(result["status"], "skip")
        self.assertIn("pending", result["detail"])

    def test_no_engine_skips_with_reason(self):
        with mock.patch.object(zh, "_mutmut_available",
                               return_value=False), \
                mock.patch.object(zh, "_stryker_configured",
                                  return_value=False):
            result = zh.check_mutation(_args())
        self.assertEqual(result["status"], "skip")
        self.assertIn("no mutation engine", result["detail"])

    def test_default_threshold_warns_below(self):
        with mock.patch.object(zh, "_mutmut_available",
                               return_value=True), \
                mock.patch.object(zh, "_stryker_configured",
                                  return_value=False), \
                mock.patch.object(
                    zh, "_run_mutmut",
                    return_value=(40.0, 0, "killed: 4\nsurvived: 6")), \
                mock.patch.object(zh, "_mutation_paths",
                                  return_value=(["src/a.py"],
                                                "configured paths")):
            result = zh.check_mutation(_args())
        self.assertEqual(result["status"], "warn")
        self.assertIn("40.0%", result["detail"])

    def test_configured_threshold_fails_below(self):
        self.write(".slopthreshold/mutation.json",
                   json.dumps({"min_score": 80,
                               "paths": ["src/a.py"]}))
        with mock.patch.object(zh, "_mutmut_available",
                               return_value=True), \
                mock.patch.object(zh, "_stryker_configured",
                                  return_value=False), \
                mock.patch.object(
                    zh, "_run_mutmut",
                    return_value=(70.0, 0, "")):
            result = zh.check_mutation(_args(command="release"))
        self.assertEqual(result["status"], "fail")

    def test_above_threshold_passes(self):
        self.write(".slopthreshold/mutation.json",
                   json.dumps({"min_score": 60,
                               "paths": ["src/a.py"]}))
        with mock.patch.object(zh, "_mutmut_available",
                               return_value=True), \
                mock.patch.object(zh, "_stryker_configured",
                                  return_value=False), \
                mock.patch.object(
                    zh, "_run_mutmut",
                    return_value=(85.0, 0, "")):
            result = zh.check_mutation(_args())
        self.assertEqual(result["status"], "pass")

    def test_engine_without_score_fails(self):
        with mock.patch.object(zh, "_mutmut_available",
                               return_value=True), \
                mock.patch.object(zh, "_stryker_configured",
                                  return_value=False), \
                mock.patch.object(
                    zh, "_run_mutmut",
                    return_value=(None, 2, "boom")), \
                mock.patch.object(zh, "_mutation_paths",
                                  return_value=([], "changed")):
            result = zh.check_mutation(_args())
        self.assertEqual(result["status"], "fail")
        self.assertIn("no score", result["detail"])

    def test_bad_config_fails(self):
        self.write(".slopthreshold/mutation.json",
                   json.dumps({"min_score": 140}))
        result = zh.check_mutation(_args())
        self.assertEqual(result["status"], "fail")
        self.assertIn("min_score", result["detail"])

    def test_score_parsers(self):
        self.assertEqual(
            zh._mutation_score_from_text("Mutation score: 72.5%"),
            72.5)
        self.assertEqual(
            zh._mutation_score_from_text("killed 3/4"), 75.0)
        self.assertEqual(
            zh._mutation_score_from_text(
                "killed: 8\nsurvived: 2\ntimeout: 0"), 80.0)
        self.assertIsNone(zh._mutation_score_from_text("nothing"))

    def test_stryker_report_score(self):
        self.write("reports/mutation/mutation.json", json.dumps({
            "files": {"a.ts": {"mutants": [
                {"status": "Killed"}, {"status": "Survived"},
                {"status": "Timeout"}, {"status": "Ignored"}]}}}))
        self.assertAlmostEqual(zh._stryker_report_score(), 66.7,
                               places=1)

    def test_stryker_configured_detection(self):
        self.assertFalse(zh._stryker_configured())
        self.write("stryker-config.json", "{}")
        self.assertTrue(zh._stryker_configured())

    def test_not_in_pr_composite_but_in_release(self):
        self.assertNotIn("mutation", zh.COMPOSITES["pr"])
        self.assertNotIn("mutation", zh.COMPOSITES["check"])
        self.assertIn("mutation", zh.COMPOSITES["release"])
        self.assertIn("mutation", zh.GRANULAR)

    def test_adopt_group_pending_default_off(self):
        group = zh._feature_group_by_id("mutation")
        self.assertEqual(group["since"], "2.6.0")
        self.assertFalse(zh._legacy_decisions()["mutation"])
        self.assertFalse(
            zh._template_decisions("stealth")["mutation"])
        self.assertTrue(
            zh._template_decisions("minimal")["mutation"])

    def test_run_mutmut_scores_from_results(self):
        calls = []
        def fake_run(cmd):
            calls.append(cmd)
            return 0, "killed: 8 survived: 2"
        with mock.patch.object(zh, "run", fake_run):
            score, code, _out = zh._run_mutmut(["a.py", "b.cs"])
        self.assertAlmostEqual(score, 80.0)
        self.assertEqual(code, 0)
        self.assertIn("--paths-to-mutate", calls[0])
        self.assertIn("a.py", calls[0][-1])

    def test_run_stryker_js_and_dotnet(self):
        seen = []
        def fake_run(cmd):
            seen.append(cmd)
            return 0, "mutation score: 75%"
        with mock.patch.object(zh, "run", fake_run):
            score, _c, _o = zh._run_stryker(["src/a.ts"])
            self.assertAlmostEqual(score, 75.0)
            self.assertEqual(seen[-1][:3], ["npx", "stryker", "run"])
            score, _c, _o = zh._run_stryker(["src/A.cs"])
            self.assertEqual(seen[-1], ["dotnet", "stryker",
                                    "--mutate", "**/A.cs"])

    def test_config_file_errors_and_merge(self):
        self.write(zh.MUTATION_REL, "{not json")
        _config, problems = zh._mutation_config()
        self.assertTrue(any("does not parse" in p for p in problems))
        self.write(zh.MUTATION_REL, "[1, 2]")
        _config, problems = zh._mutation_config()
        self.assertTrue(any("JSON object" in p for p in problems))
        self.write(zh.MUTATION_REL, json.dumps(
            {"paths": ["src"], "engine": "mutmut",
             "fail_below": True}))
        config, problems = zh._mutation_config()
        self.assertEqual(problems, [])
        self.assertEqual(config["paths"], ["src"])
        self.assertEqual(config["engine"], "mutmut")
        self.assertTrue(config["fail_below"])

    def test_doctor_row_states(self):
        row = zh._doctor_mutation_row()
        self.assertEqual(row["status"], "pass")
        self.assertIn("pending decision", row["detail"])
        self.write(zh.MUTATION_REL, "{bad")
        row = zh._doctor_mutation_row()
        self.assertEqual(row["status"], "warn")

    def test_opted_in_via_adopt_features(self):
        with mock.patch.object(
                zh, "ZH_CONFIG",
                {"adopt": {"features": {"mutation": True}}}):
            self.assertTrue(
                zh._mutation_opted_in(_args(command="release")))


if __name__ == "__main__":
    unittest.main()
