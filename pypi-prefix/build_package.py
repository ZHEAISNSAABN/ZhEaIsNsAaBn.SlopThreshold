#!/usr/bin/env python3
"""Sync the meta-package version with the repo VERSION file (or override)."""
import os
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
INIT = ROOT / "pypi-prefix" / "src" / "zheaisnsaabn" / "__init__.py"
version = os.environ.get("SLOPTHRESHOLD_VERSION") or (ROOT / "VERSION").read_text().strip()
INIT.write_text(re.sub(r'__version__ = "[^"]+"', f'__version__ = "{version}"', INIT.read_text()))
print(f"zheaisnsaabn meta-package at {version}")
