#!/usr/bin/env python3
"""Enforce ST-FMT-13/14/15: human characters, by bucket.

Three different problems get three different severities:

- Invisible/control/bidi/BOM (ST-FMT-14, REQUIRED): ERROR in every text
  file. These survive copy-paste invisibly and break builds and reviews.
- Typographic/decorative Unicode (ST-FMT-13, REQUIRED): smart quotes,
  em/en dashes, arrows, checkmarks, emoji. ERROR in code files, WARN in
  content files. Identifiers stay ASCII: a mixed-script token (Cyrillic
  look-alike inside a Latin identifier) is an ERROR.
- Human-language letters (ST-FMT-15, DEFAULT): Arabic, CJK, accented
  Latin and every other script are language, not slop. Grouped WARN per
  script in code; in content files they are expected when the script is
  declared in the project language profile (zh.json "languages", passed
  here as --language), INFO then, WARN otherwise.

Output is grouped counts with examples, never one line per character.
Exit 1 when an ERROR bucket is non-empty (or, with --strict, on WARN).

Usage: check_characters.py [--allow GLOB ...] [--language CODE ...]
       [--strict] [PATH ...]
With no PATH, scans the current directory tree. In a git repository the
scan follows git ls-files (tracked plus untracked-not-ignored), so
generated and gitignored files are never scanned; outside git a skip
set covers the common generated directories.
"""
import argparse
import fnmatch
import pathlib
import re
import shutil
import subprocess
import sys
import unicodedata
from collections import Counter

CODE_EXTS = {
    ".cs", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py",
    ".yml", ".yaml", ".csproj", ".props", ".targets", ".sln", ".xml",
    ".sh", ".ps1", ".editorconfig", ".toml",
}
CONTENT_EXTS = {".html", ".htm", ".css", ".scss", ".json", ".md", ".txt", ".rst"}
TEXT_EXTS = CODE_EXTS | CONTENT_EXTS
SKIP_DIRS = {
    ".git", "node_modules", "bin", "obj", "dist", "__pycache__", ".venv",
    ".venv-tools", "artifacts", "htmlcov", ".angular", ".next", ".nuxt",
    ".turbo", ".cache", ".parcel-cache", ".svelte-kit", "coverage",
    "TestResults", ".vs",
}

INVISIBLE = (
    set(range(0x200B, 0x2010))          # zero-width + directional marks
    | set(range(0x202A, 0x202F))        # bidi embeddings/overrides
    | set(range(0x2060, 0x2065))        # word joiner + invisible operators
    | set(range(0x2066, 0x206A))        # bidi isolates
    | set(range(0xFE00, 0xFE10))        # variation selectors
    | {0xFEFF, 0x00A0, 0x00AD, 0x180E, 0xFFFE, 0xFFFF}
)

# Language code -> scripts whose letters count as declared content.
LANGUAGE_SCRIPTS = {
    "ar": {"Arabic"}, "fa": {"Arabic"}, "ur": {"Arabic"},
    "zh": {"Han"}, "ja": {"Han", "Hiragana", "Katakana"},
    "ko": {"Hangul"}, "ru": {"Cyrillic"}, "uk": {"Cyrillic"},
    "bg": {"Cyrillic"}, "sr": {"Cyrillic"}, "mk": {"Cyrillic"},
    "el": {"Greek"}, "he": {"Hebrew"}, "hi": {"Devanagari"},
    "th": {"Thai"}, "en": {"Latin"}, "es": {"Latin"}, "fr": {"Latin"},
    "de": {"Latin"}, "pt": {"Latin"}, "it": {"Latin"}, "nl": {"Latin"},
    "pl": {"Latin"}, "cs": {"Latin"}, "sk": {"Latin"}, "hr": {"Latin"},
    "sl": {"Latin"}, "tr": {"Latin"}, "id": {"Latin"}, "vi": {"Latin"},
}

SCRIPT_PREFIXES = (
    ("ARABIC", "Arabic"), ("CJK", "Han"), ("HIRAGANA", "Hiragana"),
    ("KATAKANA", "Katakana"), ("CYRILLIC", "Cyrillic"), ("GREEK", "Greek"),
    ("HEBREW", "Hebrew"), ("HANGUL", "Hangul"), ("DEVANAGARI", "Devanagari"),
    ("THAI", "Thai"), ("LATIN", "Latin"),
)

TOKEN_RE = re.compile(r"[^\W\d_]\w*")
MAX_EXAMPLES = 3


def script_of(ch):
    name = unicodedata.name(ch, "")
    for prefix, script in SCRIPT_PREFIXES:
        if name.startswith(prefix):
            return script
    return name.split(" ", 1)[0].title() if name else "Unknown"


def bucket_of(ch):
    cp = ord(ch)
    if cp in (0x09, 0x0A, 0x0D) or cp <= 0x7E:
        return None
    if cp < 0x20 or cp == 0x7F or 0x80 <= cp <= 0x9F:
        return "invisible"
    if cp in INVISIBLE:
        return "invisible"
    category = unicodedata.category(ch)
    if category == "Zs":
        return "invisible"
    if category[0] in "LMN":
        return "language"
    if category == "Sc":
        return "symbol"
    return "typographic"


def char_problem(ch, strict_ascii):
    """Legacy per-character verdict, kept for callers that probe one char."""
    bucket = bucket_of(ch)
    if bucket == "invisible":
        return "invisible or bidi character"
    if strict_ascii and bucket in ("typographic", "language", "symbol"):
        return "non-ASCII in code"
    return None


def _describe(ch):
    return f"U+{ord(ch):04X} {unicodedata.name(ch, 'UNNAMED')}"


def _mixed_script_tokens(line):
    """Tokens mixing scripts (the homoglyph-identifier case)."""
    hits = []
    for match in TOKEN_RE.finditer(line):
        token = match.group(0)
        scripts = {script_of(c) for c in token if unicodedata.category(c).startswith("L")}
        if len(scripts) > 1:
            hits.append((match.start() + 1, token))
    return hits


def analyze_file(path, kind, languages=(), allowed=False, only_lines=None):
    """Bucket counts and examples for one file.

    Returns {"errors": [...], "buckets": Counter, "language": Counter,
    "examples": {bucket: [(line, col, text)]}, "unreadable": str|None}.

    only_lines (diff scope): findings on other lines are counted in
    "skipped" (pre-existing debt, reported, never blocking)."""
    result = {"errors": [], "buckets": Counter(), "language": Counter(),
              "language_warn": Counter(), "examples": {}, "unreadable": None,
              "skipped": 0}
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as exc:
        result["unreadable"] = f"unreadable as UTF-8: {exc}"
        result["errors"].append((str(path), 0, 0, result["unreadable"]))
        return result
    declared = set()
    for code in languages:
        declared |= LANGUAGE_SCRIPTS.get(code.lower(), set())
    ctx = {"result": result, "path": path, "kind": kind,
           "declared": declared, "allowed": allowed}
    lines = text.split("\n")
    for lineno, line in enumerate(lines, 1):
        if only_lines is not None and lineno not in only_lines:
            scratch = {"errors": [], "buckets": Counter(),
                       "language": Counter(), "language_warn": Counter(),
                       "examples": {}, "unreadable": None}
            _scan_line({**ctx, "result": scratch}, lineno, line)
            result["skipped"] += (sum(scratch["buckets"].values())
                                  + sum(scratch["language_warn"].values()))
            continue
        _scan_line(ctx, lineno, line)
    _final_newline_finding(result, path, text, len(lines), only_lines)
    return result


# Files their generators rewrite without a trailing newline; flagging
# them would fight the tool that owns the file (ST-FMT-16 exemption).
GENERATED_NO_FINAL_NEWLINE = {"packages.lock.json"}


def _final_newline_finding(result, path, text, last_lineno, only_lines):
    """ST-FMT-16: a text file ends with exactly one newline."""
    if not text or text.endswith("\n"):
        return
    if path.name in GENERATED_NO_FINAL_NEWLINE:
        return
    if only_lines is not None and last_lineno not in only_lines:
        result["skipped"] += 1
        return
    col = len(text.rsplit("\n", 1)[-1]) + 1
    _note(result, "final_newline", last_lineno, col,
          "missing final newline at end of file")
    result["errors"].append(
        (str(path), last_lineno, col,
         "missing final newline at end of file (ST-FMT-16)"))


def looks_like_text(path):
    """Git's text heuristic: no NUL byte in the first 8000 bytes."""
    try:
        with open(path, "rb") as fh:
            return b"\0" not in fh.read(8000)
    except OSError:
        return False


def final_newline_analysis(path, only_lines=None):
    """ST-FMT-16-only analysis for text files outside the char-scan set.

    Git treats every non-binary file as text, and its diffs flag any of
    them missing a final newline - not just known extensions. Files
    that do not decode as UTF-8 are left to the unreadable path of the
    full scan (or are binary in practice) and skipped here.
    """
    result = {"errors": [], "buckets": Counter(), "language": Counter(),
              "language_warn": Counter(), "examples": {}, "unreadable": None,
              "skipped": 0}
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return result
    _final_newline_finding(result, path, text,
                           text.count("\n") + 1, only_lines)
    return result


def _note(result, bucket, lineno, col, text_desc):
    result["buckets"][bucket] += 1
    examples = result["examples"].setdefault(bucket, [])
    if len(examples) < MAX_EXAMPLES:
        examples.append((lineno, col, text_desc))


def _scan_line(ctx, lineno, line):
    result, path = ctx["result"], ctx["path"]
    if ctx["kind"] == "code" and not ctx["allowed"]:
        for col, token in _mixed_script_tokens(line):
            _note(result, "homoglyph", lineno, col, f"mixed-script token {token!r}")
            result["errors"].append((str(path), lineno, col,
                                     f"mixed-script token {token!r} (ST-FMT-13)"))
    for col, ch in enumerate(line, 1):
        _scan_char(ctx, lineno, col, ch)


def _scan_char(ctx, lineno, col, ch):
    result, path = ctx["result"], ctx["path"]
    kind, allowed = ctx["kind"], ctx["allowed"]
    bucket = bucket_of(ch)
    if bucket is None:
        return
    if bucket == "invisible":
        _note(result, "invisible", lineno, col, _describe(ch))
        result["errors"].append((str(path), lineno, col,
                                 f"{_describe(ch)} (invisible or bidi character)"))
        return
    if allowed:
        return
    if bucket == "language":
        _scan_language(ctx, lineno, col, ch)
    elif bucket == "typographic":
        _scan_typographic(ctx, lineno, col, ch)
    elif bucket == "symbol" and kind == "code":
        _note(result, "symbol", lineno, col, _describe(ch))


def _scan_language(ctx, lineno, col, ch):
    result = ctx["result"]
    script = script_of(ch)
    result["language"][script] += 1
    declared_content = ctx["kind"] == "content" and script in ctx["declared"]
    key = "language_declared" if declared_content else "language"
    if key == "language":
        result["language_warn"][script] += 1
    _note(result, key, lineno, col, _describe(ch))


def _scan_typographic(ctx, lineno, col, ch):
    result, path = ctx["result"], ctx["path"]
    key = "typographic" if ctx["kind"] == "code" else "typographic_content"
    _note(result, key, lineno, col, _describe(ch))
    if ctx["kind"] == "code":
        result["errors"].append((str(path), lineno, col,
                                 f"{_describe(ch)} (typographic character in code)"))


def check_file(path, strict_ascii, languages=()):
    """Error findings for one file (legacy shape: path, line, col, msg)."""
    kind = "code" if strict_ascii else "content"
    return analyze_file(path, kind, languages)["errors"]


def _git_files(root):
    git = shutil.which("git")
    root = root.resolve()
    if not git or not root.is_dir():
        return None
    try:
        # The scan root travels as cwd, never as a command argument.
        proc = subprocess.run(
            [git, "ls-files", "--cached", "--others",
             "--exclude-standard", "-z"],
            cwd=str(root), capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    names = [n for n in proc.stdout.decode("utf-8", "replace").split("\0") if n]
    return [root / n for n in names]


def _existing_files(candidates):
    return [f for f in sorted(candidates) if f.is_file()]


def _walk_files(p):
    return [f for f in _existing_files(p.rglob("*"))
            if not (set(f.parts) & SKIP_DIRS)]


def _root_files(p):
    if p.is_file():
        return [p]
    if not p.is_dir():
        return []
    git_files = _git_files(p)
    if git_files is not None:
        return _existing_files(git_files)
    return _walk_files(p)


def iter_files(roots):
    for root in roots:
        yield from _root_files(pathlib.Path(root))


def _is_allowed(path, patterns):
    return any(fnmatch.fnmatch(str(path), pat) or fnmatch.fnmatch(path.name, pat)
               for pat in patterns)


def _format_examples(per_file, bucket):
    shown = []
    for path, analysis in per_file:
        for lineno, col, desc in analysis["examples"].get(bucket, []):
            shown.append(f"{path}:{lineno}:{col} {desc}")
            if len(shown) >= MAX_EXAMPLES:
                return "; ".join(shown)
    return "; ".join(shown)


def _bucket_files(per_file, bucket):
    return sum(1 for _, a in per_file if a["buckets"].get(bucket))


def summarize(per_file, checked, strict):
    """Grouped report lines plus (errors, warnings) totals."""
    totals = Counter()
    for _, analysis in per_file:
        totals.update(analysis["buckets"])
    language_scripts = Counter()
    for _, analysis in per_file:
        language_scripts.update(analysis["language_warn"])
    errors = (totals["invisible"] + totals["typographic"]
              + totals["homoglyph"] + totals["final_newline"])
    warnings = (totals["typographic_content"] + totals["language"]
                + totals["symbol"])
    lines = _error_lines(per_file, totals)
    lines.extend(_warn_lines(per_file, totals, language_scripts))
    unreadable = [p for p, a in per_file if a["unreadable"]]
    if unreadable:
        errors += len(unreadable)
        lines.append(f"ERROR unreadable as UTF-8: {len(unreadable)} file(s): "
                     + ", ".join(unreadable[:MAX_EXAMPLES]))
    skipped = sum(a.get("skipped", 0) for _, a in per_file)
    if skipped:
        lines.append(f"INFO diff scope: {skipped} pre-existing finding(s) "
                     "on unchanged lines counted, not blocking")
    lines.append(f"checked {checked} file(s), {errors} error(s), {warnings} warning(s)")
    failed = errors > 0 or (strict and warnings > 0)
    return lines, failed


def _error_lines(per_file, totals):
    lines = []
    if totals["invisible"]:
        lines.append(
            f"ERROR invisible/bidi/BOM (ST-FMT-14): {totals['invisible']} in "
            f"{_bucket_files(per_file, 'invisible')} file(s); examples: "
            f"{_format_examples(per_file, 'invisible')}")
        lines.append("  fix: remove invisible/bidi characters; save files as UTF-8 without BOM")
    if totals["typographic"]:
        lines.append(
            f"ERROR typographic (ST-FMT-13): {totals['typographic']} in "
            f"{_bucket_files(per_file, 'typographic')} file(s); examples: "
            f"{_format_examples(per_file, 'typographic')}")
        lines.append("  fix: use ASCII punctuation in code (straight quotes, hyphen, ...)")
    if totals["homoglyph"]:
        lines.append(
            f"ERROR mixed-script identifier (ST-FMT-13): {totals['homoglyph']} in "
            f"{_bucket_files(per_file, 'homoglyph')} file(s); examples: "
            f"{_format_examples(per_file, 'homoglyph')}")
    if totals["final_newline"]:
        lines.append(
            f"ERROR missing final newline (ST-FMT-16): {totals['final_newline']} in "
            f"{_bucket_files(per_file, 'final_newline')} file(s); examples: "
            f"{_format_examples(per_file, 'final_newline')}")
        lines.append("  fix: end the file with a newline (insert_final_newline = true)")
    return lines


def _warn_lines(per_file, totals, language_scripts):
    lines = []
    if totals["typographic_content"]:
        lines.append(
            f"WARN typographic in content files (ST-FMT-13): "
            f"{totals['typographic_content']} in "
            f"{_bucket_files(per_file, 'typographic_content')} file(s); examples: "
            f"{_format_examples(per_file, 'typographic_content')}")
    if totals["language"]:
        scripts = ", ".join(f"{s} {n}" for s, n in language_scripts.most_common())
        lines.append(
            f"WARN language (ST-FMT-15): {totals['language']} char(s) in "
            f"{_bucket_files(per_file, 'language')} file(s) [{scripts}]; examples: "
            f"{_format_examples(per_file, 'language')}")
        lines.append(
            "  fix: move user-facing text to localization resources, or declare the "
            "language in zh.json \"languages\" and record OVERRIDE ST-FMT-15 scoped "
            "to the content files (chars_allow is the file-level escape)")
    if totals["language_declared"]:
        lines.append(
            f"INFO language in content files (declared): "
            f"{totals['language_declared']} char(s) in "
            f"{_bucket_files(per_file, 'language_declared')} file(s)")
    if totals["symbol"]:
        lines.append(
            f"WARN symbols in code (ST-FMT-15): {totals['symbol']} in "
            f"{_bucket_files(per_file, 'symbol')} file(s); examples: "
            f"{_format_examples(per_file, 'symbol')}")
    return lines


def _read_cli_json_file(raw_path):
    """Read a JSON file named on the command line, safely.

    The changed-lines map is written by zh to a temp file; accept
    only an existing .json file inside the working tree or the
    system temp directory, never an arbitrary path."""
    import tempfile
    path = pathlib.Path(raw_path).resolve()
    allowed_roots = (pathlib.Path.cwd().resolve(),
                     pathlib.Path(tempfile.gettempdir()).resolve())
    if path.suffix != ".json" or not path.is_file() or \
            not any(path.is_relative_to(root) for root in allowed_roots):
        raise SystemExit(
            f"refusing to read changed-lines file outside the "
            f"working tree or temp directory: {raw_path}")
    return path.read_text(encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description="ST-FMT-13/14/15 character check")
    ap.add_argument("paths", nargs="*", default=["."])
    ap.add_argument("--allow", action="append", default=[],
                    help="glob of files exempt from typographic/language checks (ST-FMT-15)")
    ap.add_argument("--language", action="append", default=[],
                    help="declared content language code, e.g. ar (repeatable)")
    ap.add_argument("--strict", action="store_true",
                    help="fail on WARN buckets too, not only ERROR buckets")
    ap.add_argument("--changed-lines-file",
                    help="JSON map of path -> changed line numbers; "
                         "findings elsewhere count as pre-existing")
    args = ap.parse_args(argv)
    changed = {}
    if args.changed_lines_file:
        import json as _json
        raw = _json.loads(_read_cli_json_file(args.changed_lines_file))
        changed = {path: set(lines) for path, lines in raw.items()}
    per_file = []
    checked = 0
    for f in iter_files(args.paths):
        ext = f.suffix.lower()
        only = changed.get(str(f), set()) if args.changed_lines_file else None
        if ext not in TEXT_EXTS and f.name != ".editorconfig":
            # Outside the char-scan set, git still treats the file as
            # text when it has no NUL bytes - ST-FMT-16 applies to it.
            if looks_like_text(f):
                checked += 1
                per_file.append((str(f),
                                 final_newline_analysis(f, only_lines=only)))
            continue
        checked += 1
        kind = "code" if ext in CODE_EXTS else "content"
        per_file.append((str(f), analyze_file(f, kind, args.language,
                                              _is_allowed(f, args.allow),
                                              only_lines=only)))
    lines, failed = summarize(per_file, checked, args.strict)
    for line in lines:
        print(line)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
