#!/bin/bash
# Install a user-local, unsigned application. No sudo or security overrides.
set -euo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -s)" != Darwin ]]; then echo "macOS is required."; exit 1; fi
PYTHON="$(command -v python3 || true)"
if [[ -z "$PYTHON" ]]; then echo "Install Python 3.11+ from python.org."; exit 1; fi
"$PYTHON" -c 'import sys, tkinter; assert sys.version_info >= (3,11)' || { echo "Install Python 3.11+ with Tk from python.org."; exit 1; }
umask 077
runtime="$HOME/Library/Application Support/Grade Delivery/runtime"
mkdir -p "$runtime" "$HOME/Applications"
"$PYTHON" -m venv "$runtime/venv"
"$runtime/venv/bin/python" -m pip install -r requirements.txt
"$runtime/venv/bin/python" -m playwright install chromium
app="$HOME/Applications/Grade Delivery.app"
stage="$(mktemp -d "$HOME/Applications/.grade-delivery.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/Contents/MacOS" "$stage/Contents/Resources"
cp -R grade_delivery "$stage/Contents/Resources/"
cat > "$stage/Contents/MacOS/GradeDelivery" <<'LAUNCH'
#!/bin/bash
cd "$(dirname "$0")/../Resources" || exit 1
exec "$HOME/Library/Application Support/Grade Delivery/runtime/venv/bin/python" -m grade_delivery.gui
LAUNCH
chmod 755 "$stage/Contents/MacOS/GradeDelivery"
cat > "$stage/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>GradeDelivery</string>
<key>CFBundleIdentifier</key><string>org.grade-delivery.desktop</string>
<key>CFBundleName</key><string>Grade Delivery</string>
<key>CFBundleDisplayName</key><string>Grade Delivery</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>0.2.1</string>
<key>CFBundleVersion</key><string>3</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
/usr/bin/plutil -lint "$stage/Contents/Info.plist"
if [[ -e "$app" ]]; then
  backup="$HOME/Applications/Grade Delivery previous $(date +%Y%m%d-%H%M%S).app"
  mv "$app" "$backup"
  if ! mv "$stage" "$app"; then mv "$backup" "$app"; exit 1; fi
else
  mv "$stage" "$app"
fi
echo "Installed $app. Existing ~/.grade-delivery settings and Keychain items were not changed."
open "$app"
