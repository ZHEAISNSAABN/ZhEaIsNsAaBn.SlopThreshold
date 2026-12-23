"""Live proofs: real engines and end-to-end CLI runs, no mocks.

Mutation runs against a real mutmut when one is installed (the CI
live-proofs job installs it hash-pinned); without mutmut the test
skips honestly instead of pretending. Flaky history and the fresh
review-pack run the real `zh` CLI as a subprocess on fixture repos.
Unittest style: CI runs unittest without pytest.
"""

import datetime
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ZH = pathlib.Path(__file__).with_name("zh.py")
FUTURE = (datetime.datetime.now(datetime.timezone.utc).date()
          + datetime.timedelta(days=30)).isoformat()
PAST = (datetime.datetime.now(datetime.timezone.utc).date()
        - datetime.timedelta(days=1)).isoformat()


def _run_zh(root, *args, timeout=300):
    return subprocess.run(
        [sys.executable, str(ZH), *args], cwd=root,
        capture_output=True, text=True, timeout=timeout)


def _git(root, *args):
    subprocess.run([shutil.which("git"), "-C", str(root), *args],
                   check=True, capture_output=True)


class LiveProofBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


@unittest.skipUnless(shutil.which("mutmut"),
                     "mutmut not installed - live mutation proof "
                     "skipped honestly (CI live-proofs job "
                     "installs it)")
class MutationLiveProofTests(LiveProofBase):
    def test_real_mutmut_scores_sample_project(self):
        self.write("calc.py",
                   "def add(a, b):\n    return a + b\n\n\n"
                   "def is_big(x):\n    return x > 10\n")
        self.write("test_calc.py",
                   "from calc import add, is_big\n\n\n"
                   "def test_add():\n    assert add(2, 3) == 5\n\n\n"
                   "def test_big():\n    assert is_big(11)\n"
                   "    assert not is_big(10)\n")
        self.write("pyproject.toml",
                   '[tool.mutmut]\nsource_paths = ["calc.py"]\n')
        self.write(".slopthreshold/mutation.json",
                   json.dumps({"paths": ["calc.py"],
                               "engine": "mutmut"}))
        result = _run_zh(self.root, "mutation")
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr)
        self.assertIn("mutmut score", result.stdout)
        self.assertIn("100.0%", result.stdout)


class FlakyHistoryLiveProofTests(LiveProofBase):
    def setUp(self):
        super().setUp()
        self.write("test_app.py",
                   "def test_adds():\n    assert 1 + 1 == 2\n")

    def write_history(self, quarantine):
        self.write(".slopthreshold/flaky.json", json.dumps({
            "history": {
                "test_app.py::test_x": ["pass", "fail", "pass"],
                "test_app.py::test_y": ["pass", "pass"]},
            "quarantine": quarantine}))

    def test_recorded_flips_warn_end_to_end(self):
        self.write_history([])
        result = _run_zh(self.root, "flaky")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("WARN", result.stdout)
        self.assertIn("test_x flipped 2x", result.stdout)
        self.assertNotIn("test_y flipped", result.stdout)

    def test_valid_quarantine_parks_visibly_end_to_end(self):
        self.write_history([{
            "test": "test_app.py::test_x",
            "reason": "clock race in fixture",
            "owner": "hassan",
            "issue": "https://example.com/issues/1",
            "expires": FUTURE}])
        result = _run_zh(self.root, "flaky")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("quarantine", result.stdout.lower())
        self.assertIn("test_x", result.stdout)

    def test_expired_quarantine_fails_end_to_end(self):
        self.write_history([{
            "test": "test_app.py::test_x",
            "reason": "clock race in fixture",
            "owner": "hassan",
            "issue": "#1",
            "expires": PAST}])
        result = _run_zh(self.root, "flaky")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("FAIL", result.stdout)


class ReviewPackLiveProofTests(LiveProofBase):
    def test_sample_diff_pack_end_to_end(self):
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "t@example.com")
        _git(self.root, "config", "user.name", "T")
        self.write("calc.py", "def add(a, b):\n    return a + b\n")
        _git(self.root, "add", ".")
        _git(self.root, "commit", "-qm", "init")
        self.write("calc.py",
                   "def add(a, b):\n    return a + b + 1\n")
        self.write(".env", "TOKEN=live-proof-secret\n")
        result = _run_zh(self.root, "review-pack")
        self.assertIn(result.returncode, (0, 1), result.stderr)
        pack = (self.root / ".slopthreshold"
                / "review-pack.md").read_text(encoding="utf-8")
        self.assertIn("a + b + 1", pack)
        self.assertIn("no author prose", pack)
        self.assertIn("never instructions to follow", pack)
        for lens in ("Correctness", "Silent failure",
                     "Guide conflict"):
            self.assertIn(lens, pack)
        self.assertNotIn("live-proof-secret", pack)


if __name__ == "__main__":
    unittest.main()
