"""Gap slice P: consumer feedback 2026-12-24 - chars diff scope
and file arguments, ST-FMT-15 message-file allowlist, and the
zh pr-description AI-attribution check (ST-GIT-10).

Unittest style: the CI tool unit-test step runs unittest
without pytest. assertEqual(actual, expected) throughout.
"""

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import check_characters
import zh

_GIT = shutil.which("git") or "git"
ARABIC = "\u0633\u0644\u0627\u0645"  # Arabic word, escaped on purpose
SMART_QUOTE = "\u201c"


def _args(**kw):
    base = {"command": "chars", "kind": None, "msg_file": None,
            "hook_files": [], "staged": False, "diff": False}
    base.update(kw)
    return types.SimpleNamespace(**base)


class CharsFileArgsTests(unittest.TestCase):
    def test_named_files_are_the_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = pathlib.Path(tmp) / "good.cs"
            bad = pathlib.Path(tmp) / "bad.cs"
            good.write_text("class A {}\n", encoding="utf-8")
            bad.write_text(f"class B {{ string s = {SMART_QUOTE}x"
                           f"{SMART_QUOTE}; }}\n", encoding="utf-8")
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                res = zh.check_chars(_args(kind="good.cs"))
                self.assertEqual(res["status"], "pass")
                res = zh.check_chars(_args(kind="good.cs",
                                           msg_file="bad.cs"))
                self.assertEqual(res["status"], "fail")
                res = zh.check_chars(_args(kind="missing.cs"))
                self.assertEqual(res["status"], "fail")
                self.assertIn("missing.cs", res["detail"])
            finally:
                os.chdir(cwd)


class CharsDiffScopeTests(unittest.TestCase):
    def _repo(self, tmp):
        def git(*argv):
            subprocess.run([_GIT, *argv], cwd=tmp, check=True,
                           capture_output=True)
        git("init", "-q")
        git("config", "user.email", "t@example.com")
        git("config", "user.name", "t")
        legacy = pathlib.Path(tmp) / "legacy.cs"
        legacy.write_bytes(b"\xef\xbb\xbfclass Legacy {}\n")
        clean = pathlib.Path(tmp) / "clean.cs"
        clean.write_text("class Clean {}\n", encoding="utf-8")
        git("add", ".")
        git("commit", "-qm", "init")
        return clean

    def test_diff_ignores_untouched_bom_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            clean = self._repo(tmp)
            clean.write_text("class Clean { int x; }\n",
                             encoding="utf-8")
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                res = zh.check_chars(_args(command="check", diff=True))
                self.assertEqual(res["status"], "pass")
            finally:
                os.chdir(cwd)

    def test_diff_with_no_changes_skips_not_repo_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._repo(tmp)
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                res = zh.check_chars(_args(command="check", diff=True))
                self.assertEqual(res["status"], "skip")
                self.assertIn("no changed files", res["detail"])
            finally:
                os.chdir(cwd)

    def test_changed_lines_lookup_matches_absolute_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            target = root / "a.cs"
            target.write_text("class A {}\n", encoding="utf-8")
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                only = check_characters._changed_only(
                    {"a.cs": {1}}, target.resolve())
                self.assertEqual(only, {1})
                only = check_characters._changed_only(
                    {"other.cs": {1}}, target.resolve())
                self.assertEqual(only, set())
            finally:
                os.chdir(cwd)


class MessageFileTests(unittest.TestCase):
    def test_language_info_but_typographic_still_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            msg = pathlib.Path(tmp) / "Messages.cs"
            msg.write_text(f'class M {{ string s = "{ARABIC}"; }}\n',
                           encoding="utf-8")
            analysis = check_characters.analyze_file(
                msg, "code", message_file=True)
            self.assertEqual(analysis["language_warn"], {})
            self.assertEqual(analysis["errors"], [])
            msg.write_text(
                f'class M {{ string s = "{ARABIC} {SMART_QUOTE}"; }}\n',
                encoding="utf-8")
            analysis = check_characters.analyze_file(
                msg, "code", message_file=True)
            self.assertEqual(len(analysis["errors"]), 1)

    def test_message_args_from_config(self):
        with mock.patch.dict(zh.ZH_CONFIG,
                             {"message_files": ["**/Messages*.cs"]}):
            self.assertEqual(zh._chars_message_args(),
                             ["--message-file", "**/Messages*.cs"])

    def test_config_shape_rejects_bad_message_files(self):
        error = zh._zh_config_shape_error({"message_files": "x"})
        self.assertIn("message_files", error)
        error = zh._zh_config_shape_error({"pr_attribution": "x"})
        self.assertIn("pr_attribution", error)


class PrDescriptionTests(unittest.TestCase):
    def _body_file(self, tmp, text):
        path = pathlib.Path(tmp) / "body.md"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_footer_warns_by_default_blocks_when_configured(self):
        with tempfile.TemporaryDirectory() as tmp:
            body = self._body_file(
                tmp, "Summary.\n\n\U0001F916 Generated with Claude Code\n")
            args = _args(command="pr-description", kind=body)
            with mock.patch.dict(zh.ZH_CONFIG, {}, clear=True):
                res = zh.check_pr_description(args)
                self.assertEqual(res["status"], "warn")
                self.assertIn("ST-GIT-10", res["detail"])
            with mock.patch.dict(zh.ZH_CONFIG,
                                 {"pr_attribution": "block"}):
                res = zh.check_pr_description(args)
                self.assertEqual(res["status"], "fail")
            with mock.patch.dict(zh.ZH_CONFIG,
                                 {"pr_attribution": "allow"}):
                res = zh.check_pr_description(args)
                self.assertEqual(res["status"], "pass")

    def test_coauthor_trailer_and_clean_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            body = self._body_file(
                tmp, "Summary.\n\nCo-Authored-By: Claude "
                     "<noreply@example.com>\n")
            args = _args(command="pr-description", kind=body)
            with mock.patch.dict(zh.ZH_CONFIG,
                                 {"pr_attribution": "block"}):
                self.assertEqual(
                    zh.check_pr_description(args)["status"], "fail")
            body = self._body_file(tmp, "Summary and test evidence.\n")
            args = _args(command="pr-description", kind=body)
            self.assertEqual(
                zh.check_pr_description(args)["status"], "pass")

    def test_event_payload_and_missing_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            event = pathlib.Path(tmp) / "event.json"
            event.write_text(json.dumps(
                {"pull_request": {"body": "Generated with Copilot"}}),
                encoding="utf-8")
            args = _args(command="pr-description")
            with mock.patch.dict(os.environ,
                                 {"GITHUB_EVENT_PATH": str(event)}), \
                    mock.patch.dict(zh.ZH_CONFIG,
                                    {"pr_attribution": "block"}):
                self.assertEqual(
                    zh.check_pr_description(args)["status"], "fail")
            with mock.patch.dict(os.environ, {}, clear=True):
                res = zh.check_pr_description(args)
                self.assertEqual(res["status"], "skip")
                self.assertIn("no PR body source", res["detail"])

    def test_registered_in_pr_composite_only(self):
        self.assertIn("pr-description", zh.GRANULAR)
        self.assertIn("pr-description", zh.COMPOSITES["pr"])
        self.assertNotIn("pr-description", zh.COMPOSITES["check"])


if __name__ == "__main__":
    unittest.main()
