#!/usr/bin/env python3
"""Sync the meta-package version with the repo VERSION file."""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
INIT = ROOT / "pypi-prefix" / "src" / "zheaisnsaabn" / "__init__.py"
version = (ROOT / "VERSION").read_text().strip()
INIT.write_text(INIT.read_text().replace(
    '__version__ = "1.2.0"', f'__version__ = "{version}"'))
print(f"zheaisnsaabn meta-package at {version}")
