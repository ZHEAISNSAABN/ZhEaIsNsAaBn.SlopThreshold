#!/usr/bin/env bash
# Resolve the zh CLI, in order: repo venv (pip model), PATH, installed
# module, vendored copy. Exit 127 when zh is not installed anywhere, so
# callers can skip local checks with a hint instead of failing.
# Never invoke bare python/python3 on Windows: both can resolve to the
# Microsoft Store stub, which fails open and spams every hook call.
# Interpreters are probed (stderr silenced) and venv/py-launcher
# interpreters win over PATH names.
set -u
root="${ZH_TOOLS_ROOT:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
if [[ -x "$root/.venv-tools/bin/zh" ]]; then exec "$root/.venv-tools/bin/zh" "$@"; fi
if [[ -x "$root/.venv-tools/Scripts/zh.exe" ]]; then exec "$root/.venv-tools/Scripts/zh.exe" "$@"; fi
if command -v zh >/dev/null 2>&1; then exec zh "$@"; fi
real_python() {
  # $1.. = interpreter argv; true only for a real Python >= 3.11.
  "$@" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1
}
PY=()
for cand in "$root/.venv-tools/Scripts/python.exe" \
            "$root/.venv-tools/bin/python" \
            "$HOME/.zh/venv/Scripts/python.exe" \
            "$HOME/.zh/venv/bin/python"; do
  if [[ -x "$cand" ]] && real_python "$cand"; then PY=("$cand"); break; fi
done
if [[ ${#PY[@]} -eq 0 ]] && command -v py >/dev/null 2>&1 && real_python py -3; then
  PY=(py -3)
fi
if [[ ${#PY[@]} -eq 0 ]]; then
  for cand in python3 python; do
    if command -v "$cand" >/dev/null 2>&1 && real_python "$cand"; then
      PY=("$cand"); break
    fi
  done
fi
if [[ ${#PY[@]} -gt 0 ]]; then
  if "${PY[@]}" -c "import slopthreshold.zh" >/dev/null 2>&1; then
    exec "${PY[@]}" -m slopthreshold.zh "$@"
  fi
  if [[ -f "$root/tools/zh.py" ]]; then exec "${PY[@]}" "$root/tools/zh.py" "$@"; fi
fi
echo "zh not found. Install the pinned tools: bash scripts/install-tools.sh" >&2
exit 127
