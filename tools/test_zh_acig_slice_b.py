"""ACIG slice B: zh msg outside-repo files + house commit format.
Unittest style (CI runs unittest)."""

import pathlib
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import zh  # noqa: E402


class _Args:
    def __init__(self, msg_file):
        self.msg_file = msg_file


class MsgOutsideRepoTests(unittest.TestCase):
    def test_absolute_temp_message_file_graded(self):
        with tempfile.TemporaryDirectory() as tmp:
            msg = pathlib.Path(tmp) / "COMMIT_EDITMSG"
            msg.write_text("fix(scope): a proper subject line\n",
                           encoding="utf-8")
            res = zh.check_msg(_Args(str(msg)))
        self.assertEqual(res["status"], "pass")


class HouseFormatTests(unittest.TestCase):
    def test_date_prefix_declared(self):
        cfg = {"msg": {"subject_prefix_pattern": r"^\d{8} - "}}
        with mock.patch.object(zh, "ZH_CONFIG", cfg):
            problems = zh._msg_subject_problems(
                "20261229 - fix(tracking): repair the resubmit flow")
        self.assertEqual(problems, [])

    def test_undeclared_house_format_fails_with_hint(self):
        with mock.patch.object(zh, "ZH_CONFIG", {}):
            problems = zh._msg_subject_problems(
                "20261229 - fix(tracking): repair the resubmit flow")
        self.assertEqual(len(problems), 1)
        self.assertIn("subject_prefix_pattern", problems[0])

    def test_full_subject_pattern(self):
        cfg = {"msg": {"subject_pattern": r"^TASK-\d+: .+"}}
        with mock.patch.object(zh, "ZH_CONFIG", cfg):
            problems = zh._msg_subject_problems(
                "TASK-123: repair the resubmit flow properly")
        self.assertEqual(problems, [])

    def test_shape_errors(self):
        self.assertIn("unknown key",
                      zh._msg_shape_error({"nope": "x"}))
        self.assertIn("not a valid regex",
                      zh._msg_shape_error(
                          {"subject_pattern": "([bad"}))
        self.assertEqual(zh._msg_shape_error(
            {"subject_prefix_pattern": r"^\d{8} - "}), "")


if __name__ == "__main__":
    unittest.main()
