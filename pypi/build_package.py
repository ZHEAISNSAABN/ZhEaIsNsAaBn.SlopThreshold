#!/usr/bin/env python3
"""Assemble the PyPI package tree from the repo (single source of truth).

Copies tools/, packs/ and the guide into pypi/src/slopthreshold/, then the
caller runs `python -m build` in pypi/. Version comes from the repo VERSION
file so the package and the docs release move together.
"""
import os
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PKG = ROOT / "pypi" / "src" / "slopthreshold"

# Checker scripts bundled under slopthreshold/tools/, plus the helper
# modules they import as siblings (they run by path, so their folder is
# on sys.path). safe_paths also lands at the package root: zh.py imports
# it after inserting its own folder into sys.path.
BUNDLED_TOOLS = ["validate_guide_tags.py", "check_package_health.py",
                 "check_sonar_drift.py", "mine_sonar_metrics.py", "check_characters.py", "check_ci_config.py",
                 "check_git_hygiene.py",
                 "codeql_report.py", "http_util.py", "safe_paths.py"]
ROOT_HELPERS = ["safe_paths.py", "http_util.py"]


def copy_tree(src: pathlib.Path, dst: pathlib.Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(
        "__pycache__", "node_modules", "*.pyc", "test_*.py", "tests"))


def main() -> int:
    version = os.environ.get("SLOPTHRESHOLD_VERSION") or (ROOT / "VERSION").read_text().strip()
    if PKG.exists():
        shutil.rmtree(PKG)
    (PKG / "tools").mkdir(parents=True)
    (PKG / "__init__.py").write_text(f'__version__ = "{version}"\n')
    shutil.copy2(ROOT / "tools" / "zh.py", PKG / "zh.py")
    # zh adopt loads the gitignore catalog beside zh.py at runtime.
    shutil.copy2(ROOT / "tools" / "gitignore_catalog.json",
                 PKG / "gitignore_catalog.json")
    for tool in BUNDLED_TOOLS:
        shutil.copy2(ROOT / "tools" / tool, PKG / "tools" / tool)
    for helper in ROOT_HELPERS:
        shutil.copy2(ROOT / "tools" / helper, PKG / helper)
    (PKG / "guide").mkdir()
    shutil.copy2(ROOT / "docs" / "style-guide.md", PKG / "guide" / "STYLE_GUIDE.md")
    # Built-in package profile (ZhEaIsNsAaBn packages only); zh adopt
    # --profile copies it whole. User profiles live in ~/.zh/profiles
    # and are never shipped.
    copy_tree(ROOT / "profiles", PKG / "profiles")
    for pack in ["editorconfig-pack", "frontend-lint-pack",
                 "three-layer-wiring", "project-guide-starters",
                 "ai-hooks-pack"]:
        copy_tree(ROOT / "packs" / pack, PKG / "packs" / pack)
    print(f"assembled slopthreshold {version} -> {PKG}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
