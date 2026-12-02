#!/usr/bin/env bash
# Industrial Intelligence Copilot - one-click start (macOS / Linux).
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
command -v "$PY" >/dev/null || { echo "[copilot] Python 3.12 not found."; exit 1; }
[ -x .venv/bin/python ] || { echo "[copilot] Creating the Python environment (first run only)..."; "$PY" -m venv .venv; }
echo "[copilot] Checking Python packages..."
.venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt
exec .venv/bin/python -m scripts.launch "$@"
