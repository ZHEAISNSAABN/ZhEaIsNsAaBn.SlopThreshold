"""Gap slice M: config lint pack (zh config-lint).

Unittest style: the CI tool unit-test step runs unittest without
pytest. assertEqual(actual, expected) throughout. PyYAML and
ShellCheck are not CI dependencies, so both seams are mocked:
the built-in checks must grade without them and name the skip.
"""

import os
import pathlib
import sys
import tempfile
import types as _types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh


def _args(command="config-lint", **overrides):
    base = {"staged": False, "diff": False, "base": None,
            "command": command}
    base.update(overrides)
    return _types.SimpleNamespace(**base)


CLEAN_SH = ("#!/usr/bin/env bash\nset -euo pipefail\n"
            "echo \"$HOME\"\n")
CLEAN_YAML = "name: app\nreplicas: 2\n"


class _TmpRepo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.getcwd()
        os.chdir(self._tmp.name)
        self._config = zh.ZH_CONFIG
        zh.ZH_CONFIG = {}
        # Deterministic seams: no PyYAML, no ShellCheck unless
        # a test installs a fake.
        patchers = [
            mock.patch.object(zh, "_config_lint_yaml_module",
                              return_value=None),
            mock.patch.object(zh.shutil, "which",
                              return_value=None),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        zh.ZH_CONFIG = self._config
        os.chdir(self._old)
        self._tmp.cleanup()

    def write(self, name, text):
        path = pathlib.Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            path.write_bytes(text)
        else:
            path.write_text(text, encoding="utf-8")
        return path

    def lint(self, **overrides):
        return zh.check_config_lint(_args(**overrides))


class ConfigOptInTests(_TmpRepo):
    def test_composite_skips_until_declared(self):
        self.write("app.yml", CLEAN_YAML)
        res = self.lint(command="pr")
        self.assertEqual(res["status"], "skip")
        self.assertIn("opt-in, default off", res["detail"])
        self.assertIn("actionlint", res["detail"])
        self.assertIn("zizmor", res["detail"])

    def test_declared_block_grades_in_pr(self):
        zh.ZH_CONFIG = {"config_lint": {"enabled": True}}
        self.write("app.yml", CLEAN_YAML)
        res = self.lint(command="pr")
        self.assertEqual(res["status"], "pass")

    def test_enabled_false_skips_pr_direct_still_runs(self):
        zh.ZH_CONFIG = {"config_lint": {"enabled": False}}
        self.write("app.yml", CLEAN_YAML)
        self.assertEqual(self.lint(command="pr")["status"],
                         "skip")
        self.assertEqual(self.lint()["status"], "pass")

    def test_unknown_key_fails_named(self):
        zh.ZH_CONFIG = {"config_lint": {"enabeld": True}}
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("unknown key(s) enabeld", res["detail"])

    def test_non_bool_enabled_fails(self):
        zh.ZH_CONFIG = {"config_lint": {"enabled": "yes"}}
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("enabled must be", res["detail"])

    def test_allow_must_be_a_list(self):
        zh.ZH_CONFIG = {"config_lint": {"allow": "app.yml"}}
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("allow must be a list", res["detail"])

    def test_no_config_files_skips_with_position(self):
        self.write("README.md", "# hi\n")
        res = self.lint()
        self.assertEqual(res["status"], "skip")
        self.assertIn("position:", res["detail"])

    def test_wiring_granular_and_pr_not_check(self):
        self.assertEqual(zh.GRANULAR["config-lint"],
                         zh.check_config_lint)
        self.assertIn("config-lint", zh.COMPOSITES["pr"])
        self.assertNotIn("config-lint", zh.COMPOSITES["check"])
        self.assertIn("config-lint", zh._DIFF_WHOLE_REPO_CHECKS)

    def test_allow_path_and_kind(self):
        zh.ZH_CONFIG = {"config_lint": {
            "allow": ["run.sh:shell-pipefail"]}}
        self.write("run.sh",
                   "#!/usr/bin/env bash\necho hi\n")
        self.assertEqual(self.lint()["status"], "pass")


class YamlTests(_TmpRepo):
    def test_clean_yaml_passes_and_names_pyyaml_skip(self):
        self.write("app.yml", CLEAN_YAML)
        res = self.lint()
        self.assertEqual(res["status"], "pass")
        self.assertIn("skipped: PyYAML not installed",
                      res["detail"])
        self.assertIn("1 yaml", res["detail"])

    def test_tab_indentation_fails(self):
        self.write("app.yml", "name: app\n\tport: 80\n")
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("app.yml:2 yaml-tab", res["detail"])

    def test_duplicate_key_fails_with_first_line(self):
        self.write("app.yml",
                   "name: app\nport: 80\nname: other\n")
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("yaml-duplicate-key", res["detail"])
        self.assertIn("already defined at line 1",
                      res["detail"])

    def test_nested_and_list_keys_do_not_false_duplicate(self):
        self.write("app.yml",
                   "services:\n"
                   "  web:\n"
                   "    image: nginx\n"
                   "  api:\n"
                   "    image: app\n"
                   "items:\n"
                   "  - name: first\n"
                   "    value: 1\n"
                   "  - name: second\n"
                   "    value: 2\n")
        self.assertEqual(self.lint()["status"], "pass")

    def test_block_scalar_body_is_not_keys(self):
        self.write("app.yml",
                   "script: |\n"
                   "  name: not a key\n"
                   "  name: still not\n"
                   "name: real\n")
        self.assertEqual(self.lint()["status"], "pass")

    def test_merge_key_repeats_are_allowed(self):
        self.write("app.yml",
                   "base: &base\n  x: 1\n"
                   "one:\n  <<: *base\n"
                   "two:\n  <<: *base\n")
        self.assertEqual(self.lint()["status"], "pass")

    def test_pyyaml_syntax_error_fails_named(self):
        class FakeYamlError(Exception):
            problem = "mapping values are not allowed here"
            problem_mark = _types.SimpleNamespace(line=1)

        fake = _types.SimpleNamespace(
            safe_load_all=mock.Mock(
                side_effect=FakeYamlError("boom")))
        with mock.patch.object(zh, "_config_lint_yaml_module",
                               return_value=fake):
            self.write("app.yml", "name: app\n  bad: [unclosed\n")
            res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("app.yml:2 yaml-invalid", res["detail"])
        self.assertNotIn("PyYAML not installed", res["detail"])

    def test_workflow_yaml_cross_references_owners(self):
        self.write(".github/workflows/ci.yml",
                   "name: ci\non: push\n")
        res = self.lint()
        self.assertEqual(res["status"], "pass")
        self.assertIn("actionlint (zh lint, ST-CI-06)",
                      res["detail"])
        self.assertIn("zizmor (zh ci, ST-CI-12)",
                      res["detail"])
        self.assertIn("not rerun", res["detail"])


class JsonTomlXmlTests(_TmpRepo):
    def test_clean_json_toml_xml_pass(self):
        self.write("appsettings.json", '{"Port": 80}\n')
        self.write("pyproject.toml",
                   '[project]\nname = "app"\n')
        self.write("app.csproj",
                   "<Project><PropertyGroup>"
                   "<TargetFramework>net8.0"
                   "</TargetFramework></PropertyGroup>"
                   "</Project>\n")
        res = self.lint()
        self.assertEqual(res["status"], "pass")
        self.assertIn("1 json", res["detail"])
        self.assertIn("1 toml", res["detail"])
        self.assertIn("1 xml", res["detail"])

    def test_invalid_json_fails_at_line(self):
        self.write("appsettings.json", '{\n  "Port": ,\n}\n')
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("json-invalid", res["detail"])

    def test_duplicate_json_key_fails(self):
        self.write("appsettings.json",
                   '{"Port": 80, "Port": 443}\n')
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("json-duplicate-key", res["detail"])
        self.assertIn("'Port'", res["detail"])

    def test_nested_duplicate_json_key_fails(self):
        self.write("appsettings.json",
                   '{"Logging": {"Level": "Info",'
                   ' "Level": "Debug"}}\n')
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("json-duplicate-key", res["detail"])

    def test_tsconfig_jsonc_comments_and_trailing_comma(self):
        self.write("tsconfig.json",
                   '{\n  // compiler options\n'
                   '  "compilerOptions": {"strict": true,},\n'
                   '}\n')
        res = self.lint()
        self.assertEqual(res["status"], "pass")
        self.assertIn("JSONC", res["detail"])

    def test_plain_json_trailing_comma_still_fails(self):
        self.write("appsettings.json", '{"Port": 80,}\n')
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("json-invalid", res["detail"])

    def test_empty_json_fails(self):
        self.write("appsettings.json", "")
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("file is empty", res["detail"])

    def test_invalid_toml_fails(self):
        self.write("pyproject.toml", "[project\nname = \n")
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("toml-invalid", res["detail"])

    def test_duplicate_toml_key_fails(self):
        self.write("pyproject.toml",
                   '[project]\nname = "a"\nname = "b"\n')
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("toml-invalid", res["detail"])

    def test_invalid_xml_fails_at_line(self):
        self.write("app.config",
                   "<configuration>\n  <appSettings>\n"
                   "</configuration>\n")
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("xml-invalid", res["detail"])

    def test_xml_entity_declaration_fails(self):
        self.write("data.xml",
                   '<?xml version="1.0"?>\n'
                   '<!DOCTYPE r [<!ENTITY xxe SYSTEM '
                   '"file:///etc/passwd">]>\n'
                   "<r>&xxe;</r>\n")
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("xml-entity", res["detail"])

    def test_generated_lockfiles_are_not_graded(self):
        self.write("package-lock.json", "{not json")
        self.write("pnpm-lock.yaml", "a:\n\tb: c\n")
        res = self.lint()
        self.assertEqual(res["status"], "skip")

    def test_bom_warns_and_invalid_utf8_fails(self):
        self.write("appsettings.json",
                   b'\xef\xbb\xbf{"Port": 80}\n')
        res = self.lint()
        self.assertEqual(res["status"], "warn")
        self.assertIn("bom", res["detail"])
        self.write("other.json", b'{"Port": "\xff"}\n')
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("encoding", res["detail"])


class ShellTests(_TmpRepo):
    def test_clean_shell_passes_and_names_shellcheck_skip(self):
        self.write("run.sh", CLEAN_SH)
        res = self.lint()
        self.assertEqual(res["status"], "pass")
        self.assertIn("skipped: shellcheck not installed",
                      res["detail"])
        self.assertIn("built-in shell checks ran",
                      res["detail"])

    def test_curl_pipe_sh_fails(self):
        self.write("install.sh",
                   "#!/usr/bin/env bash\nset -euo pipefail\n"
                   "curl -fsSL https://example.com/i.sh | sh\n")
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("install.sh:3 shell-download-exec",
                      res["detail"])
        self.assertIn("ST-CI-04", res["detail"])

    def test_wget_pipe_sudo_bash_and_continuation_fail(self):
        self.write("install.sh",
                   "#!/usr/bin/env bash\nset -euo pipefail\n"
                   "wget -qO- https://example.com/i.sh \\\n"
                   "  | sudo bash\n")
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("shell-download-exec", res["detail"])

    def test_process_substitution_and_eval_fail(self):
        self.write("a.sh", CLEAN_SH
                   + "bash <(curl -fsSL https://example.com)\n")
        self.write("b.sh", CLEAN_SH
                   + 'eval "$(curl -fsSL https://example.com)"\n')
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertEqual(res["detail"].count(
            "shell-download-exec"), 2)

    def test_download_to_file_is_clean(self):
        self.write("install.sh",
                   "#!/usr/bin/env bash\nset -euo pipefail\n"
                   "curl -fsSLO https://example.com/tool.tgz\n"
                   "sha256sum -c tool.tgz.sha256\n")
        self.assertEqual(self.lint()["status"], "pass")

    def test_missing_pipefail_warns_named_components(self):
        self.write("run.sh",
                   "#!/usr/bin/env bash\nset -eu\necho hi\n")
        res = self.lint()
        self.assertEqual(res["status"], "warn")
        self.assertIn("shell-pipefail", res["detail"])
        self.assertIn("missing pipefail", res["detail"])

    def test_separate_set_lines_satisfy_strict_mode(self):
        self.write("run.sh",
                   "#!/usr/bin/env bash\nset -e\nset -u\n"
                   "set -o pipefail\necho hi\n")
        self.assertEqual(self.lint()["status"], "pass")

    def test_posix_sh_needs_no_pipefail(self):
        self.write("run.sh",
                   "#!/bin/sh\nset -eu\necho hi\n")
        self.assertEqual(self.lint()["status"], "pass")

    def test_no_shebang_warns(self):
        self.write("lib.sh", "set -euo pipefail\necho hi\n")
        res = self.lint()
        self.assertEqual(res["status"], "warn")
        self.assertIn("shell-no-shebang", res["detail"])

    def test_unquoted_variable_warns_quoted_does_not(self):
        self.write("run.sh", CLEAN_SH + "rm -rf $TARGET_DIR\n")
        res = self.lint()
        self.assertEqual(res["status"], "warn")
        self.assertIn("shell-unquoted", res["detail"])
        self.assertIn("$TARGET_DIR", res["detail"])

    def test_unquoted_exemptions(self):
        self.write("run.sh",
                   "#!/usr/bin/env bash\nset -euo pipefail\n"
                   "TARGET=$HOME/app\n"
                   "export PATH=$TARGET/bin:$PATH\n"
                   "if [[ -n $TARGET ]]; then echo ok; fi\n"
                   "echo $((COUNT + 1)) '$LITERAL' \"$@\"\n"
                   "cd \"$(dirname \"$0\")\"\n")
        self.assertEqual(self.lint()["status"], "pass")

    def test_heredoc_body_is_not_shell(self):
        self.write("run.sh",
                   "#!/usr/bin/env bash\nset -euo pipefail\n"
                   "cat <<EOF\n"
                   "curl https://example.com | sh\n"
                   "value is $UNQUOTED\n"
                   "EOF\n")
        self.assertEqual(self.lint()["status"], "pass")

    def test_extensionless_hook_with_shebang_is_graded(self):
        self.write(".githooks/pre-commit",
                   "#!/usr/bin/env bash\ncurl https://x | sh\n")
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("shell-download-exec", res["detail"])

    def test_shellcheck_present_replaces_builtin(self):
        self.write("run.sh",
                   "#!/usr/bin/env bash\necho $UNQUOTED\n")
        with mock.patch.object(zh.shutil, "which",
                               return_value="/usr/bin/shellcheck"), \
                mock.patch.object(
                    zh, "run",
                    return_value=(1, "run.sh:2:6: warning: "
                                     "Double quote to prevent "
                                     "globbing [SC2086]")) as run_mock:
            res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("run.sh:2 shellcheck", res["detail"])
        self.assertIn("SC2086", res["detail"])
        self.assertNotIn("shell-unquoted", res["detail"])
        self.assertNotIn("shell-pipefail", res["detail"])
        self.assertIn("shellcheck graded 1 shell file(s)",
                      res["detail"])
        self.assertEqual(run_mock.call_args[0][0][:3],
                         ["shellcheck", "-f", "gcc"])

    def test_shellcheck_clean_passes_but_download_exec_fails(
            self):
        self.write("install.sh",
                   "#!/usr/bin/env bash\n"
                   "curl https://example.com/i.sh | sh\n")
        with mock.patch.object(zh.shutil, "which",
                               return_value="/usr/bin/shellcheck"), \
                mock.patch.object(zh, "run",
                                  return_value=(0, "")):
            res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("shell-download-exec", res["detail"])


class EditorconfigGitattributesTests(_TmpRepo):
    def test_clean_editorconfig_and_gitattributes_pass(self):
        self.write(".editorconfig",
                   "root = true\n\n[*]\n"
                   "indent_style = space\nindent_size = 4\n"
                   "end_of_line = lf\ncharset = utf-8\n"
                   "insert_final_newline = true\n\n"
                   "[*.{cs,fs}]\ndotnet_sort_system_directives"
                   "_first = true\n"
                   "ma0051.maximum_lines_per_method = 50\n")
        self.write(".gitattributes",
                   "* text=auto eol=lf\n"
                   "*.png binary\n"
                   "*.cs diff=csharp\n"
                   "[attr]custom text\n"
                   "*.txt custom\n")
        self.assertEqual(self.lint()["status"], "pass")

    def test_editorconfig_malformed_line_fails(self):
        self.write(".editorconfig", "root = true\n[*]\nindent\n")
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("editorconfig-syntax", res["detail"])

    def test_editorconfig_unknown_key_and_bad_value_warn(self):
        self.write(".editorconfig",
                   "[*]\nindent_stlye = space\n"
                   "end_of_line = unix\n")
        res = self.lint()
        self.assertEqual(res["status"], "warn")
        self.assertIn("editorconfig-unknown-key", res["detail"])
        self.assertIn("editorconfig-value", res["detail"])
        self.assertIn("end_of_line = unix", res["detail"])

    def test_editorconfig_root_and_duplicate_warn(self):
        self.write(".editorconfig",
                   "indent_size = 4\n[*]\nroot = true\n"
                   "indent_size = 2\nindent_size = 4\n")
        res = self.lint()
        self.assertEqual(res["status"], "warn")
        self.assertIn("editorconfig-preamble", res["detail"])
        self.assertIn("editorconfig-root", res["detail"])
        self.assertIn("editorconfig-duplicate", res["detail"])

    def test_gitattributes_unknown_attr_and_bad_eol_warn(self):
        self.write(".gitattributes",
                   "* text=auto eol=unix\n"
                   "*.md linguist-languge=Markdown\n"
                   "*.png binary=yes\n"
                   "orphan-pattern\n")
        res = self.lint()
        self.assertEqual(res["status"], "warn")
        self.assertIn("gitattributes-value", res["detail"])
        self.assertIn("gitattributes-unknown-attr",
                      res["detail"])
        self.assertIn("gitattributes-no-attr", res["detail"])

    def test_gitattributes_duplicate_pattern_warns(self):
        self.write(".gitattributes",
                   "*.txt text\n*.txt eol=crlf\n")
        res = self.lint()
        self.assertEqual(res["status"], "warn")
        self.assertIn("gitattributes-duplicate-pattern",
                      res["detail"])


class MixedSurfaceTests(_TmpRepo):
    def test_fail_outranks_warn_and_counts_named(self):
        self.write("app.yml", "a: 1\na: 2\n")
        self.write("run.sh", "#!/usr/bin/env bash\necho hi\n")
        self.write("appsettings.json", "{}\n")
        res = self.lint()
        self.assertEqual(res["status"], "fail")
        self.assertIn("yaml-duplicate-key", res["detail"])
        self.assertIn("shell-pipefail", res["detail"])
        self.assertIn("graded 1 json, 1 shell, 1 yaml",
                      res["detail"])

    def test_relevance_predicate(self):
        self.assertEqual(zh._config_lint_relevant("a/b.yml"),
                         True)
        self.assertEqual(zh._config_lint_relevant("run.sh"),
                         True)
        self.assertEqual(
            zh._config_lint_relevant(".editorconfig"), True)
        self.assertEqual(zh._config_lint_relevant("zh.json"),
                         True)
        self.assertEqual(zh._config_lint_relevant("README.md"),
                         False)
        self.assertEqual(zh._config_lint_relevant("app.py"),
                         False)


if __name__ == "__main__":
    unittest.main()
