#!/usr/bin/env python3
"""Enforce ST-FMT-13/14/15/16/17/18: human characters and git whitespace rules.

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
       [--message-file GLOB ...] [--strict] [PATH ...]
--message-file declares localization/message files: language letters
there are INFO (ST-FMT-15), while invisible and typographic
characters still error - narrower than --allow, which also exempts
typographic checks.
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
CONTENT_EXTS = {".html", ".htm", ".css", ".scss", ".json", ".md", ".txt",
                ".rst", ".resx", ".arb"}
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

# Convention message files: localization shapes every bilingual
# codebase already uses. Built in so the ST-FMT-15 exemption travels
# with the tool - a zh.json chars_allow/message_files entry in a
# stealth (local-only, git-excluded) adoption never reaches CI or
# another clone, and the same Arabic strings fail there.
CONVENTION_MESSAGE_GLOBS = (
    "**/Messages*.cs", "**/*Messages.cs", "**/Localization/**",
    "**/Resources/**", "**/i18n/**", "**/locales/**",
    "**/*.resx", "**/*.arb",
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


def analyze_file(path, kind, languages=(), allowed=False, only_lines=None,
                 message_file=False, crlf_artifact=False):
    """Bucket counts and examples for one file.

    Returns {"errors": [...], "buckets": Counter, "language": Counter,
    "examples": {bucket: [(line, col, text)]}, "unreadable": str|None}.

    only_lines (diff scope): findings on other lines are counted in
    "skipped" (pre-existing debt, reported, never blocking)."""
    result = {"errors": [], "buckets": Counter(), "language": Counter(),
              "language_warn": Counter(), "examples": {}, "unreadable": None,
              "skipped": 0}
    try:
        # Decode bytes directly: universal-newline text mode would
        # normalize CRLF away before the ST-FMT-16 check could see it.
        text = path.read_bytes().decode("utf-8")
    except (UnicodeDecodeError, OSError) as exc:
        result["unreadable"] = f"unreadable as UTF-8: {exc}"
        result["errors"].append((str(path), 0, 0, result["unreadable"]))
        return result
    declared = set()
    for code in languages:
        declared |= LANGUAGE_SCRIPTS.get(code.lower(), set())
    ctx = {"result": result, "path": path, "kind": kind,
           "declared": declared, "allowed": allowed,
           "message_file": message_file,
           "crlf_artifact": crlf_artifact}
    lines = text.split("\n")
    has_conflict_side = any(_conflict_side(line) for line in lines)
    for lineno, line in enumerate(lines, 1):
        if only_lines is not None and lineno not in only_lines:
            scratch = {"errors": [], "buckets": Counter(),
                       "language": Counter(), "language_warn": Counter(),
                       "examples": {}, "unreadable": None}
            _scan_line({**ctx, "result": scratch}, lineno, line,
                       has_conflict_side)
            result["skipped"] += (sum(scratch["buckets"].values())
                                  + sum(scratch["language_warn"].values()))
            continue
        _scan_line(ctx, lineno, line, has_conflict_side)
    _final_newline_finding(result, path, text, len(lines), only_lines)
    _blank_at_eof_finding(result, path, text, len(lines), only_lines)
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
        with pathlib.Path(path).open("rb") as fh:
            return b"\0" not in fh.read(8000)
    except OSError:
        return False


def final_newline_analysis(path, only_lines=None, crlf_artifact=False):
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
        text = path.read_bytes().decode("utf-8")
    except (UnicodeDecodeError, OSError):
        return result
    _final_newline_finding(result, path, text,
                           text.count("\n") + 1, only_lines)
    _blank_at_eof_finding(result, path, text,
                          text.count("\n") + 1, only_lines)
    lines = text.split("\n")
    has_conflict_side = any(_conflict_side(line) for line in lines)
    ctx = {"result": result, "path": path, "kind": "content",
           "declared": set(), "allowed": False,
           "crlf_artifact": crlf_artifact}
    for lineno, line in enumerate(lines, 1):
        if only_lines is not None and lineno not in only_lines:
            scratch = {"errors": [], "buckets": Counter(),
                       "language": Counter(), "language_warn": Counter(),
                       "examples": {}, "unreadable": None}
            _scan_line_endings({**ctx, "result": scratch}, lineno, line,
                               has_conflict_side, whitespace=False)
            result["skipped"] += sum(scratch["buckets"].values())
            continue
        _scan_line_endings(ctx, lineno, line, has_conflict_side,
                           whitespace=False)
    return result


def _blank_at_eof_finding(result, path, text, last_lineno, only_lines):
    """ST-FMT-16: exactly one final newline - no blank lines at EOF."""
    if not text.endswith("\n\n"):
        return
    if only_lines is not None and last_lineno not in only_lines:
        result["skipped"] += 1
        return
    _note(result, "blank_at_eof", last_lineno, 1,
          "blank line(s) at end of file")
    result["errors"].append(
        (str(path), last_lineno, 1,
         "blank line(s) at end of file (ST-FMT-16)"))


def _note(result, bucket, lineno, col, text_desc):
    result["buckets"][bucket] += 1
    examples = result["examples"].setdefault(bucket, [])
    if len(examples) < MAX_EXAMPLES:
        examples.append((lineno, col, text_desc))


def _conflict_side(line):
    """A <<<<<<<, >>>>>>> or ||||||| marker line (7 chars, then space/EOL)."""
    stripped = line.rstrip("\r")
    return (len(stripped) >= 7 and stripped[:7] in ("<<<<<<<", ">>>>>>>", "|||||||")
            and (len(stripped) == 7 or stripped[7] in " \t"))


def _scan_line(ctx, lineno, line, has_conflict_side=False):
    result, path = ctx["result"], ctx["path"]
    _scan_line_endings(ctx, lineno, line, has_conflict_side)
    if ctx["kind"] == "code" and not ctx["allowed"]:
        for col, token in _mixed_script_tokens(line):
            _note(result, "homoglyph", lineno, col, f"mixed-script token {token!r}")
            result["errors"].append((str(path), lineno, col,
                                     f"mixed-script token {token!r} (ST-FMT-13)"))
    line_scripts = {script_of(c) for c in line
                    if ord(c) > 0x7E
                    and unicodedata.category(c).startswith("L")}
    for col, ch in enumerate(line, 1):
        _scan_char({**ctx, "line_scripts": line_scripts},
                   lineno, col, ch)


def _scan_line_endings(ctx, lineno, line, has_conflict_side,
                       whitespace=True):
    """Git whitespace rules: CRLF/CR, trailing ws, space-before-tab,
    conflict markers (ST-FMT-16/17/18). whitespace=False keeps the
    light path (non-TEXT_EXTS files) to line-ending checks only."""
    result, path = ctx["result"], ctx["path"]
    if "\r" in line:
        col = line.index("\r") + 1
        if ctx.get("crlf_artifact"):
            # Checkout artifact: core.autocrlf/eol rewrote LF to CRLF
            # in the working tree while the index blob is LF - git
            # normalizes on commit, nothing to fix (ST-FMT-16).
            _note(result, "crlf_checkout", lineno, col,
                  "CRLF from checkout conversion, index is LF")
        else:
            _note(result, "crlf", lineno, col, "CR/CRLF line ending")
            result["errors"].append(
                (str(path), lineno, col,
                 "CR/CRLF line ending, use LF (ST-FMT-16)"))
    content = line.rstrip("\r")
    if whitespace and content != content.rstrip(" \t"):
        col = len(content.rstrip(" \t")) + 1
        if ctx["kind"] == "code":
            _note(result, "trailing_ws", lineno, col, "trailing whitespace")
            result["errors"].append((str(path), lineno, col,
                                     "trailing whitespace (ST-FMT-17)"))
        else:
            _note(result, "trailing_ws_content", lineno, col,
                  "trailing whitespace")
    indent = content[:len(content) - len(content.lstrip(" \t"))]
    if whitespace and ctx["kind"] == "code" and " \t" in indent:
        col = indent.index(" \t") + 1
        _note(result, "space_before_tab", lineno, col,
              "space before tab in indentation")
        result["errors"].append((str(path), lineno, col,
                                 "space before tab in indentation (ST-FMT-17)"))
    if _conflict_side(line) or (has_conflict_side and content == "======="):
        _note(result, "conflict_marker", lineno, 1,
              "leftover merge conflict marker")
        result["errors"].append((str(path), lineno, 1,
                                 "leftover merge conflict marker (ST-FMT-18)"))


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
    elif bucket == "typographic" and _is_language_punctuation(ctx, ch):
        # Punctuation of a script whose letters share the line (the
        # Arabic comma in an Arabic string) is language, not slop.
        _scan_language(ctx, lineno, col, ch)
    elif bucket == "typographic":
        _scan_typographic(ctx, lineno, col, ch)
    elif bucket == "symbol" and kind == "code":
        _note(result, "symbol", lineno, col, _describe(ch))


def _is_language_punctuation(ctx, ch):
    if not unicodedata.category(ch).startswith("P"):
        return False
    script = script_of(ch)
    return script in ctx.get("line_scripts", set()) \
        or script in ctx.get("declared", set())


def _scan_language(ctx, lineno, col, ch):
    result = ctx["result"]
    script = script_of(ch)
    result["language"][script] += 1
    declared_content = ctx.get("message_file") or (
        ctx["kind"] == "content" and script in ctx["declared"])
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
    posix = pathlib.PurePosixPath(str(path).replace("\\", "/"))
    return any(fnmatch.fnmatch(str(path), pat)
               or fnmatch.fnmatch(path.name, pat)
               or posix.match(pat)
               for pat in patterns)


def _crlf_checkout_artifact(path):
    """True when CRLF in the working tree is checkout conversion:
    the index blob is LF and git is configured to convert
    (core.autocrlf true/input, or eol/text attributes). A CRLF
    index blob is real debt and still errors."""
    git = shutil.which("git")
    if not git:
        return False
    try:
        rel = path.resolve().relative_to(pathlib.Path.cwd().resolve())
    except (OSError, ValueError):
        return False
    try:
        proc = subprocess.run(
            [git, "show", f":{rel.as_posix()}"],
            capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if proc.returncode != 0 or b"\r" in proc.stdout:
        return False
    return _git_converts_eol(git, rel)


def _git_converts_eol(git, rel):
    try:
        cfg = subprocess.run([git, "config", "--get", "core.autocrlf"],
                             capture_output=True, timeout=30,
                             check=False)
        if cfg.stdout.decode(errors="replace").strip().lower() in (
                "true", "input"):
            return True
        attr = subprocess.run(
            [git, "check-attr", "eol", "text", "--", rel.as_posix()],
            capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    out = attr.stdout.decode(errors="replace")
    return ": eol: lf" in out or ": text: set" in out or \
        ": text: auto" in out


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
              + totals["homoglyph"] + totals["final_newline"]
              + totals["crlf"] + totals["trailing_ws"]
              + totals["space_before_tab"] + totals["blank_at_eof"]
              + totals["conflict_marker"])
    warnings = (totals["typographic_content"] + totals["language"]
                + totals["symbol"] + totals["trailing_ws_content"])
    lines = _error_lines(per_file, totals)
    if totals["crlf_checkout"]:
        lines.append(
            f"INFO CRLF checkout artifact (ST-FMT-16): "
            f"{totals['crlf_checkout']} line(s) in "
            f"{_bucket_files(per_file, 'crlf_checkout')} file(s) - "
            "working tree CRLF from autocrlf/eol conversion, index "
            "blob is LF, not blocking")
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
    if totals["crlf"]:
        lines.append(
            f"ERROR CR/CRLF line endings (ST-FMT-16): {totals['crlf']} in "
            f"{_bucket_files(per_file, 'crlf')} file(s); examples: "
            f"{_format_examples(per_file, 'crlf')}")
        lines.append("  fix: convert line endings to LF (end_of_line = lf; .gitattributes text=auto eol=lf)")
    if totals["blank_at_eof"]:
        lines.append(
            f"ERROR blank lines at end of file (ST-FMT-16): {totals['blank_at_eof']} in "
            f"{_bucket_files(per_file, 'blank_at_eof')} file(s); examples: "
            f"{_format_examples(per_file, 'blank_at_eof')}")
        lines.append("  fix: end the file with exactly one newline")
    if totals["trailing_ws"]:
        lines.append(
            f"ERROR trailing whitespace (ST-FMT-17): {totals['trailing_ws']} in "
            f"{_bucket_files(per_file, 'trailing_ws')} file(s); examples: "
            f"{_format_examples(per_file, 'trailing_ws')}")
        lines.append("  fix: trim trailing whitespace (trim_trailing_whitespace = true)")
    if totals["space_before_tab"]:
        lines.append(
            f"ERROR space before tab in indentation (ST-FMT-17): {totals['space_before_tab']} in "
            f"{_bucket_files(per_file, 'space_before_tab')} file(s); examples: "
            f"{_format_examples(per_file, 'space_before_tab')}")
        lines.append("  fix: indent with spaces only, or tabs only - never a space before a tab")
    if totals["conflict_marker"]:
        lines.append(
            f"ERROR leftover merge conflict markers (ST-FMT-18): {totals['conflict_marker']} in "
            f"{_bucket_files(per_file, 'conflict_marker')} file(s); examples: "
            f"{_format_examples(per_file, 'conflict_marker')}")
        lines.append("  fix: resolve the merge conflict and remove the markers")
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
    if totals["trailing_ws_content"]:
        lines.append(
            f"WARN trailing whitespace in content files (ST-FMT-17): "
            f"{totals['trailing_ws_content']} in "
            f"{_bucket_files(per_file, 'trailing_ws_content')} file(s); examples: "
            f"{_format_examples(per_file, 'trailing_ws_content')}")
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


def _has_crlf(path):
    try:
        return b"\r" in path.read_bytes()
    except OSError:
        return False


def _changed_only(changed, f):
    """Changed lines for f, or empty set when f is untouched.

    Keys arrive repo-relative from zh while a directory scan yields
    absolute paths (git ls-files under a resolved root); matching
    only the literal string made every file look untouched - or,
    with no map at all, graded the whole repo in diff mode."""
    for key in (str(f), f.as_posix()):
        if key in changed:
            return changed[key]
    try:
        rel = f.resolve().relative_to(pathlib.Path.cwd().resolve())
    except (OSError, ValueError):
        return set()
    return changed.get(rel.as_posix(), set())


def _scan_entry(f, args, changed):
    """(path, analysis) for one file, or None when not scanned."""
    ext = f.suffix.lower()
    only = _changed_only(changed, f) if args.changed_lines_file else None
    artifact = _has_crlf(f) and _crlf_checkout_artifact(f)
    if ext not in TEXT_EXTS and f.name != ".editorconfig":
        # Outside the char-scan set, git still treats the file as
        # text when it has no NUL bytes - ST-FMT-16 applies to it.
        if not looks_like_text(f):
            return None
        return (str(f), final_newline_analysis(
            f, only_lines=only, crlf_artifact=artifact))
    kind = "code" if ext in CODE_EXTS else "content"
    conventions = () if args.no_message_conventions \
        else CONVENTION_MESSAGE_GLOBS
    return (str(f), analyze_file(
        f, kind, args.language, _is_allowed(f, args.allow),
        only_lines=only,
        message_file=_is_allowed(f, (*args.message_file, *conventions)),
        crlf_artifact=artifact))


def main(argv=None):
    ap = argparse.ArgumentParser(description="ST-FMT-13/14/15 character check")
    ap.add_argument("paths", nargs="*", default=["."])
    ap.add_argument("--allow", action="append", default=[],
                    help="glob of files exempt from typographic/language checks (ST-FMT-15)")
    ap.add_argument("--language", action="append", default=[],
                    help="declared content language code, e.g. ar (repeatable)")
    ap.add_argument("--message-file", action="append", default=[],
                    help="glob of localization/message files: language "
                         "letters are INFO there (ST-FMT-15), invisible "
                         "and typographic still error")
    ap.add_argument("--no-message-conventions", action="store_true",
                    help="disable built-in convention message-file "
                         "globs (Messages*.cs, Localization/, "
                         "Resources/, i18n/, locales/, .resx, .arb)")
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
        changed = {path.replace("\\", "/"): set(lines)
                   for path, lines in raw.items()}
    per_file = []
    checked = 0
    for f in iter_files(args.paths):
        entry = _scan_entry(f, args, changed)
        if entry is not None:
            checked += 1
            per_file.append(entry)
    lines, failed = summarize(per_file, checked, args.strict)
    for line in lines:
        print(line)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
