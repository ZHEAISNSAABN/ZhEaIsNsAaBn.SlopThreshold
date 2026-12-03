"""Tests for tools/safe_paths.py."""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import safe_paths


def test_resolve_under_accepts_inside_paths(tmp_path):
    target = tmp_path / "sub" / "file.txt"
    assert safe_paths.resolve_under("sub/file.txt", tmp_path) == target.resolve()
    assert safe_paths.resolve_under(str(target), tmp_path) == target.resolve()
    assert safe_paths.resolve_under(".", tmp_path) == tmp_path.resolve()


def test_resolve_under_rejects_escapes(tmp_path):
    with pytest.raises(ValueError):
        safe_paths.resolve_under("../outside.txt", tmp_path)
    with pytest.raises(ValueError):
        safe_paths.resolve_under("/etc/passwd", tmp_path)
    with pytest.raises(ValueError):
        safe_paths.resolve_under("sub/../../outside.txt", tmp_path)


def test_read_write_roundtrip(tmp_path):
    written = safe_paths.write_text_under("a/b.txt", tmp_path, "hello")
    assert written.read_text(encoding="utf-8") == "hello"
    assert safe_paths.read_text_under("a/b.txt", tmp_path) == "hello"
    with pytest.raises(ValueError):
        safe_paths.write_text_under("../evil.txt", tmp_path, "x")
