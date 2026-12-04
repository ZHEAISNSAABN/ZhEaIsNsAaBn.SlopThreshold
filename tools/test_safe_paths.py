"""Tests for tools/safe_paths.py (unittest: the CI unit-test step has no pytest)."""
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import safe_paths


class TestSafePaths(unittest.TestCase):
    def test_resolve_under_accepts_inside_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            target = root / "sub" / "file.txt"
            self.assertEqual(safe_paths.resolve_under("sub/file.txt", root), target.resolve())
            self.assertEqual(safe_paths.resolve_under(str(target), root), target.resolve())
            self.assertEqual(safe_paths.resolve_under(".", root), root.resolve())

    def test_resolve_under_rejects_escapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            with self.assertRaises(ValueError):
                safe_paths.resolve_under("../outside.txt", root)
            with self.assertRaises(ValueError):
                safe_paths.resolve_under("/etc/passwd", root)
            with self.assertRaises(ValueError):
                safe_paths.resolve_under("sub/../../outside.txt", root)

    def test_read_write_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            written = safe_paths.write_text_under("a/b.txt", root, "hello")
            self.assertEqual(written.read_text(encoding="utf-8"), "hello")
            self.assertEqual(safe_paths.read_text_under("a/b.txt", root), "hello")
            with self.assertRaises(ValueError):
                safe_paths.write_text_under("../evil.txt", root, "x")


if __name__ == "__main__":
    unittest.main()
