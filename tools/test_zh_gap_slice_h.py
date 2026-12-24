import os
import pathlib
import sys
import tempfile
import types as _types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh


def _args(command="arch"):
    return _types.SimpleNamespace(
        staged=False, diff=False, base=None, command=command)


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

    def rules(self, rules):
        zh.ZH_CONFIG = {"architecture": {"rules": rules}}


class ArchOptIn(_TmpRepo):
    def test_no_rules_skips_with_position(self):
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "skip")
        self.assertIn("no architecture rules declared", row["detail"])
        self.assertIn("ArchUnitNET", row["detail"])
        self.assertIn("import-linter", row["detail"])
        self.assertIn("dependency-cruiser", row["detail"])
        self.assertIn("no architecture engine", row["detail"])

    def test_empty_rules_list_skips(self):
        self.rules([])
        self.assertEqual(zh.check_arch(_args())["status"], "skip")

    def test_rules_without_sources_skips_named(self):
        self.rules([{"from": "domain", "deny": ["infra"]}])
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "skip")
        self.assertIn("no Python/C#/TS/JS sources", row["detail"])

    def test_arch_in_pr_not_check(self):
        self.assertIn("arch", zh.COMPOSITES["pr"])
        self.assertNotIn("arch", zh.COMPOSITES["check"])
        self.assertIn("arch", zh.GRANULAR)


class ArchInvalidConfig(_TmpRepo):
    def test_architecture_not_object_fails_named(self):
        zh.ZH_CONFIG = {"architecture": ["domain"]}
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("architecture must be an object", row["detail"])

    def test_unknown_architecture_key_fails_named(self):
        zh.ZH_CONFIG = {"architecture": {"rulez": []}}
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("unknown key(s) rulez", row["detail"])

    def test_rules_not_list_fails_named(self):
        zh.ZH_CONFIG = {"architecture": {"rules": {"from": "x"}}}
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("architecture.rules must be a list",
                      row["detail"])

    def test_rule_missing_from_fails_named(self):
        self.rules([{"deny": ["infra"]}])
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("rules[0].from", row["detail"])

    def test_rule_without_deny_or_allow_only_fails_named(self):
        self.rules([{"from": "domain"}])
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("must declare deny and/or allow_only",
                      row["detail"])

    def test_empty_deny_fails_named(self):
        self.rules([{"from": "domain", "deny": []}])
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("rules[0].deny must be a non-empty list",
                      row["detail"])

    def test_non_string_allow_only_fails_named(self):
        self.rules([{"from": "domain", "allow_only": [3]}])
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("rules[0].allow_only", row["detail"])

    def test_unknown_rule_key_typo_fails_named(self):
        self.rules([{"from": "domain", "denny": ["infra"]}])
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("unknown key(s) denny", row["detail"])


class ArchPython(_TmpRepo):
    def test_deny_violation_fails_file_line(self):
        self.rules([{"from": "domain", "deny": ["infra"]}])
        self.write("src/domain/service.py",
                   "import os\nfrom app.infra import db\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("src/domain/service.py:2", row["detail"])
        self.assertIn("deny 'infra'", row["detail"])

    def test_clean_imports_pass(self):
        self.rules([{"from": "domain", "deny": ["infra"]}])
        self.write("src/domain/service.py",
                   "import os\nfrom app.domain import model\n")
        self.write("src/infra/db.py", "import sqlite3\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "pass")
        self.assertIn("1 rule(s), 2 file(s)", row["detail"])

    def test_relative_import_resolves_against_package(self):
        self.rules([{"from": "src/domain", "deny": ["src/infra"]}])
        self.write("src/domain/service.py",
                   "from ..infra import db\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("src/domain/service.py:1", row["detail"])

    def test_segment_match_not_substring(self):
        self.rules([{"from": "domain", "deny": ["infra"]}])
        self.write("src/domainx/service.py",
                   "from app.infra import db\n")
        self.write("src/domain/other.py",
                   "from app.infrastructure import db\n")
        self.assertEqual(zh.check_arch(_args())["status"], "pass")

    def test_allow_only_flags_unlisted_and_allows_self(self):
        self.rules([{"from": "domain",
                     "allow_only": ["app.domain", "os"]}])
        self.write("src/domain/service.py",
                   "import os\n"
                   "from app.domain import model\n"
                   "from app.infra import db\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("service.py:3", row["detail"])
        self.assertIn("outside allow_only", row["detail"])
        self.assertNotIn("service.py:1", row["detail"])
        self.assertNotIn("service.py:2", row["detail"])

    def test_deny_and_allow_only_both_enforced(self):
        self.rules([{"from": "domain", "deny": ["infra"],
                     "allow_only": ["app"]}])
        self.write("src/domain/service.py",
                   "from app.infra import db\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("deny 'infra'", row["detail"])

    def test_unparseable_python_fails_named(self):
        self.rules([{"from": "domain", "deny": ["infra"]}])
        self.write("src/domain/broken.py", "def broken(:\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("does not parse", row["detail"])


class ArchCSharp(_TmpRepo):
    def test_using_violation_fails_file_line(self):
        self.rules([{"from": "App.Domain", "deny": ["App.Infra"]}])
        self.write("src/Service.cs",
                   "using System;\nusing App.Infra.Data;\n\n"
                   "namespace App.Domain;\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("src/Service.cs:2", row["detail"])

    def test_namespace_prefix_from_and_alias_using(self):
        self.rules([{"from": "App.Domain",
                     "deny": ["App.Infra"]}])
        self.write("elsewhere/Service.cs",
                   "global using Db = App.Infra.Db;\n"
                   "namespace App.Domain.Services\n{\n}\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("elsewhere/Service.cs:1", row["detail"])

    def test_project_reference_violation(self):
        self.rules([{"from": "Domain", "deny": ["Infra"]}])
        self.write(
            "src/Domain/Domain.csproj",
            '<Project Sdk="Microsoft.NET.Sdk">\n'
            "  <ItemGroup>\n"
            '    <ProjectReference '
            'Include="..\\Infra\\Infra.csproj" />\n'
            "  </ItemGroup>\n</Project>\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("src/Domain/Domain.csproj:3", row["detail"])


class ArchTypeScript(_TmpRepo):
    def test_relative_import_resolved_and_denied(self):
        self.rules([{"from": "src/domain", "deny": ["src/infra"]}])
        self.write("src/domain/service.ts",
                   "import { db } from '../infra/db';\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("src/domain/service.ts:1", row["detail"])

    def test_bare_require_and_dynamic_import(self):
        self.rules([{"from": "domain", "deny": ["infra"]}])
        self.write("src/domain/a.js",
                   "const x = require('infra/db');\n")
        self.write("src/domain/b.ts",
                   "const y = await import('../infra/db');\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("2 architecture violation(s)", row["detail"])

    def test_export_from_and_side_effect_import(self):
        self.rules([{"from": "domain", "deny": ["infra"]}])
        self.write("src/domain/a.ts",
                   "export { db } from '../infra/db';\n"
                   "import '../infra/setup';\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("2 architecture violation(s)", row["detail"])


if __name__ == "__main__":
    unittest.main()
