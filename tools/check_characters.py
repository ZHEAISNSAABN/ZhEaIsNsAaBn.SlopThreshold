#!/usr/bin/env python3
"""Enforce ST-FMT-13/14/15: human characters only.

Code files: printable ASCII plus tab/newline/carriage-return. Any other
codepoint is reported with its Unicode name (smart quotes, dashes, emoji,
homoglyphs, zero-width and bidi controls all fail).

Every text file (documentation included): invisible and control characters
fail - zero-width, BOM, bidi controls, non-breaking space, soft hyphen,
C0/C1 controls other than tab/newline/carriage-return.

Usage: check_characters.py [--allow GLOB ...] [PATH ...]
With no PATH, scans the current directory tree (skipping .git, node_modules,
bin, obj, dist). Exit 1 when anything is flagged.
"""
import argparse
import fnmatch
import pathlib
import sys
import unicodedata

CODE_EXTS = {
    ".cs", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".json",
    ".yml", ".yaml", ".csproj", ".props", ".targets", ".sln", ".css",
    ".scss", ".html", ".xml", ".sh", ".ps1", ".editorconfig", ".toml",
}
TEXT_EXTS = CODE_EXTS | {".md", ".txt", ".rst"}
SKIP_DIRS = {".git", "node_modules", "bin", "obj", "dist", "__pycache__", ".venv", ".venv-tools", "artifacts", "htmlcov"}

INVISIBLE = (
    set(range(0x200B, 0x2010))          # zero-width + directional marks
    | set(range(0x202A, 0x202F))        # bidi embeddings/overrides
    | set(range(0x2060, 0x2065))        # word joiner + invisible operators
    | set(range(0x2066, 0x206A))        # bidi isolates
    | set(range(0xFE00, 0xFE10))        # variation selectors
    | {0xFEFF, 0x00A0, 0x00AD, 0x180E, 0xFFFE, 0xFFFF}
)


def char_problem(ch, strict_ascii):
    cp = ord(ch)
    if cp in (0x09, 0x0A, 0x0D):
        return None
    if cp < 0x20 or cp == 0x7F or 0x80 <= cp <= 0x9F:
        return "control character"
    if cp in INVISIBLE:
        return "invisible or bidi character"
    if strict_ascii and cp > 0x7E:
        return "non-ASCII in code"
    return None


def check_file(path, strict_ascii):
    findings = []
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as exc:
        return [(str(path), 0, 0, f"unreadable as UTF-8: {exc}")]
    for lineno, line in enumerate(text.split("\n"), 1):
        for col, ch in enumerate(line, 1):
            problem = char_problem(ch, strict_ascii)
            if problem:
                name = unicodedata.name(ch, "UNNAMED")
                findings.append((str(path), lineno, col,
                                 f"U+{ord(ch):04X} {name} ({problem})"))
    return findings


def iter_files(roots):
    for root in roots:
        p = pathlib.Path(root)
        if p.is_file():
            yield p
            continue
        for f in sorted(p.rglob("*")):
            if f.is_file() and not (set(f.parts) & SKIP_DIRS):
                yield f


def main(argv=None):
    ap = argparse.ArgumentParser(description="ST-FMT-13/14/15 character check")
    ap.add_argument("paths", nargs="*", default=["."])
    ap.add_argument("--allow", action="append", default=[],
                    help="glob of code files exempt from strict ASCII (ST-FMT-15)")
    args = ap.parse_args(argv)
    findings = []
    checked = 0
    for f in iter_files(args.paths):
        ext = f.suffix.lower()
        if ext not in TEXT_EXTS and f.name != ".editorconfig":
            continue
        checked += 1
        strict = ext in CODE_EXTS and not any(
            fnmatch.fnmatch(str(f), pat) or fnmatch.fnmatch(f.name, pat)
            for pat in args.allow)
        findings.extend(check_file(f, strict))
    for path, line, col, msg in findings:
        print(f"{path}:{line}:{col}: {msg}")
    print(f"checked {checked} file(s), {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
