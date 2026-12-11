import pathlib
import tempfile
import unittest

from check_characters import (
    _read_cli_json_file,
    analyze_file,
    check_file,
    iter_files,
    main,
)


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


class FinalNewlineTests(unittest.TestCase):
    def _analyze(self, name, content, only_lines=None):
        p = pathlib.Path(tempfile.mkdtemp()) / name
        p.write_bytes(content)
        return analyze_file(p, "code", only_lines=only_lines)

    def test_missing_final_newline_is_an_error(self):
        result = self._analyze("a.json", b'{"a": 1}')
        self.assertEqual(len(result["errors"]), 1)
        self.assertIn("ST-FMT-16", result["errors"][0][3])

    def test_final_newline_passes(self):
        result = self._analyze("a.json", b'{"a": 1}\n')
        self.assertEqual(result["errors"], [])

    def test_empty_file_passes(self):
        result = self._analyze("a.json", b"")
        self.assertEqual(result["errors"], [])

    def test_generated_lock_file_is_exempt(self):
        result = self._analyze("packages.lock.json", b'{"a": 1}')
        self.assertEqual(result["errors"], [])

    def test_diff_scope_skips_unchanged_last_line(self):
        result = self._analyze("a.cs", b"var a = 1;\nvar b = 2;",
                               only_lines={1})
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["skipped"], 1)

    def test_diff_scope_flags_changed_last_line(self):
        result = self._analyze("a.cs", b"var a = 1;\nvar b = 2;",
                               only_lines={2})
        self.assertEqual(len(result["errors"]), 1)

    def test_bucket_counts_for_summary(self):
        result = self._analyze("a.json", b'{"a": 1}')
        self.assertEqual(result["buckets"]["final_newline"], 1)

    def test_extensionless_text_file_checked(self):
        from check_characters import final_newline_analysis, looks_like_text
        p = pathlib.Path(tempfile.mkdtemp()) / "Dockerfile"
        p.write_bytes(b"FROM scratch")
        self.assertTrue(looks_like_text(p))
        result = final_newline_analysis(p)
        self.assertEqual(result["buckets"]["final_newline"], 1)

    def test_binary_file_not_text(self):
        from check_characters import looks_like_text
        p = pathlib.Path(tempfile.mkdtemp()) / "blob.bin"
        p.write_bytes(b"\x89PNG\0\0\0")
        self.assertFalse(looks_like_text(p))

    def test_main_flags_extensionless_file(self):
        d = tempfile.mkdtemp()
        target = pathlib.Path(d) / ".gitignore"
        target.write_bytes(b"bin/")
        self.assertEqual(main([d]), 1)


class GitWhitespaceTests(unittest.TestCase):
    def _analyze(self, name, content, kind="code", only_lines=None):
        p = pathlib.Path(tempfile.mkdtemp()) / name
        p.write_bytes(content)
        return analyze_file(p, kind, only_lines=only_lines)

    def test_crlf_is_an_error(self):
        result = self._analyze("a.cs", b"var a = 1;\r\nvar b = 2;\r\n")
        self.assertEqual(result["buckets"]["crlf"], 2)
        self.assertTrue(any("ST-FMT-16" in e[3] for e in result["errors"]))

    def test_lone_cr_is_an_error(self):
        result = self._analyze("a.cs", b"var a = 1;\rvar b = 2;\n")
        self.assertEqual(result["buckets"]["crlf"], 1)

    def test_lf_passes(self):
        result = self._analyze("a.cs", b"var a = 1;\nvar b = 2;\n")
        self.assertEqual(result["errors"], [])

    def test_crlf_diff_scope_skips_unchanged(self):
        result = self._analyze("a.cs", b"var a = 1;\r\nvar b = 2;\n",
                               only_lines={2})
        self.assertEqual(result["buckets"]["crlf"], 0)
        self.assertGreaterEqual(result["skipped"], 1)

    def test_trailing_whitespace_code_is_an_error(self):
        result = self._analyze("a.cs", b"var a = 1;  \n")
        self.assertEqual(result["buckets"]["trailing_ws"], 1)
        self.assertTrue(any("ST-FMT-17" in e[3] for e in result["errors"]))

    def test_trailing_whitespace_content_warns(self):
        result = self._analyze("a.md", b"hello  \n", kind="content")
        self.assertEqual(result["buckets"]["trailing_ws_content"], 1)
        self.assertEqual(result["errors"], [])

    def test_space_before_tab_is_an_error(self):
        result = self._analyze("a.cs", b" \tvar a = 1;\n")
        self.assertEqual(result["buckets"]["space_before_tab"], 1)

    def test_blank_lines_at_eof_are_an_error(self):
        result = self._analyze("a.cs", b"var a = 1;\n\n\n")
        self.assertEqual(result["buckets"]["blank_at_eof"], 1)
        self.assertTrue(any("ST-FMT-16" in e[3] for e in result["errors"]))

    def test_single_final_newline_is_not_blank_at_eof(self):
        result = self._analyze("a.cs", b"var a = 1;\n")
        self.assertEqual(result["buckets"]["blank_at_eof"], 0)

    def test_conflict_markers_are_an_error(self):
        result = self._analyze(
            "a.cs", b"<<<<<<< HEAD\nvar a = 1;\n=======\nvar a = 2;\n"
                    b">>>>>>> branch\n")
        self.assertEqual(result["buckets"]["conflict_marker"], 3)
        self.assertTrue(any("ST-FMT-18" in e[3] for e in result["errors"]))

    def test_setext_heading_is_not_a_conflict_marker(self):
        result = self._analyze("a.md", b"Title\n=======\n\ntext\n",
                               kind="content")
        self.assertEqual(result["buckets"]["conflict_marker"], 0)

    def test_light_path_checks_crlf_and_conflicts(self):
        from check_characters import final_newline_analysis
        p = pathlib.Path(tempfile.mkdtemp()) / "Dockerfile"
        p.write_bytes(b"FROM scratch\r\n<<<<<<< HEAD\n")
        result = final_newline_analysis(p)
        self.assertEqual(result["buckets"]["crlf"], 1)
        self.assertEqual(result["buckets"]["conflict_marker"], 1)
        self.assertEqual(result["buckets"]["trailing_ws"], 0)


if __name__ == "__main__":
    unittest.main()
