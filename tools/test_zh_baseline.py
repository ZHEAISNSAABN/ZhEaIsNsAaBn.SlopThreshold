import json
import os
import pathlib
import sys
import tempfile
import types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh


def _args(**kw):
    base = {"kind": None, "msg_file": None, "hook_files": [],
            "reason": None, "json": False}
    base.update(kw)
    return types.SimpleNamespace(**base)


class BaselineEntriesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.getcwd()
        os.chdir(self.tmp.name)
        pathlib.Path(".slopthreshold").mkdir()

    def tearDown(self):
        os.chdir(self.old)
        self.tmp.cleanup()

    def _write(self, data):
        pathlib.Path(zh.BASELINE_REL).write_text(
            json.dumps(data), encoding="utf-8")

    def test_counts_still_cover(self):
        self._write({"version": 1, "counts": {"chars": 5}})
        self.assertTrue(zh._baseline_covers("chars", 5))
        self.assertFalse(zh._baseline_covers("chars", 6))

    def test_entry_covers_only_its_file_rule(self):
        self._write({"version": 1, "entries": [
            {"check": "chars", "file": "src/a.cs",
             "rule": "ST-FMT-13", "count": 3,
             "reason": "legacy file grandfathered"}]})
        self.assertTrue(zh._baseline_covers(
            "chars", 3, "src/a.cs", "ST-FMT-13"))
        self.assertFalse(zh._baseline_covers(
            "chars", 3, "src/b.cs", "ST-FMT-13"))
        self.assertFalse(zh._baseline_covers(
            "chars", 4, "src/a.cs", "ST-FMT-13"))
        # whole-repo falls back to entry sum
        self.assertTrue(zh._baseline_covers("chars", 3))
        self.assertFalse(zh._baseline_covers("chars", 4))

    def test_entry_growth_needs_reason(self):
        entry = {"check": "chars", "file": "src/a.cs",
                 "rule": "ST-FMT-13", "count": 3}
        problems = zh._baseline_entry_problems([entry], [], {})
        self.assertEqual(len(problems), 1)
        self.assertIn("without a reason", problems[0])
        entry["reason"] = "legacy file grandfathered"
        self.assertEqual(
            zh._baseline_entry_problems([entry], [], {}), [])
        # shrink free even without reason
        grown = dict(entry, count=1)
        del grown["reason"]
        self.assertEqual(zh._baseline_entry_problems(
            [grown], [dict(entry, count=3)], {}), [])

    def test_entry_shape_problems(self):
        bad = [{"check": "chars", "count": 1},
               {"check": "c", "file": "f", "rule": "r",
                "count": -1, "reason": "x y"},
               {"check": "c", "file": "f", "rule": "r",
                "count": 1, "reason": "x y"},
               {"check": "c", "file": "f", "rule": "r",
                "count": 1, "reason": "x y"}]
        problems = zh._baseline_entry_problems(bad, bad, {})
        self.assertEqual(len(problems), 3)

    def test_baseline_add_and_show(self):
        result = zh.check_baseline(_args(
            kind="add", msg_file="chars",
            hook_files=["src/a.cs", "ST-FMT-13", "3"],
            reason="legacy file grandfathered"))
        self.assertEqual(result["status"], "pass")
        data = json.loads(pathlib.Path(
            zh.BASELINE_REL).read_text(encoding="utf-8"))
        self.assertEqual(data["entries"][0]["count"], 3)
        shown = zh.check_baseline(_args())
        self.assertEqual(shown["status"], "pass")
        self.assertIn("src/a.cs", shown["detail"])

    def test_baseline_add_requires_reason(self):
        result = zh.check_baseline(_args(
            kind="add", msg_file="chars",
            hook_files=["src/a.cs", "ST-FMT-13", "3"]))
        self.assertEqual(result["status"], "fail")

    def test_old_format_parses(self):
        counts, _reasons, entries, error = \
            zh._parse_baseline_text('{"counts": {"chars": 2}}')
        self.assertEqual(counts, {"chars": 2})
        self.assertEqual(entries, [])
        self.assertEqual(error, "")


if __name__ == "__main__":
    unittest.main()
