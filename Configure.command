#!/bin/bash
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "Run Setup.command first."
  read -r -p "Press Return to close..."
  exit 1
fi
.venv/bin/python -m grade_delivery configure
status=$?
echo
read -r -p "Press Return to close..."
exit "$status"
