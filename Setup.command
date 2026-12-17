#!/bin/bash
cd "$(dirname "$0")" || exit 1
(
  set -e
  if [ "$(uname -s)" != Darwin ]; then echo "This launcher requires macOS."; exit 1; fi
  PYTHON="$(command -v python3 || true)"
  if [ -z "$PYTHON" ]; then echo "Install Python 3.11 or newer from python.org first."; exit 1; fi
  "$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)' || { echo "Python 3.11 or newer is required."; exit 1; }
  "$PYTHON" -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
  .venv/bin/python -m playwright install chromium
  .venv/bin/python -m grade_delivery configure
)
status=$?
echo
read -r -p "Press Return to close..."
exit "$status"
