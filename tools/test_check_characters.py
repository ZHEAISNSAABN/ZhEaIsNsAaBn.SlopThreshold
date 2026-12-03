import pathlib
import tempfile
import unittest

from check_characters import check_file, iter_files, main


class TestCharacters(unittest.TestCase):
    def _file(self, name, content):
        d = tempfile.mkdtemp()
        p = pathlib.Path(d) / name
        p.write_text(content, encoding="utf-8")
        return p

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


if __name__ == "__main__":
    unittest.main()
