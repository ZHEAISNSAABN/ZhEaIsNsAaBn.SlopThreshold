"""Flaky-test flagging gate (zh flaky, ST-GATE-12).

Unittest style: the CI tool unit-test step runs unittest without
pytest.
"""

import datetime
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

CLEAN = "def test_adds():\n    assert 1 + 1 == 2\n"
SLEEPY = ("import time\n\n\ndef test_waits():\n"
          "    time.sleep(2)\n    assert True\n")
CLOCKY = ("import datetime\n\n\ndef test_now():\n"
          "    assert datetime.datetime.now().year > 2020\n")
SHARED = "CACHE = []\n\n\ndef test_uses():\n    CACHE.append(1)\n"
FUTURE = (datetime.datetime.now(datetime.timezone.utc).date()
          + datetime.timedelta(days=30)).isoformat()
PAST = (datetime.datetime.now(datetime.timezone.utc).date()
        - datetime.timedelta(days=1)).isoformat()


def _args(**overrides):
    base = {"staged": False, "command": "flaky",
            "base": None, "diff": False}
    base.update(overrides)
    return types.SimpleNamespace(**base)


class FlakyGateTests(unittest.TestCase):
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

    def write_config(self, data):
        self.write(zh.FLAKY_REL, json.dumps(data))

    def test_composite_skips_until_opted_in(self):
        self.write("test_app.py", SLEEPY)
        res = zh.check_flaky(_args(command="check"))
        self.assertEqual(res["status"], "skip")
        self.assertIn("pending decision", res["detail"])

    def test_clean_tests_pass(self):
        self.write("test_app.py", CLEAN)
        res = zh.check_flaky(_args())
        self.assertEqual(res["status"], "pass")

    def test_no_tests_skip(self):
        res = zh.check_flaky(_args())
        self.assertEqual(res["status"], "skip")

    def test_sleep_and_clock_warn(self):
        self.write("test_app.py", SLEEPY + CLOCKY)
        res = zh.check_flaky(_args())
        self.assertEqual(res["status"], "warn")
        self.assertIn("sleep", res["detail"])
        self.assertIn("wall-clock", res["detail"])

    def test_shared_mutable_state_warns(self):
        self.write("tests/test_app.py", SHARED)
        res = zh.check_flaky(_args())
        self.assertEqual(res["status"], "warn")
        self.assertIn("shared-state", res["detail"])

    def test_allow_silences_kind(self):
        self.write("test_app.py", SLEEPY)
        self.write_config({"allow": ["test_app.py:sleep"]})
        res = zh.check_flaky(_args())
        self.assertEqual(res["status"], "pass")

    def test_recorded_flips_warn_by_name(self):
        self.write("test_app.py", CLEAN)
        self.write_config({"history": {
            "test_app.py::test_x": ["pass", "fail", "pass"],
            "test_app.py::test_y": ["pass", "pass"]}})
        res = zh.check_flaky(_args())
        self.assertEqual(res["status"], "warn")
        self.assertIn("test_x flipped 2x", res["detail"])
        self.assertNotIn("test_y flipped", res["detail"])

    def test_valid_quarantine_parks_visibly(self):
        self.write("test_app.py", CLEAN)
        self.write_config({
            "history": {"t::x": ["fail", "pass"]},
            "quarantine": [{"test": "t::x",
                            "reason": "clock race in fixture",
                            "owner": "hassan",
                            "issue": "https://example.com/issues/1",
                            "expires": FUTURE}]})
        res = zh.check_flaky(_args())
        self.assertEqual(res["status"], "warn")
        self.assertIn("quarantined until", res["detail"])

    def test_expired_quarantine_fails(self):
        self.write("test_app.py", CLEAN)
        self.write_config({"quarantine": [{
            "test": "t::x", "reason": "clock race in fixture",
            "owner": "hassan",
            "issue": "#1",
            "expires": PAST}]})
        res = zh.check_flaky(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("expired", res["detail"])

    def test_quarantine_without_reason_or_expiry_fails(self):
        self.write("test_app.py", CLEAN)
        self.write_config({"quarantine": [{"test": "t::x"}]})
        res = zh.check_flaky(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("needs a reason", res["detail"])
        self.assertIn("needs an expiry", res["detail"])

    def test_bad_config_fails(self):
        self.write("test_app.py", CLEAN)
        self.write(zh.FLAKY_REL, "{not json")
        res = zh.check_flaky(_args())
        self.assertEqual(res["status"], "fail")
        self.assertIn("does not parse", res["detail"])

    def test_adopt_group_registered_pending(self):
        group = zh._feature_group_by_id("flaky")
        self.assertIsNotNone(group)
        self.assertEqual(group["since"], "2.6.0")
        self.assertFalse(zh._legacy_decisions()["flaky"])
        self.assertFalse(
            zh._template_decisions("stealth")["flaky"])
        self.assertTrue(zh._template_decisions("full")["flaky"])


if __name__ == "__main__":
    unittest.main()
