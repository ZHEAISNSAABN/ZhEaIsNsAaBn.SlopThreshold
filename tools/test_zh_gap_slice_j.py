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

FUTURE = "2999-01-01"
PAST = "2000-01-01"


def _args(command="gate-semantics", base=None):
    return _types.SimpleNamespace(
        staged=False, diff=False, base=base, command=command)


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

    def baseline(self, data):
        self.write(zh.BASELINE_REL, json.dumps(data))

    def entry(self, **overrides):
        entry = {"check": "chars", "file": "src/a.cs",
                 "rule": "ST-FMT-13", "count": 2,
                 "reason": "legacy file grandfathered",
                 "expires": FUTURE}
        entry.update(overrides)
        entry.setdefault(
            "fingerprint", zh._baseline_entry_fingerprint(entry))
        return entry

    def git_commit_zh_json(self, config):
        self.write("zh.json", json.dumps(config))
        env = dict(os.environ, GIT_AUTHOR_NAME="zh test",
                   GIT_AUTHOR_EMAIL="zh@example.invalid",
                   GIT_COMMITTER_NAME="zh test",
                   GIT_COMMITTER_EMAIL="zh@example.invalid")
        for cmd in (["git", "init", "-q"],
                    ["git", "add", "zh.json"],
                    ["git", "commit", "-q", "-m", "base"]):
            subprocess.run(cmd, check=True, env=env,
                           capture_output=True)


class GateSemanticsOptIn(_TmpRepo):
    def test_empty_direct_skips_with_position(self):
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "skip")
        self.assertIn("no inline suppressions", row["detail"])
        self.assertIn("expiry date", row["detail"])
        self.assertIn("ratchet down", row["detail"])

    def test_pr_skips_until_declared(self):
        self.write("a.py", "x = 1  # noqa: E501\n")
        row = zh.check_gate_semantics(_args(command="pr"))
        self.assertEqual(row["status"], "skip")
        self.assertIn("opt-in, default off", row["detail"])
        self.assertIn("gate_semantics", row["detail"])

    def test_declared_block_grades_in_pr(self):
        zh.ZH_CONFIG = {"gate_semantics": {}}
        self.write(
            "a.py",
            "x = 1  # noqa: E501 - generated table stays wide "
            f"zh-expires: {PAST}\n")
        row = zh.check_gate_semantics(_args(command="pr"))
        self.assertEqual(row["status"], "fail")
        self.assertIn("expired", row["detail"])

    def test_enabled_false_skips_in_pr(self):
        zh.ZH_CONFIG = {"gate_semantics": {"enabled": False}}
        self.write("a.py", "x = 1  # noqa: E501\n")
        row = zh.check_gate_semantics(_args(command="pr"))
        self.assertEqual(row["status"], "skip")

    def test_gate_in_pr_not_check(self):
        self.assertIn("gate-semantics", zh.GRANULAR)
        self.assertIn("gate-semantics", zh.COMPOSITES["pr"])
        self.assertNotIn("gate-semantics", zh.COMPOSITES["check"])

    def test_malformed_config_fails_named(self):
        cases = [
            ({"gate_semantics": {"max_warning": 1}},
             "unknown key(s) max_warning"),
            ({"gate_semantics": {"missing": "ignore"}},
             "missing must be"),
            ({"gate_semantics": {"max_warnings": -1}},
             "max_warnings must be a non-negative integer"),
            ({"gate_semantics": {"max_warnings": True}},
             "max_warnings must be a non-negative integer"),
            ({"gate_semantics": {"ceilings": {"chars": "2"}}},
             "ceilings.chars must be a non-negative integer"),
            ({"gate_semantics": {"enabled": "yes"}},
             "enabled must be true or false"),
            ({"gate_semantics": []}, "must be an object"),
        ]
        for config, fragment in cases:
            with self.subTest(fragment=fragment):
                zh.ZH_CONFIG = config
                row = zh.check_gate_semantics(_args())
                self.assertEqual(row["status"], "fail")
                self.assertIn(fragment, row["detail"])


class InlineSuppressions(_TmpRepo):
    def test_reason_and_live_expiry_passes(self):
        self.write(
            "a.py",
            "x = 1  # noqa: E501 - generated table stays wide "
            f"zh-expires: {FUTURE}\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "pass")
        self.assertIn("1 inline suppression(s)", row["detail"])

    def test_missing_expiry_warns_by_default(self):
        self.write(
            "a.py",
            "x = 1  # noqa: E501 - generated table stays wide\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("has no expiry date", row["detail"])
        self.assertIn("a.py:1", row["detail"])

    def test_missing_expiry_fails_when_configured(self):
        zh.ZH_CONFIG = {"gate_semantics": {"missing": "fail"}}
        self.write(
            "a.py",
            "x = 1  # noqa: E501 - generated table stays wide\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("has no expiry date", row["detail"])

    def test_expired_fails_even_when_missing_warns(self):
        self.write(
            "a.py",
            "x = 1  # noqa: E501 - generated table stays wide "
            f"zh-expires: {PAST}\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn(f"expired {PAST}", row["detail"])

    def test_invalid_expiry_fails_named(self):
        self.write(
            "a.py",
            "x = 1  # noqa: E501 - generated table stays wide "
            "zh-expires: next-year\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("is not a YYYY-MM-DD date", row["detail"])

    def test_blanket_fails_outright(self):
        self.write("a.py", f"x = 1  # noqa zh-expires: {FUTURE}\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("blanket # noqa", row["detail"])

    def test_missing_reason_warns_by_default(self):
        self.write("a.py",
                   f"x = 1  # noqa: E501 zh-expires: {FUTURE}\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("without a justification", row["detail"])

    def test_expiry_in_comment_above_passes(self):
        self.write(
            "a.py",
            f"# zh-expires: {FUTURE}\n"
            "# generated table stays wide until the rewrite\n"
            "x = 1  # noqa: E501\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "pass")

    def test_suppression_in_string_not_counted(self):
        self.write("a.py", "DOC = 'write # noqa: E501 here'\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "skip")

    def test_test_fixtures_not_graded(self):
        self.write("tests/test_fixture.py", "x = 1  # noqa\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "skip")

    def test_cs_pragma_and_suppress_message(self):
        self.write(
            "A.cs",
            "#pragma warning disable CS0618 // vendor API is "
            f"frozen zh-expires: {FUTURE}\n"
            '[SuppressMessage("Design", "CA1000", '
            'Justification = "vendor shape is frozen '
            f'zh-expires: {FUTURE}")]\n'
            "class A {}\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "pass")
        self.assertIn("2 inline suppression(s)", row["detail"])

    def test_js_disable_expired_fails(self):
        self.write(
            "a.ts",
            "// eslint-disable-next-line no-console -- CLI "
            f"output zh-expires: {PAST}\n"
            "console.log(1);\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("eslint/stylelint disable suppression "
                      "expired", row["detail"])

    def test_ts_ignore_missing_expiry_warns(self):
        self.write(
            "a.ts",
            "// @ts-ignore vendor types are wrong here\n"
            "foo();\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("@ts-ignore suppression has no expiry",
                      row["detail"])


class BaselineGovernance(_TmpRepo):
    def test_entry_with_reason_expiry_fingerprint_passes(self):
        self.baseline({"version": 1, "entries": [self.entry()]})
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "pass")
        self.assertIn("1 baseline entry", row["detail"])
        self.assertIn("2 recorded warning(s)", row["detail"])

    def test_entry_missing_expiry_warns(self):
        entry = self.entry()
        del entry["expires"]
        self.baseline({"version": 1, "entries": [entry]})
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("entry chars src/a.cs ST-FMT-13 has no "
                      "expiry date", row["detail"])

    def test_entry_expired_fails(self):
        self.baseline({"version": 1,
                       "entries": [self.entry(expires=PAST)]})
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn(f"expired {PAST}", row["detail"])

    def test_entry_missing_reason_warns(self):
        entry = self.entry()
        del entry["reason"]
        self.baseline({"version": 1, "entries": [entry]})
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("has no reason", row["detail"])

    def test_counts_need_reason_and_expiry(self):
        self.baseline({"version": 1, "counts": {"chars": 3}})
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("chars baseline has no reason",
                      row["detail"])
        self.assertIn("chars baseline has no expiry date",
                      row["detail"])

    def test_counts_with_reason_and_expiry_pass(self):
        self.baseline({
            "version": 1, "counts": {"chars": 3},
            "reasons": {"chars": "legacy files grandfathered"},
            "expiries": {"chars": FUTURE}})
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "pass")

    def test_counts_expired_fails(self):
        self.baseline({
            "version": 1, "counts": {"chars": 3},
            "reasons": {"chars": "legacy files grandfathered"},
            "expiries": {"chars": PAST}})
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("chars baseline expired", row["detail"])

    def test_health_pins_need_expiry(self):
        self.baseline({
            "version": 1,
            "health_pins": {"Newtonsoft.Json": "13.0.1"},
            "reasons": {"health": "pins grandfathered at adopt"}})
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("health baseline has no expiry date",
                      row["detail"])

    def test_corrupt_baseline_fails(self):
        self.write(zh.BASELINE_REL, "{not json")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("corrupt baseline", row["detail"])


class FingerprintStability(_TmpRepo):
    def test_moving_code_keeps_fingerprint(self):
        before = zh._baseline_fingerprint(
            "chars", "src/a.cs", "ST-FMT-13",
            "src/a.cs:120 var x = Compute( 1 ); 2026-12-23")
        after = zh._baseline_fingerprint(
            "chars", "src/a.cs", "ST-FMT-13",
            "line 940   var x = Compute( 1 ); 2027-01-05")
        self.assertEqual(after, before)

    def test_volatile_hash_ignored(self):
        before = zh._baseline_fingerprint(
            "chars", "src/a.cs", "ST-FMT-13",
            "build abc1234def5678 failed")
        after = zh._baseline_fingerprint(
            "chars", "src/a.cs", "ST-FMT-13",
            "build 9999aaaabbbbcccc failed")
        self.assertEqual(after, before)

    def test_identity_parts_change_fingerprint(self):
        base = zh._baseline_fingerprint(
            "chars", "src/a.cs", "ST-FMT-13", "var x = 1;")
        self.assertNotEqual(
            zh._baseline_fingerprint(
                "format", "src/a.cs", "ST-FMT-13", "var x = 1;"),
            base)
        self.assertNotEqual(
            zh._baseline_fingerprint(
                "chars", "src/b.cs", "ST-FMT-13", "var x = 1;"),
            base)
        self.assertNotEqual(
            zh._baseline_fingerprint(
                "chars", "src/a.cs", "ST-FMT-14", "var x = 1;"),
            base)
        self.assertNotEqual(
            zh._baseline_fingerprint(
                "chars", "src/a.cs", "ST-FMT-13", "var y = 2;"),
            base)

    def test_windows_path_normalized(self):
        self.assertEqual(
            zh._baseline_fingerprint(
                "chars", "src\\a.cs", "ST-FMT-13"),
            zh._baseline_fingerprint(
                "chars", "./src/a.cs", "ST-FMT-13"))

    def test_stale_fingerprint_fails(self):
        entry = self.entry(fingerprint="sha256:0000000000000000")
        self.baseline({"version": 1, "entries": [entry]})
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("does not match the stable fingerprint",
                      row["detail"])

    def test_context_without_fingerprint_warns_with_stamp(self):
        entry = self.entry(context="var x = Compute(1);")
        del entry["fingerprint"]
        self.baseline({"version": 1, "entries": [entry]})
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("declares context but no fingerprint",
                      row["detail"])
        self.assertIn(zh._baseline_entry_fingerprint(entry),
                      row["detail"])

    def test_duplicate_fingerprint_fails(self):
        first = self.entry()
        second = self.entry(file="src/b.cs",
                            fingerprint=first["fingerprint"])
        self.baseline({"version": 1, "entries": [first, second]})
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("fingerprint duplicates", row["detail"])

    def test_baseline_add_stamps_fingerprint_and_expiry(self):
        args = _types.SimpleNamespace(
            kind="add", msg_file="chars",
            hook_files=["src/a.cs", "ST-FMT-13", "3"],
            reason="legacy file grandfathered", expires=FUTURE)
        row = zh.check_baseline(args)
        self.assertEqual(row["status"], "pass")
        data = json.loads(pathlib.Path(
            zh.BASELINE_REL).read_text(encoding="utf-8"))
        entry = data["entries"][0]
        self.assertEqual(entry["expires"], FUTURE)
        self.assertEqual(
            entry["fingerprint"],
            zh._baseline_fingerprint(
                "chars", "src/a.cs", "ST-FMT-13"))

    def test_baseline_add_rejects_bad_expiry(self):
        args = _types.SimpleNamespace(
            kind="add", msg_file="chars",
            hook_files=["src/a.cs", "ST-FMT-13", "3"],
            reason="legacy file grandfathered",
            expires="next-year")
        row = zh.check_baseline(args)
        self.assertEqual(row["status"], "fail")
        self.assertIn("--expires must be", row["detail"])


class TypeExemptions(_TmpRepo):
    def test_exemption_with_expiry_passes(self):
        self.write(
            zh.TYPE_EXEMPTIONS_REL,
            "legacy.py # vendor stub has no types "
            f"zh-expires: {FUTURE}\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "pass")
        self.assertIn("1 type exemption(s)", row["detail"])

    def test_exemption_missing_expiry_warns(self):
        self.write(zh.TYPE_EXEMPTIONS_REL,
                   "legacy.py # vendor stub has no types\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("exemption legacy.py has no expiry date",
                      row["detail"])

    def test_exemption_expired_fails(self):
        self.write(
            zh.TYPE_EXEMPTIONS_REL,
            "legacy.py # vendor stub has no types "
            f"zh-expires: {PAST}\n")
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("exemption legacy.py expired",
                      row["detail"])


class HoldTheLine(_TmpRepo):
    def setUp(self):
        super().setUp()
        self.baseline({
            "version": 1,
            "counts": {"chars": 3, "format": 2},
            "reasons": {"chars": "legacy files grandfathered",
                        "format": "legacy files grandfathered"},
            "expiries": {"chars": FUTURE, "format": FUTURE}})

    def test_at_ceiling_passes(self):
        zh.ZH_CONFIG = {"gate_semantics": {
            "max_warnings": 5, "ceilings": {"chars": 3}}}
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "pass")

    def test_max_warnings_exceeded_fails(self):
        zh.ZH_CONFIG = {"gate_semantics": {"max_warnings": 4}}
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("5 recorded warning(s)", row["detail"])
        self.assertIn("above gate_semantics.max_warnings "
                      "ceiling 4", row["detail"])

    def test_per_check_ceiling_exceeded_fails(self):
        zh.ZH_CONFIG = {"gate_semantics": {
            "ceilings": {"format": 1}}}
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("format recorded warnings 2 above",
                      row["detail"])

    def test_ceiling_without_debt_holds_at_zero(self):
        zh.ZH_CONFIG = {"gate_semantics": {
            "ceilings": {"complexity": 0}}}
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "pass")

    def test_entry_sums_grade_without_counts(self):
        self.baseline({"version": 1, "entries": [self.entry()]})
        zh.ZH_CONFIG = {"gate_semantics": {
            "max_warnings": 1, "ceilings": {"chars": 2}}}
        row = zh.check_gate_semantics(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("2 recorded warning(s)", row["detail"])
        self.assertNotIn("chars recorded warnings", row["detail"])


class CeilingRatchet(_TmpRepo):
    def setUp(self):
        super().setUp()
        self.baseline({
            "version": 1, "counts": {"chars": 1},
            "reasons": {"chars": "legacy files grandfathered"},
            "expiries": {"chars": FUTURE}})

    def test_raised_ceiling_fails_vs_base(self):
        self.git_commit_zh_json({"gate_semantics": {
            "max_warnings": 5, "ceilings": {"chars": 2}}})
        zh.ZH_CONFIG = {"gate_semantics": {
            "max_warnings": 6, "ceilings": {"chars": 2}}}
        row = zh.check_gate_semantics(_args(base="HEAD"))
        self.assertEqual(row["status"], "fail")
        self.assertIn("ceiling raised 5 -> 6", row["detail"])

    def test_lowered_ceiling_passes_vs_base(self):
        self.git_commit_zh_json({"gate_semantics": {
            "max_warnings": 5, "ceilings": {"chars": 2}}})
        zh.ZH_CONFIG = {"gate_semantics": {
            "max_warnings": 3, "ceilings": {"chars": 1}}}
        row = zh.check_gate_semantics(_args(base="HEAD"))
        self.assertEqual(row["status"], "pass")

    def test_removed_ceiling_fails_vs_base(self):
        self.git_commit_zh_json({"gate_semantics": {
            "ceilings": {"chars": 2}}})
        zh.ZH_CONFIG = {"gate_semantics": {}}
        row = zh.check_gate_semantics(_args(base="HEAD"))
        self.assertEqual(row["status"], "fail")
        self.assertIn("ceiling 2 recorded at HEAD was removed",
                      row["detail"])

    def test_first_ceiling_adoption_is_named(self):
        self.git_commit_zh_json({})
        zh.ZH_CONFIG = {"gate_semantics": {"max_warnings": 5}}
        row = zh.check_gate_semantics(_args(base="HEAD"))
        self.assertEqual(row["status"], "pass")
        self.assertIn("ratchet not determinable", row["detail"])
        self.assertIn("first ceiling adopted", row["detail"])


class ExpiryState(unittest.TestCase):
    def test_expiring_today_still_holds(self):
        today = datetime.date(2026, 12, 23)
        self.assertEqual(zh._expiry_state("2026-12-23", today),
                         ("ok", "2026-12-23"))
        self.assertEqual(zh._expiry_state("2026-12-22", today),
                         ("expired", "2026-12-22"))
        self.assertEqual(zh._expiry_state("", today),
                         ("missing", ""))
        self.assertEqual(zh._expiry_state("soon", today),
                         ("invalid", "soon"))


if __name__ == "__main__":
    unittest.main()
