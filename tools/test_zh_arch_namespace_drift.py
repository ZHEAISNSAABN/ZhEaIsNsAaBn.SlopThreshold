import os
import pathlib
import sys
import tempfile
import types as _types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh


def _args():
    return _types.SimpleNamespace(
        staged=False, diff=False, base=None, command="arch")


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


class GlobalUsings(_TmpRepo):
    def test_global_using_reaches_files_without_using(self):
        self.rules([{"from": "App.Domain", "deny": ["App.Infra"]}])
        self.write("src/App/App.csproj",
                   '<Project Sdk="Microsoft.NET.Sdk" />\n')
        self.write("src/App/GlobalUsings.cs",
                   "global using App.Infra.Data;\n")
        self.write("src/App/Service.cs",
                   "namespace App.Domain;\n"
                   "public class Service { Db Db; }\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("src/App/GlobalUsings.cs:1", row["detail"])
        self.assertIn("global using", row["detail"])
        self.assertIn("1 architecture violation(s)", row["detail"])

    def test_global_using_stays_inside_its_project(self):
        self.rules([{"from": "App.Domain", "deny": ["App.Infra"]}])
        self.write("src/One/One.csproj",
                   '<Project Sdk="Microsoft.NET.Sdk" />\n')
        self.write("src/One/GlobalUsings.cs",
                   "global using App.Infra.Data;\n")
        self.write("src/One/Worker.cs",
                   "namespace App.Worker;\npublic class Worker {}\n")
        self.write("src/Two/Two.csproj",
                   '<Project Sdk="Microsoft.NET.Sdk" />\n')
        self.write("src/Two/Service.cs",
                   "namespace App.Domain;\npublic class Service {}\n")
        self.assertEqual(zh.check_arch(_args())["status"], "pass")

    def test_msbuild_using_include_is_a_global_using(self):
        self.rules([{"from": "App.Domain", "deny": ["App.Infra"]}])
        self.write(
            "src/App/App.csproj",
            '<Project Sdk="Microsoft.NET.Sdk">\n'
            "  <ItemGroup>\n"
            '    <Using Include="App.Infra.Data" />\n'
            "  </ItemGroup>\n</Project>\n")
        self.write("src/App/Service.cs",
                   "namespace App.Domain;\npublic class Service {}\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("src/App/App.csproj:3", row["detail"])
        self.assertIn("global using", row["detail"])


    def test_root_project_global_using_covers_subfolders(self):
        self.rules([{"from": "App.Domain", "deny": ["App.Infra"]}])
        self.write("App.csproj",
                   '<Project Sdk="Microsoft.NET.Sdk" />\n')
        self.write("GlobalUsings.cs",
                   "global using App.Infra.Data;\n")
        self.write("src/Service.cs",
                   "namespace App.Domain;\npublic class Service {}\n")
        self.assertEqual(zh.check_arch(_args())["status"], "fail")

    def test_global_using_outside_allow_only_fails_once(self):
        self.rules([{"from": "App.Domain",
                     "allow_only": ["App.Domain", "System"]}])
        self.write("src/App/App.csproj",
                   '<Project Sdk="Microsoft.NET.Sdk" />\n')
        self.write("src/App/GlobalUsings.cs",
                   "global using App.Infra.Data;\n")
        self.write("src/App/Service.cs",
                   "namespace App.Domain;\npublic class Service {}\n")
        self.write("src/App/Other.cs",
                   "namespace App.Domain;\npublic class Other {}\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("outside allow_only", row["detail"])
        self.assertIn("1 architecture violation(s)", row["detail"])


class QualifiedReferences(_TmpRepo):
    def test_fully_qualified_reference_is_an_edge(self):
        self.rules([{"from": "App.Domain", "deny": ["App.Infra"]}])
        self.write("src/Db.cs",
                   "namespace App.Infra.Data;\npublic class Db {}\n")
        self.write("src/Service.cs",
                   "namespace App.Domain;\n"
                   "public class Service {\n"
                   "  App.Infra.Data.Db Db;\n"
                   "}\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("src/Service.cs:3", row["detail"])
        self.assertIn("App.Infra.Data", row["detail"])

    def test_global_qualifier_reference_is_an_edge(self):
        self.rules([{"from": "App.Domain", "deny": ["App.Infra"]}])
        self.write("src/Db.cs",
                   "namespace App.Infra;\npublic class Db {}\n")
        self.write("src/Service.cs",
                   "namespace App.Domain;\n"
                   "public class Service {\n"
                   "  global::App.Infra.Db Db;\n"
                   "}\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("src/Service.cs:3", row["detail"])

    def test_undeclared_dotted_names_are_not_edges(self):
        self.rules([{"from": "App.Domain", "deny": ["Infra"]}])
        self.write("src/Service.cs",
                   "namespace App.Domain;\n"
                   "public class Service {\n"
                   "  string Name = Other.Infra.Thing.Name;\n"
                   "}\n")
        self.assertEqual(zh.check_arch(_args())["status"], "pass")

    def test_qualified_name_in_comment_or_string_not_edge(self):
        self.rules([{"from": "App.Domain", "deny": ["App.Infra"]}])
        self.write("src/Db.cs",
                   "namespace App.Infra;\npublic class Db {}\n")
        self.write("src/Service.cs",
                   "namespace App.Domain;\n"
                   "// App.Infra.Db is mentioned, not used\n"
                   "public class Service {\n"
                   '  string Note = "App.Infra.Db";\n'
                   "}\n")
        self.assertEqual(zh.check_arch(_args())["status"], "pass")


    def test_own_namespace_qualified_reference_passes(self):
        self.rules([{"from": "App.Domain", "deny": ["App.Domain"]}])
        self.write("src/Service.cs",
                   "namespace App.Domain;\n"
                   "public class Service {\n"
                   "  App.Domain.Model Model;\n"
                   "}\n")
        self.assertEqual(zh.check_arch(_args())["status"], "pass")


class FrameworkRoots(_TmpRepo):
    def test_declared_framework_namespace_is_not_internal(self):
        self.rules([{"from": "App.Domain",
                     "deny": ["EntityFrameworkCore"]}])
        self.write("src/Extensions.cs",
                   "namespace Microsoft.EntityFrameworkCore;\n"
                   "public static class Extensions {}\n")
        self.write("src/Service.cs",
                   "namespace App.Domain;\n"
                   "public class Service {\n"
                   "  Microsoft.EntityFrameworkCore.DbContext Db;\n"
                   "}\n")
        self.assertEqual(zh.check_arch(_args())["status"], "pass")

    def test_explicit_framework_using_still_graded(self):
        self.rules([{"from": "App.Domain",
                     "deny": ["Microsoft.EntityFrameworkCore"]}])
        self.write("src/Service.cs",
                   "using Microsoft.EntityFrameworkCore;\n"
                   "namespace App.Domain;\npublic class Service {}\n")
        row = zh.check_arch(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("src/Service.cs:1", row["detail"])


if __name__ == "__main__":
    unittest.main()
