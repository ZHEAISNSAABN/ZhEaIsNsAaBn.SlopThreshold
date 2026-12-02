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
    for tool in ["validate_guide_tags.py", "check_package_health.py",
                 "check_sonar_drift.py", "mine_sonar_metrics.py", "check_characters.py", "check_ci_config.py"]:
        shutil.copy2(ROOT / "tools" / tool, PKG / "tools" / tool)
    (PKG / "guide").mkdir()
    shutil.copy2(ROOT / "docs" / "style-guide.md", PKG / "guide" / "STYLE_GUIDE.md")
    for pack in ["editorconfig-pack", "frontend-lint-pack",
                 "three-layer-wiring", "project-guide-starters"]:
        copy_tree(ROOT / "packs" / pack, PKG / "packs" / pack)
    print(f"assembled slopthreshold {version} -> {PKG}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
