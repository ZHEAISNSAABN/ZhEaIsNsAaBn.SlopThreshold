import pathlib
import tempfile
import unittest

from check_characters import _read_cli_json_file, check_file, iter_files, main


class TestCharacters(unittest.TestCase):
    def _file(self, name, content):
        d = tempfile.mkdtemp()
        p = pathlib.Path(d) / name
        p.write_text(content, encoding="utf-8")
        return p

    def test_diff_scope_counts_preexisting_not_blocking(self):
        from check_characters import analyze_file
        p = self._file("a.cs", 'var a = \u201cold\u201d;\nvar b = "new";\n')
        scoped = analyze_file(p, "code", only_lines={2})
        self.assertEqual(sum(scoped["buckets"].values()), 0)
        self.assertGreater(scoped["skipped"], 0)
        unscoped = analyze_file(p, "code")
        self.assertGreater(sum(unscoped["buckets"].values()), 0)

    def test_clean_ascii_passes(self):
        p = self._file("a.cs", "public class A { /* plain */ }\n")
        self.assertEqual(check_file(p, True), [])

    def test_smart_quote_fails_in_code(self):
        p = self._file("a.cs", 'var s = \u201chello\u201d;\n')
        self.assertTrue(check_file(p, True))

    def test_zero_width_fails_everywhere(self):
        p = self._file("a.md", "text\u200bmore\n")
        self.assertTrue(check_file(p, False))

    def test_bidi_control_fails(self):
        p = self._file("a.py", "x = 1  # \u202ecomment\n")
        self.assertTrue(check_file(p, True))

    def test_bom_fails(self):
        p = self._file("a.cs", "\ufeffpublic class A {}\n")
        self.assertTrue(check_file(p, True))

    def test_em_dash_allowed_in_markdown(self):
        p = self._file("a.md", "prose \u2014 with a dash\n")
        self.assertEqual(check_file(p, False), [])

    def test_em_dash_fails_in_code(self):
        p = self._file("a.cs", "// comment \u2014 dash\n")
        self.assertTrue(check_file(p, True))

    def test_allow_glob_exempts_code_file(self):
        p = self._file("ar.json", '{"greeting": "\u0645\u0631\u062d\u0628\u0627"}\n')
        self.assertEqual(main(["--allow", "ar.json", str(p)]), 0)

    def test_arabic_letters_warn_not_fail(self):
        # Human-language letters are ST-FMT-15 (DEFAULT): grouped WARN,
        # exit 0; --strict turns the warning into a failure.
        p = self._file("a.cs", 'var s = "\u0645\u0631\u062d\u0628\u0627";\n')
        self.assertEqual(check_file(p, True), [])
        self.assertEqual(main([str(p)]), 0)
        self.assertEqual(main(["--strict", str(p)]), 1)

    def test_declared_language_content_is_info(self):
        p = self._file("a.html", "<p>\u0645\u0631\u062d\u0628\u0627</p>\n")
        self.assertEqual(main(["--language", "ar", str(p)]), 0)
        self.assertEqual(main(["--strict", "--language", "ar", str(p)]), 0)
        self.assertEqual(main(["--strict", str(p)]), 1)

    def test_homoglyph_identifier_fails(self):
        p = self._file("a.cs", "var \u0430dmin = 1;\n")
        self.assertTrue(any("mixed-script" in msg for _, _, _, msg in check_file(p, True)))

    def test_typographic_in_content_warns(self):
        p = self._file("a.html", "<p>hello \u2014 world</p>\n")
        self.assertEqual(main([str(p)]), 0)
        self.assertEqual(main(["--strict", str(p)]), 1)

    def test_angular_cache_dir_is_skipped(self):
        root = pathlib.Path(tempfile.mkdtemp())
        cache = root / ".angular" / "cache" / "x.js"
        cache.parent.mkdir(parents=True)
        cache.write_text("// \u2014\n", encoding="utf-8")
        real = root / "a.cs"
        real.write_text("// ok\n", encoding="utf-8")
        found = [str(f) for f in iter_files([str(root)])]
        self.assertIn(str(real), found)
        self.assertNotIn(str(cache), found)

    def test_gitignored_files_are_not_scanned(self):
        import shutil
        import subprocess
        root = pathlib.Path(tempfile.mkdtemp())
        subprocess.run([shutil.which("git"), "init", "-q"], cwd=root, check=True)
        (root / ".gitignore").write_text("generated/\n", encoding="utf-8")
        gen = root / "generated" / "x.cs"
        gen.parent.mkdir()
        gen.write_text("// \u2014\n", encoding="utf-8")
        real = root / "a.cs"
        real.write_text("// ok\n", encoding="utf-8")
        found = [str(f) for f in iter_files([str(root)])]
        self.assertIn(str(real), found)
        self.assertNotIn(str(gen), found)

    def test_venv_tools_dir_is_skipped(self):
        # The pip model's tools venv lives in the tree; a full-tree scan
        # must not descend into it.
        root = pathlib.Path(tempfile.mkdtemp())
        venv_file = root / ".venv-tools" / "lib" / "x.py"
        venv_file.parent.mkdir(parents=True)
        venv_file.write_text("# \u2014\n", encoding="utf-8")
        real = root / "a.cs"
        real.write_text("// ok\n", encoding="utf-8")
        found = [str(f) for f in iter_files([str(root)])]
        self.assertIn(str(real), found)
        self.assertNotIn(str(venv_file), found)


class ChangedLinesFileTests(unittest.TestCase):
    def test_reads_json_in_temp_dir(self):
        p = pathlib.Path(tempfile.mkdtemp()) / "changed.json"
        p.write_text('{"a.cs": [1]}', encoding="utf-8")
        self.assertEqual(_read_cli_json_file(str(p)), '{"a.cs": [1]}')

    def test_refuses_non_json(self):
        p = pathlib.Path(tempfile.mkdtemp()) / "changed.txt"
        p.write_text("{}", encoding="utf-8")
        with self.assertRaises(SystemExit):
            _read_cli_json_file(str(p))

    def test_refuses_missing_file(self):
        missing = str(pathlib.Path(tempfile.mkdtemp()) / "nope.json")
        with self.assertRaises(SystemExit):
            _read_cli_json_file(missing)

    def test_main_with_changed_lines_file(self):
        d = tempfile.mkdtemp()
        target = pathlib.Path(d) / "a.cs"
        target.write_text('var s = \u201chello\u201d;\n', encoding="utf-8")
        mapping = pathlib.Path(d) / "changed.json"
        mapping.write_text('{"%s": []}' % target, encoding="utf-8")
        self.assertEqual(main([str(target), "--changed-lines-file",
                               str(mapping)]), 0)


if __name__ == "__main__":
    unittest.main()
