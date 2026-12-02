#!/usr/bin/env bash
# Convenience wrapper: the runner itself is run_local.py (stdlib only).
set -euo pipefail
cd "$(dirname "$0")"
exec python3 run_local.py "$@"
