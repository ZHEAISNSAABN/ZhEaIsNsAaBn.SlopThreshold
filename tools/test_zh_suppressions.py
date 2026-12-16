"""Suppression governance (zh suppressions, ST-GATE-07): new
suppressions name their rules and carry a reason, blanket forms
fail, baseline growth records why, exemptions unify.

Unittest style: the CI tool unit-test step runs unittest without
pytest.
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


def _repo(files):
    root = pathlib.Path(tempfile.mkdtemp())
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _args(**overrides):
    base = {"staged": False, "base": "base-ref"}
    base.update(overrides)
    return types.SimpleNamespace(**base)


def _diff_text(changed):
    """git diff -U0 output marking every line of each file changed."""
    out = []
    for rel, count in changed.items():
        out.append(f"+++ b/{rel}")
        out.append(f"@@ -0,0 +1,{count} @@")
    return "\n".join(out)


def _fake_run(changed=None, base_files=None, tracked=()):
    changed = changed or {}
    base_files = base_files or {}

    def run(cmd, cwd=None):
        if cmd[0] == "git" and "show" in cmd:
            rel = cmd[2].split(":", 1)[1]
            if rel in base_files:
                return 0, base_files[rel]
            return 1, ""
        if cmd[0] == "git" and "diff" in cmd:
            return 0, _diff_text(changed)
        if cmd[0] == "git" and "ls-files" in cmd:
            if "--error-unmatch" in cmd:
                return (0, cmd[-1]) if cmd[-1] in tracked else (1, "")
            return 0, ""
        return 0, ""

    return run


class SuppressionCheckTests(unittest.TestCase):
    def _check(self, root, run=None, **kw):
        old = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, old)
        with mock.patch.object(zh, "run", run or _fake_run()):
            return zh.check_suppressions(_args(**kw))

    def _one_file(self, rel, text):
        root = _repo({rel: text})
        lines = len(text.splitlines())
        return self._check(root, _fake_run({rel: lines}))

    def test_blanket_noqa_fails(self):
        result = self._one_file("a.py", "x = 1  # noqa\n")
        self.assertEqual(result["status"], "fail")
        self.assertIn("blanket # noqa", result["detail"])
        self.assertIn("ST-GATE-07", result["detail"])

    def test_coded_noqa_without_reason_fails(self):
        result = self._one_file("a.py", "x = 1  # noqa: E501\n")
        self.assertEqual(result["status"], "fail")
        self.assertIn("without a justification", result["detail"])

    def test_coded_noqa_reason_above_passes(self):
        text = ("# Vendor payload exceeds the line cap by design\n"
                "x = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'  # noqa: E501\n")
        result = self._one_file("a.py", text)
        self.assertEqual(result["status"], "pass")

    def test_coded_noqa_reason_on_line_passes(self):
        text = "x = 1  # noqa: S314 - local repo XML, not untrusted\n"
        result = self._one_file("a.py", text)
        self.assertEqual(result["status"], "pass")

    def test_one_word_reason_is_not_a_reason(self):
        result = self._one_file("a.py", "x = 1  # noqa: E501 legacy\n")
        self.assertEqual(result["status"], "fail")

    def test_bare_type_ignore_fails_blanket(self):
        result = self._one_file("a.py", "x = f()  # type: ignore\n")
        self.assertEqual(result["status"], "fail")
        self.assertIn("blanket type ignore", result["detail"])

    def test_coded_type_ignore_with_reason_passes(self):
        text = "x = f()  # type: ignore[arg-type] -- stub is wrong\n"
        result = self._one_file("a.py", text)
        self.assertEqual(result["status"], "pass")

    def test_mypy_ignore_errors_blanket_fails(self):
        result = self._one_file(
            "a.py", "# mypy: ignore-errors\nx = 1\n")
        self.assertEqual(result["status"], "fail")
        self.assertIn("ignore-errors", result["detail"])

    def test_suppression_in_string_is_not_flagged(self):
        result = self._one_file(
            "a.py", "DOC = 'write # noqa: E501 with a reason'\n")
        self.assertEqual(result["status"], "pass")

    def test_unchanged_suppression_not_graded(self):
        root = _repo({"a.py": "x = 1  # noqa\ny = 2\n"})
        result = self._check(root, _fake_run({}))
        self.assertEqual(result["status"], "pass")

    def test_pragma_blanket_fails_coded_with_reason_passes(self):
        bad = self._one_file(
            "A.cs", "#pragma warning disable\nclass A {}\n")
        self.assertEqual(bad["status"], "fail")
        good = self._one_file(
            "A.cs",
            "// Generated code still emits the obsolete warning\n"
            "#pragma warning disable CS0618\nclass A {}\n")
        self.assertEqual(good["status"], "pass")

    def test_suppress_message_needs_justification(self):
        bad = self._one_file(
            "A.cs",
            '[SuppressMessage("Design", "CA1000")]\nclass A {}\n')
        self.assertEqual(bad["status"], "fail")
        self.assertIn("Justification", bad["detail"])
        good = self._one_file(
            "A.cs",
            '[SuppressMessage("Design", "CA1000",\n'
            '    Justification = "Static factory is the API")]\n'
            "class A {}\n")
        self.assertEqual(good["status"], "pass")

    def test_eslint_blanket_fails_scoped_with_reason_passes(self):
        bad = self._one_file("a.ts", "// eslint-disable\nconst x = 1;\n")
        self.assertEqual(bad["status"], "fail")
        good = self._one_file(
            "a.ts",
            "// eslint-disable-next-line no-console -- CLI output\n"
            "console.log(x);\n")
        self.assertEqual(good["status"], "pass")

    def test_ts_nocheck_blanket_fails(self):
        result = self._one_file("a.ts", "// @ts-nocheck\nconst x = 1;\n")
        self.assertEqual(result["status"], "fail")
        self.assertIn("@ts-nocheck", result["detail"])

    def test_ts_ignore_needs_reason_expect_error_too(self):
        bad = self._one_file("a.ts", "// @ts-ignore\nfoo();\n")
        self.assertEqual(bad["status"], "fail")
        self.assertIn("@ts-expect-error", bad["detail"])
        good = self._one_file(
            "a.ts",
            "// @ts-expect-error vendor types lag the runtime\n"
            "foo();\n")
        self.assertEqual(good["status"], "pass")

    def test_nosonar_needs_reason(self):
        bad = self._one_file("A.cs", "var x = 1; // NOSONAR\n")
        self.assertEqual(bad["status"], "fail")
        good = self._one_file(
            "A.cs", "var x = 1; // NOSONAR - constant by contract\n")
        self.assertEqual(good["status"], "pass")

    def test_baseline_growth_without_reason_fails(self):
        root = _repo({zh.BASELINE_REL: json.dumps(
            {"version": 1, "counts": {"chars": 9}})})
        run = _fake_run(
            base_files={zh.BASELINE_REL: json.dumps(
                {"version": 1, "counts": {"chars": 3}})},
            tracked=(zh.BASELINE_REL,))
        result = self._check(root, run)
        self.assertEqual(result["status"], "fail")
        self.assertIn("chars baseline grew 3 -> 9", result["detail"])

    def test_baseline_growth_with_reason_passes(self):
        root = _repo({zh.BASELINE_REL: json.dumps(
            {"version": 1, "counts": {"chars": 9},
             "reasons": {"chars": "vendor files imported as-is"}})})
        run = _fake_run(
            base_files={zh.BASELINE_REL: json.dumps(
                {"version": 1, "counts": {"chars": 3}})},
            tracked=(zh.BASELINE_REL,))
        result = self._check(root, run)
        self.assertEqual(result["status"], "pass")

    def test_baseline_shrink_and_old_format_pass(self):
        root = _repo({zh.BASELINE_REL: json.dumps(
            {"version": 1, "counts": {"chars": 1}})})
        run = _fake_run(
            base_files={zh.BASELINE_REL: json.dumps(
                {"version": 1, "counts": {"chars": 3}})},
            tracked=(zh.BASELINE_REL,))
        result = self._check(root, run)
        self.assertEqual(result["status"], "pass")

    def test_local_untracked_baseline_not_graded(self):
        root = _repo({zh.BASELINE_REL: json.dumps(
            {"version": 1, "counts": {"chars": 9}})})
        result = self._check(root, _fake_run())
        self.assertEqual(result["status"], "pass")

    def test_corrupt_tracked_baseline_fails(self):
        root = _repo({zh.BASELINE_REL: "{not json"})
        run = _fake_run(tracked=(zh.BASELINE_REL,))
        result = self._check(root, run)
        self.assertEqual(result["status"], "fail")
        self.assertIn("does not parse", result["detail"])

    def test_exemptions_reason_unified_without_python(self):
        root = _repo({zh.TYPE_EXEMPTIONS_REL: "legacy/\n"})
        with mock.patch.object(zh, "_python_root", return_value=None):
            result = self._check(root, _fake_run())
        self.assertEqual(result["status"], "fail")
        self.assertIn("no reason comment", result["detail"])

    def test_exemptions_not_double_reported_with_python(self):
        root = _repo({zh.TYPE_EXEMPTIONS_REL: "legacy/\n"})
        with mock.patch.object(zh, "_python_root", return_value="."):
            result = self._check(root, _fake_run())
        self.assertEqual(result["status"], "pass")

    def test_registered_in_granular_and_composites(self):
        self.assertIn("suppressions", zh.GRANULAR)
        for composite in ("check", "pr", "release"):
            self.assertIn("suppressions", zh.COMPOSITES[composite])


if __name__ == "__main__":
    unittest.main()
