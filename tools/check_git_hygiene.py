#!/usr/bin/env python3
"""Enforce ST-GIT-04..09: repository hygiene git itself will not check.

Git happily tracks generated output, oversized blobs, non-executable
hooks, case-colliding paths and names Windows cannot check out - the
damage surfaces later, on someone else's clone. This checker reads the
index (`git ls-files -s`) and the ignore rules (`git check-ignore`) and
fails on:

- ST-GIT-04 tracked files under generated directories (bin/, obj/, ...)
- ST-GIT-05 tracked files that .gitignore rules would ignore, and
  generated directories present on disk with no ignore coverage
- ST-GIT-06 tracked files over 10 MB
- ST-GIT-07 .githooks/* or *.sh tracked without the executable bit
- ST-GIT-08 tracked paths colliding case-insensitively
- ST-GIT-09 Windows-reserved path components (CON, AUX, COM1, ...)
  or components ending in a dot or space

Outside a git repository the check notes that and exits 0.
Usage: check_git_hygiene.py [REPO_ROOT]  (default: current directory)
"""
import pathlib
import shutil
import subprocess
import sys

GENERATED_DIRS = {"bin", "obj", "node_modules", "TestResults", ".vs",
                  "artifacts", "coverage", ".angular", ".next"}
MAX_TRACKED_BYTES = 10 * 1024 * 1024
WINDOWS_RESERVED = ({"CON", "PRN", "AUX", "NUL"}
                    | {f"COM{i}" for i in range(1, 10)}
                    | {f"LPT{i}" for i in range(1, 10)})
MAX_EXAMPLES = 5


def _git(root, *args, stdin=None):
    git = shutil.which("git") or "git"
    root = pathlib.Path(root).resolve()
    if not root.is_dir():
        return 1, ""
    try:
        # The repo root travels as cwd, never as a command argument:
        # a CLI-supplied path in argv is an argument-injection sink
        # (Sonar pythonsecurity:S8705), and every arg here is a fixed
        # literal chosen by this module, never caller data.
        proc = subprocess.run([git, *args], cwd=str(root), input=stdin,
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return proc.returncode, proc.stdout


def tracked_entries(root):
    """[(mode, path)] from the index; [] outside a git repository."""
    code, out = _git(root, "ls-files", "-s")
    if code != 0:
        return None
    entries = []
    for line in out.splitlines():
        meta, _, path = line.partition("\t")
        mode = meta.split(" ", 1)[0]
        entries.append((mode, path.strip('"')))
    return entries


def generated_dir_hits(paths):
    return [p for p in paths
            if any(part in GENERATED_DIRS for part in pathlib.PurePosixPath(p).parts)]


def ignored_tracked(root, paths):
    """Tracked paths the ignore rules (root + nested .gitignore) match."""
    if not paths:
        return []
    code, out = _git(root, "check-ignore", "--no-index", "--stdin",
                     stdin="\n".join(paths) + "\n")
    if code not in (0, 1):  # 1 = nothing matched
        return []
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


def uncovered_generated_dirs(root):
    """Generated dirs on disk that no ignore rule covers (WARN)."""
    found = []
    for name in sorted(GENERATED_DIRS):
        probe = f"{name}/.zh-probe"
        if not (root / name).is_dir():
            continue
        code, _ = _git(root, "check-ignore", "-q", "--", probe)
        if code != 0:
            found.append(name)
    return found


def oversized_files(root, paths, limit=MAX_TRACKED_BYTES):
    hits = []
    for p in paths:
        try:
            size = (root / p).stat().st_size
        except OSError:
            continue
        if size > limit:
            hits.append((p, size))
    return hits


def non_executable_scripts(entries):
    return [p for mode, p in entries
            if mode == "100644"
            and (".githooks" in pathlib.PurePosixPath(p).parts
                 or p.endswith(".sh"))]


def case_collisions(paths):
    seen, hits = {}, []
    for p in paths:
        key = p.lower()
        if key in seen and seen[key] != p:
            hits.append((seen[key], p))
        else:
            seen[key] = p
    return hits


def windows_reserved_hits(paths):
    hits = []
    for p in paths:
        for part in pathlib.PurePosixPath(p).parts:
            stem = part.split(".", 1)[0].upper()
            if stem in WINDOWS_RESERVED or part.endswith((".", " ")):
                hits.append(p)
                break
    return hits


def _examples(items):
    shown = [str(i) for i in items[:MAX_EXAMPLES]]
    suffix = f" (+{len(items) - MAX_EXAMPLES} more)" if len(items) > MAX_EXAMPLES else ""
    return ", ".join(shown) + suffix


def check(root):
    """(lines, failed) for the repository at root."""
    entries = tracked_entries(root)
    if entries is None:
        return [f"git hygiene: {root} is not a git repository, skipped"], False
    paths = [p for _, p in entries]
    lines, errors, warnings = [], 0, 0

    hits = generated_dir_hits(paths)
    if hits:
        errors += len(hits)
        lines.append(f"ERROR tracked files in generated directories (ST-GIT-04): "
                     f"{len(hits)} file(s): {_examples(hits)}")
        lines.append("  fix: git rm --cached them and ignore the directory")
    hits = ignored_tracked(root, paths)
    if hits:
        errors += len(hits)
        lines.append(f"ERROR tracked despite .gitignore rules (ST-GIT-05): "
                     f"{len(hits)} file(s): {_examples(hits)}")
        lines.append("  fix: git rm --cached them, or narrow the ignore rule")
    uncovered = uncovered_generated_dirs(root)
    if uncovered:
        warnings += len(uncovered)
        lines.append(f"WARN generated directories without ignore coverage (ST-GIT-05): "
                     f"{', '.join(uncovered)}")
        lines.append("  fix: add them to .gitignore before they get committed")
    hits = oversized_files(root, paths)
    if hits:
        errors += len(hits)
        shown = [f"{p} ({size / 1048576:.1f} MB)" for p, size in hits]
        lines.append(f"ERROR tracked files over 10 MB (ST-GIT-06): "
                     f"{len(hits)} file(s): {_examples(shown)}")
        lines.append("  fix: move large blobs to Git LFS or a release asset")
    hits = non_executable_scripts(entries)
    if hits:
        errors += len(hits)
        lines.append(f"ERROR hooks/scripts without executable bit (ST-GIT-07): "
                     f"{len(hits)} file(s): {_examples(hits)}")
        lines.append("  fix: git update-index --chmod=+x <file>")
    hits = case_collisions(paths)
    if hits:
        errors += len(hits)
        shown = [f"{a} vs {b}" for a, b in hits]
        lines.append(f"ERROR case-colliding tracked paths (ST-GIT-08): "
                     f"{len(hits)} pair(s): {_examples(shown)}")
        lines.append("  fix: rename one side; Windows/macOS checkouts collide")
    hits = windows_reserved_hits(paths)
    if hits:
        errors += len(hits)
        lines.append(f"ERROR Windows-reserved path names (ST-GIT-09): "
                     f"{len(hits)} file(s): {_examples(hits)}")
        lines.append("  fix: rename; Windows cannot check these paths out")
    lines.append(f"checked {len(paths)} tracked file(s), {errors} error(s), "
                 f"{warnings} warning(s)")
    return lines, errors > 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    root = pathlib.Path(argv[0]) if argv else pathlib.Path(".")
    lines, failed = check(root)
    for line in lines:
        print(line)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
