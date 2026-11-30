#!/usr/bin/env bash
# Install the one declared dependency (the test runner) and verify the tool.
# Runs as an unprivileged user: no sudo, no system packages, no service start.
# Idempotent - safe to re-run. Exits 0 on success, non-zero on failure.
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"

if ! command -v "$PYTHON" >/dev/null 2>&1; then
    printf 'error: %s not found on PATH; install Python 3.9+ first (see INSTALL.md)\n' "$PYTHON" >&2
    exit 1
fi

if ! "$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
    printf 'error: ChineGauge needs Python 3.9 or newer; %s reports %s\n' \
        "$PYTHON" "$("$PYTHON" -c 'import platform; print(platform.python_version())')" >&2
    exit 1
fi

printf '==> runtime: standard library only, nothing to install for the tool itself\n'

if "$PYTHON" -c 'import pytest' >/dev/null 2>&1; then
    printf '==> pytest already available, skipping requirements install\n'
else
    printf '==> installing the test runner from requirements.txt\n'
    "$PYTHON" -m pip install --upgrade pip setuptools wheel
    "$PYTHON" -m pip install -r requirements.txt
fi

printf '==> self-check: the module imports cleanly\n'
"$PYTHON" -c 'import chinegauge; print("    chinegauge", chinegauge.VERSION, "imports")'

printf '==> self-check: bundled smoke tests\n'
"$PYTHON" chinegauge.py --self-test

printf '==> done. No migration and no seed step: projects are plain JSON files created on demand.\n'
printf '    The checked-in example_project.json is already fully populated.\n\n'
printf 'Next:\n'
printf '  python3 chinegauge.py --help\n'
printf '  python3 chinegauge.py --project example_project.json bevels\n'
printf '  python3 chinegauge.py new osprey.json --name "Osprey 4.2"\n'
printf '  bash demo.sh          # recorded end-to-end walkthrough\n'
printf '  python3 -m pytest -q  # full test suite\n'
