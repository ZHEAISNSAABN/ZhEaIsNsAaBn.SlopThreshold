#!/usr/bin/env bash
# Resolve the zh CLI, in order: repo venv (pip model), PATH, installed
# module, vendored copy. Exit 127 when zh is not installed anywhere, so
# callers can skip local checks with a hint instead of failing.
set -u
root="${ZH_TOOLS_ROOT:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
if [[ -x "$root/.venv-tools/bin/zh" ]]; then exec "$root/.venv-tools/bin/zh" "$@"; fi
if [[ -x "$root/.venv-tools/Scripts/zh.exe" ]]; then exec "$root/.venv-tools/Scripts/zh.exe" "$@"; fi
if command -v zh >/dev/null 2>&1; then exec zh "$@"; fi
if python3 -c "import slopthreshold.zh" >/dev/null 2>&1; then exec python3 -m slopthreshold.zh "$@"; fi
if [[ -f "$root/tools/zh.py" ]]; then exec python3 "$root/tools/zh.py" "$@"; fi
echo "zh not found. Install the pinned tools: bash scripts/install-tools.sh" >&2
exit 127
