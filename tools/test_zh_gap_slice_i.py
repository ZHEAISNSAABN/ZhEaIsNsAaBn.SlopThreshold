import os
import pathlib
import sys
import tempfile
import types as _types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh


def _args(command="migrations"):
    return _types.SimpleNamespace(
        staged=False, diff=False, base=None, command=command)


def _migration(up_body, down_body=""):
    return (
        "using Microsoft.EntityFrameworkCore.Migrations;\n"
        "public partial class M : Migration\n{\n"
        "    protected override void Up(MigrationBuilder "
        "migrationBuilder)\n    {\n"
        + up_body
        + "\n    }\n"
        "    protected override void Down(MigrationBuilder "
        "migrationBuilder)\n    {\n"
        + down_body
        + "\n    }\n}\n")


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

    def migration(self, up_body, down_body="",
                  name="Data/Migrations/20260101_M.cs"):
        return self.write(name, _migration(up_body, down_body))


class MigrationsOptIn(_TmpRepo):
    def test_no_migrations_skips_with_position(self):
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "skip")
        self.assertIn("no EF Core Migrations", row["detail"])
        self.assertIn("static only", row["detail"])
        self.assertIn("no database connection", row["detail"])
        self.assertIn("expand-contract", row["detail"])

    def test_pr_skips_until_opted_in(self):
        self.migration(
            'migrationBuilder.DropTable(name: "Orders");')
        row = zh.check_migrations(_args(command="pr"))
        self.assertEqual(row["status"], "skip")
        self.assertIn("opt-in, default off", row["detail"])
        self.assertIn("migrations.enabled=true", row["detail"])

    def test_opted_in_pr_grades(self):
        zh.ZH_CONFIG = {"migrations": {"enabled": True}}
        self.migration(
            'migrationBuilder.DropTable(name: "Orders");')
        row = zh.check_migrations(_args(command="pr"))
        self.assertEqual(row["status"], "fail")

    def test_migrations_in_pr_not_check(self):
        self.assertIn("migrations", zh.COMPOSITES["pr"])
        self.assertNotIn("migrations", zh.COMPOSITES["check"])
        self.assertIn("migrations", zh.GRANULAR)

    def test_malformed_config_fails_named(self):
        zh.ZH_CONFIG = {"migrations": {"enable": True}}
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("unknown key(s) enable", row["detail"])

    def test_non_bool_enabled_fails_named(self):
        zh.ZH_CONFIG = {"migrations": {"enabled": "yes"}}
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("must be true or false", row["detail"])


class MigrationsDestructive(_TmpRepo):
    def test_drop_table_fails_file_line(self):
        self.migration(
            'migrationBuilder.DropTable(name: "Orders");')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("20260101_M.cs:6", row["detail"])
        self.assertIn("DropTable drops a table", row["detail"])
        self.assertIn("zh-migration-ack", row["detail"])

    def test_drop_column_and_rename_fail(self):
        self.migration(
            'migrationBuilder.DropColumn(name: "Legacy", '
            'table: "Orders");\n'
            '        migrationBuilder.RenameColumn('
            'name: "Code", table: "Orders", '
            'newName: "OrderCode");')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("2 destructive finding(s)", row["detail"])

    def test_down_drops_are_not_graded(self):
        self.migration(
            'migrationBuilder.CreateTable(name: "Orders", '
            'columns: table => new { Id = table.Column<int>() });',
            'migrationBuilder.DropTable(name: "Orders");')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "pass")

    def test_designer_and_snapshot_not_graded(self):
        self.write(
            "Data/Migrations/20260101_M.Designer.cs",
            _migration(
                'migrationBuilder.DropTable(name: "Orders");'))
        self.write(
            "Data/Migrations/AppDbContextModelSnapshot.cs",
            _migration(
                'migrationBuilder.DropTable(name: "Orders");'))
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "skip")

    def test_op_in_comment_not_graded(self):
        self.migration(
            "// migrationBuilder.DropTable(name: \"Orders\");\n"
            '        migrationBuilder.AddColumn<string>('
            'name: "Note", table: "Orders", nullable: true);')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "pass")

    def test_ack_with_reason_warns_visible(self):
        self.write(
            "Data/Migrations/20260101_M.cs",
            "// zh-migration-ack: Legacy unread since 2.4\n"
            + _migration(
                'migrationBuilder.DropColumn(name: "Legacy", '
                'table: "Orders");'))
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("acknowledged: Legacy unread since 2.4",
                      row["detail"])

    def test_ack_without_reason_fails_named(self):
        self.write(
            "Data/Migrations/20260101_M.cs",
            "// zh-migration-ack:\n"
            + _migration(
                'migrationBuilder.DropColumn(name: "Legacy", '
                'table: "Orders");'))
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("carries no reason", row["detail"])


class MigrationsColumns(_TmpRepo):
    def test_non_nullable_add_without_default_fails(self):
        self.migration(
            'migrationBuilder.AddColumn<int>(name: "Total", '
            'table: "Orders", type: "int", nullable: false);')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("non-nullable without a default",
                      row["detail"])

    def test_non_nullable_add_with_default_passes(self):
        self.migration(
            'migrationBuilder.AddColumn<int>(name: "Total", '
            'table: "Orders", type: "int", nullable: false, '
            'defaultValue: 0);')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "pass")

    def test_nullable_add_passes_multiline(self):
        self.migration(
            'migrationBuilder.AddColumn<string>(\n'
            '            name: "Note",\n'
            '            table: "Orders",\n'
            '            type: "nvarchar(max)",\n'
            '            nullable: true);')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "pass")

    def test_alter_narrowing_max_length_fails(self):
        self.migration(
            'migrationBuilder.AlterColumn<string>('
            'name: "Code", table: "Orders", maxLength: 10, '
            'nullable: true, oldMaxLength: 50);')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("maxLength 50 -> 10", row["detail"])

    def test_alter_narrowing_type_length_fails(self):
        self.migration(
            'migrationBuilder.AlterColumn<string>('
            'name: "Code", table: "Orders", '
            'type: "nvarchar(10)", nullable: true, '
            'oldType: "nvarchar(50)");')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("type length 50 -> 10", row["detail"])

    def test_alter_tightening_nullable_fails(self):
        self.migration(
            'migrationBuilder.AlterColumn<string>('
            'name: "Code", table: "Orders", nullable: false, '
            'oldNullable: true);')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("existing NULLs", row["detail"])

    def test_alter_widening_warns_lock(self):
        self.migration(
            'migrationBuilder.AlterColumn<string>('
            'name: "Code", table: "Orders", maxLength: 100, '
            'nullable: true, oldMaxLength: 50);')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("rewrites/locks", row["detail"])


class MigrationsRisky(_TmpRepo):
    def test_create_index_without_online_warns(self):
        self.migration(
            'migrationBuilder.CreateIndex(name: "IX_Orders_Code", '
            'table: "Orders", column: "Code");')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("ONLINE = ON", row["detail"])
        self.assertIn("CONCURRENTLY", row["detail"])

    def test_raw_sql_warns_unreviewed(self):
        self.migration(
            'migrationBuilder.Sql("UPDATE Orders SET Total = 0 '
            'WHERE Total IS NULL");')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("raw Sql() is unreviewed", row["detail"])

    def test_raw_sql_drop_fails(self):
        self.migration(
            'migrationBuilder.Sql("DROP TABLE LegacyOrders");')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("DROP in raw SQL", row["detail"])

    def test_raw_sql_delete_without_where_fails(self):
        self.migration(
            'migrationBuilder.Sql("DELETE FROM Orders");')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("DELETE without WHERE", row["detail"])

    def test_bulk_data_ops_warn(self):
        self.migration(
            'migrationBuilder.DeleteData(table: "Orders", '
            'keyColumn: "Id", keyValue: 1);\n'
            '        migrationBuilder.UpdateData('
            'table: "Orders", keyColumn: "Id", keyValue: 2, '
            'column: "Total", value: 3);')
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("2 migration warning(s)", row["detail"])

    def test_sql_file_drop_fails_and_index_warns(self):
        self.write("Data/Migrations/fix.sql",
                   "DROP TABLE LegacyOrders;\n"
                   "CREATE INDEX IX ON Orders (Code);\n")
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("fix.sql:1", row["detail"])
        self.assertIn("CREATE INDEX without ONLINE",
                      row["detail"])

    def test_sql_file_online_index_passes(self):
        self.write("Data/Migrations/fix.sql",
                   "CREATE INDEX IX ON Orders (Code) "
                   "WITH (ONLINE = ON);\n")
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "pass")


class MigrationsEnsure(_TmpRepo):
    def test_ensure_created_in_prod_warns(self):
        self.migration(
            'migrationBuilder.AddColumn<string>(name: "Note", '
            'table: "Orders", nullable: true);')
        self.write("src/Program.cs",
                   "db.Database.EnsureCreated();\n")
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "warn")
        self.assertIn("src/Program.cs:1", row["detail"])
        self.assertIn("bypasses migrations", row["detail"])

    def test_ensure_created_in_tests_not_graded(self):
        self.migration(
            'migrationBuilder.AddColumn<string>(name: "Note", '
            'table: "Orders", nullable: true);')
        self.write("tests/App.Tests/Setup.cs",
                   "db.Database.EnsureCreated();\n")
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "pass")

    def test_ensure_deleted_in_prod_fails(self):
        self.write("src/Program.cs",
                   "db.Database.EnsureDeleted();\n")
        row = zh.check_migrations(_args())
        self.assertEqual(row["status"], "fail")
        self.assertIn("drops the whole database", row["detail"])


if __name__ == "__main__":
    unittest.main()
