#!/usr/bin/env bash
# Install the pinned SlopThreshold tools into .venv-tools (pip model).
# requirements-tools.txt at the repo root carries the exact pin.
set -eu
root="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
python3 -m venv "$root/.venv-tools"
PY="$root/.venv-tools/bin/python"
[[ -x "$PY" ]] || PY="$root/.venv-tools/Scripts/python.exe"
"$PY" -m pip install --quiet --upgrade pip
"$PY" -m pip install --quiet -r "$root/requirements-tools.txt"
echo "tools installed. Verify: scripts/zh.sh doctor"
