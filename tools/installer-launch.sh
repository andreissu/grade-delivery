#!/bin/bash
# Finder-launched installer. Do not remove quarantine or disable Gatekeeper.
set -eu
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
cd "$(dirname "$0")/../Resources"
for py in "$HOME/Library/Application Support/Grade Delivery/runtime/venv/bin/python" /Library/Frameworks/Python.framework/Versions/Current/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
  if [[ -x "$py" ]] && "$py" -c 'import sys, tkinter; assert sys.version_info >= (3,11)' >/dev/null 2>&1; then
    export GRADE_INSTALL_PYTHON="$py"
    exec "$py" installer_gui.py
  fi
done
/usr/bin/osascript -e 'display dialog "Grade Delivery requires Python 3.11 or later with Tk. Install Python using the official macOS installer, then open Install Grade Delivery again." buttons {"Cancel", "Download Python"} default button "Download Python"' >/dev/null && /usr/bin/open https://www.python.org/downloads/macos/
