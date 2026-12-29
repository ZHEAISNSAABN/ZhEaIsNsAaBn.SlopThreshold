#!/usr/bin/env bash
# Install the pinned SlopThreshold tools into .venv-tools (pip model).
# requirements-tools.txt at the repo root carries the exact pin.
# Never invoke bare python/python3 on Windows: both can resolve to the
# Microsoft Store stub. Probe interpreters (stderr silenced); the py
# launcher and the global ~/.zh venv win over PATH names.
set -eu
root="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
real_python() {
  "$@" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1
}
PY=()
for cand in "$HOME/.zh/venv/Scripts/python.exe" "$HOME/.zh/venv/bin/python"; do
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
if [[ ${#PY[@]} -eq 0 ]]; then
  echo "no real Python >= 3.11 found (the Microsoft Store stub does not count); install Python, then rerun" >&2
  exit 127
fi
"${PY[@]}" -m venv "$root/.venv-tools"
VPY="$root/.venv-tools/bin/python"
[[ -x "$VPY" ]] || VPY="$root/.venv-tools/Scripts/python.exe"
"$VPY" -m pip install --quiet --upgrade pip
"$VPY" -m pip install --quiet -r "$root/requirements-tools.txt"
# Recreate the agent wiring from the pinned zh templates (the wiring
# files are gitignored; this is what makes a fresh clone enforce).
bash "$root/scripts/zh.sh" hooks install
echo "tools installed. Verify: scripts/zh.sh doctor"
