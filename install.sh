#!/bin/bash
# User-local installation or update; no sudo or security overrides.
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
cd "$(dirname "$0")"
update_only=0
no_open=0
for arg in "$@"; do
  case "$arg" in --update) update_only=1;; --no-open) no_open=1;; *) echo "Unknown installer option."; exit 1;; esac
done
if [[ "$(uname -s)" != Darwin ]]; then echo "macOS is required."; exit 1; fi
support="$HOME/Library/Application Support/Grade Delivery"
runtime="$support/runtime"
app="$HOME/Applications/Grade Delivery.app"
updater="$HOME/Applications/Update Grade Delivery.app"
umask 077
mkdir -p "$runtime" "$HOME/Applications" "$support/backups"
if [[ "$update_only" == 1 && ! -d "$app" ]]; then echo "Grade Delivery is not installed."; exit 1; fi
if /usr/bin/pgrep -f '[g]rade_delivery[.]gui' >/dev/null; then echo "Quit Grade Delivery before updating."; exit 1; fi
# Prevent two installers from modifying the application at the same time.
lock="$support/install.lock"
if ! mkdir "$lock" 2>/dev/null; then echo "Another installer is running (or a previous one was interrupted)."; exit 1; fi
stage=""
cleanup() { if [[ -n "$stage" ]]; then rm -rf "$stage"; fi; rmdir "$lock" 2>/dev/null || true; }
trap cleanup EXIT
version="0.5.0"
if [[ -e "$app" ]]; then
  bundle_id=$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$app/Contents/Info.plist")
  if [[ "$bundle_id" != org.grade-delivery.desktop ]]; then echo "Unexpected application at target path."; exit 1; fi
  current=$(/usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$app/Contents/Info.plist")
  if [[ ! "$current" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then echo "Unknown installed version."; exit 1; fi
  if [[ "$(/usr/bin/printf '%s\n%s\n' "$current" "$version" | /usr/bin/sort -t . -k1,1n -k2,2n -k3,3n | tail -1)" != "$version" ]]; then echo "Refusing to downgrade the installed app."; exit 1; fi
  echo "Existing version $current detected; applying $version without changing personal data."
fi
# Reuse existing compatible Python and Chromium. A new dependency environment is
# staged separately when necessary so the previous app keeps its runtime.
compatible() {
  [[ -x "$1" ]] || return 1
  "$1" - requirements.txt <<'PY'
import sys, importlib.metadata as md
from pathlib import Path
try:
    import tkinter, cryptography, playwright
    from pip._vendor.packaging.requirements import Requirement
    from playwright.sync_api import sync_playwright
    assert sys.version_info >= (3,11)
    for line in Path(sys.argv[1]).read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            r=Requirement(line)
            if r.marker is None or r.marker.evaluate():
                assert r.specifier.contains(md.version(r.name))
    import AppKit
    with sync_playwright() as p:
        assert Path(p.chromium.executable_path).is_file()
except Exception:
    sys.exit(1)
PY
}
active="$runtime/venv/bin/python"
if [[ -f "$app/Contents/Resources/runtime-path" ]]; then
  candidate="$(cat "$app/Contents/Resources/runtime-path")"
  case "$candidate" in "$runtime/"*/bin/python) active="$candidate";; esac
fi
if compatible "$active"; then
  echo "Reusing installed Python dependencies and Chromium."
else
  PYTHON="${GRADE_INSTALL_PYTHON:-$(command -v python3 || true)}"
  if [[ -z "$PYTHON" ]]; then echo "Install Python 3.11+ from python.org."; exit 1; fi
  "$PYTHON" -c 'import sys, tkinter; assert sys.version_info >= (3,11)' || { echo "Install Python 3.11+ with Tk from python.org."; exit 1; }
  envdir="$(mktemp -d "$runtime/venv-XXXXXX")"
  "$PYTHON" -m venv "$envdir"
  active="$envdir/bin/python"
  "$active" -m pip install -r requirements.txt
  "$active" -m playwright install chromium
fi
stage="$(mktemp -d "$HOME/Applications/.grade-delivery.XXXXXX")"
"$active" tools/make_icons.py "$stage/icons"
build_bundle() {
  local target="$1" name="$2" module="$3" ident="$4"
  mkdir -p "$target/Contents/MacOS" "$target/Contents/Resources"
  cp -R grade_delivery "$target/Contents/Resources/"
  local icon="GradeDelivery"
  if [[ "$module" == grade_delivery.updater ]]; then icon="GradeUpdater"; fi
  cp "$stage/icons/$icon.icns" "$target/Contents/Resources/AppIcon.icns"
  cp "$stage/icons/$icon.png" "$target/Contents/Resources/grade_delivery/brand.png"
  printf '%s\n' "$active" > "$target/Contents/Resources/runtime-path"
  printf '%s\n' "$module" > "$target/Contents/Resources/module"
  cat > "$target/Contents/MacOS/GradeDelivery" <<'LAUNCH'
#!/bin/bash
cd "$(dirname "$0")/../Resources" || exit 1
exec "$(cat runtime-path)" -m "$(cat module)"
LAUNCH
  chmod 755 "$target/Contents/MacOS/GradeDelivery"
  cat > "$target/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>GradeDelivery</string>
<key>CFBundleIdentifier</key><string>$ident</string>
<key>CFBundleName</key><string>Sisu's MB Collect</string>
<key>CFBundleDisplayName</key><string>$name</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>$version</string>
<key>CFBundleVersion</key><string>13</string>
<key>CFBundleIconFile</key><string>AppIcon.icns</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
  /usr/bin/plutil -lint "$target/Contents/Info.plist"
}
build_bundle "$stage/main.app" "Grade Delivery" "grade_delivery.gui" "org.grade-delivery.desktop"
build_bundle "$stage/updater.app" "Update Grade Delivery" "grade_delivery.updater" "org.grade-delivery.updater"
if /usr/bin/pgrep -f '[g]rade_delivery[.]gui' >/dev/null; then echo "Quit Grade Delivery before updating."; exit 1; fi
backupdir="$(mktemp -d "$support/backups/version-XXXXXX")"
if [[ -e "$updater" ]]; then
  updater_id=$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$updater/Contents/Info.plist")
  if [[ "$updater_id" != org.grade-delivery.updater ]]; then echo "Unexpected updater at target path."; exit 1; fi
  mv "$updater" "$backupdir/updater.app"
fi
if [[ -e "$app" ]]; then
  if ! mv "$app" "$backupdir/main.app"; then
    [[ ! -e "$backupdir/updater.app" ]] || mv "$backupdir/updater.app" "$updater"
    exit 1
  fi
fi
if ! mv "$stage/main.app" "$app"; then
  [[ ! -e "$backupdir/main.app" ]] || mv "$backupdir/main.app" "$app"
  [[ ! -e "$backupdir/updater.app" ]] || mv "$backupdir/updater.app" "$updater"
  exit 1
fi
if ! mv "$stage/updater.app" "$updater"; then
  mv "$app" "$stage/failed.app"
  [[ ! -e "$backupdir/main.app" ]] || mv "$backupdir/main.app" "$app"
  [[ ! -e "$backupdir/updater.app" ]] || mv "$backupdir/updater.app" "$updater"
  exit 1
fi
for bundle in "$app" "$updater"; do
  /usr/bin/plutil -lint "$bundle/Contents/Info.plist"
  [[ -x "$bundle/Contents/MacOS/GradeDelivery" ]] || exit 1
  /usr/bin/touch "$bundle"
done
echo "Installed Grade Delivery $version and Update Grade Delivery."
echo "Both apps are located in: $HOME/Applications"
echo "Existing ~/.grade-delivery settings and Keychain items were not changed."
if [[ "$no_open" == 0 ]]; then /usr/bin/open "$HOME/Applications"; /usr/bin/open "$app"; fi

