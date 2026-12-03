"""Path safety for the SlopThreshold tools (ST-SEC: no path traversal).

Every CLI-supplied path that reaches a file read/write goes through
resolve_under(): the path is fully resolved (symlinks included) and
must stay inside an allowed root, otherwise ValueError. This is the
single sanitizer for the S8707/S2083 taint class — tools call it at
the sink instead of open()-ing raw argument strings.
"""
import pathlib


def resolve_under(path, root):
    """Resolve `path` and require it to live under `root` (inclusive)."""
    root_resolved = pathlib.Path(root).resolve()
    resolved = (root_resolved / path).resolve() if not pathlib.Path(path).is_absolute() \
        else pathlib.Path(path).resolve()
    if resolved != root_resolved and not resolved.is_relative_to(root_resolved):
        raise ValueError(f"path escapes its allowed root: {path} (root: {root})")
    return resolved


def read_text_under(path, root, encoding="utf-8"):
    return resolve_under(path, root).read_text(encoding=encoding)


def write_text_under(path, root, text, encoding="utf-8"):
    resolved = resolve_under(path, root)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(text, encoding=encoding)
    return resolved
