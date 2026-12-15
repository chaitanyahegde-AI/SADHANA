#!/usr/bin/env bash
# Mac/Linux version of START_SADHANA.bat
set -e
cd "$(dirname "$0")"
PY=$(command -v python3 || command -v python)
"$PY" banner.py || true
[ -x .venv/bin/python ] || "$PY" -m venv .venv
if ! cmp -s requirements.txt .venv/requirements.installed; then
  .venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt
  cp requirements.txt .venv/requirements.installed
fi
exec .venv/bin/python setup_sadhana.py "$@"
