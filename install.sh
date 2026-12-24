#!/bin/bash
# User-local installation or update; no sudo or security overrides.
set -Eeuo pipefail
# Only these fixed stage names are returned to the updater (not raw pip output).
phase="preflight"
trap 'printf "GRADE_INSTALL_ERROR: %s\n" "$phase" >&2' ERR
fail() {
  printf '%s\n' "$2" >&2
  printf 'GRADE_INSTALL_ERROR: %s\n' "$1" >&2
  exit 1
}
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
cd "$(dirname "$0")"
update_only=0
no_open=0
for arg in "$@"; do
  case "$arg" in --update) update_only=1;; --no-open) no_open=1;; *) fail preflight "Unknown installer option.";; esac
done
if [[ "$(uname -s)" != Darwin ]]; then fail preflight "macOS is required."; fi
support="$HOME/Library/Application Support/Grade Delivery"
runtime="$support/runtime"
app="$HOME/Applications/Grade Delivery.app"
updater="$HOME/Applications/Update Grade Delivery.app"
umask 077
mkdir -p "$runtime" "$HOME/Applications" "$support/backups"
if [[ "$update_only" == 1 && ! -d "$app" ]]; then fail not-installed "Grade Delivery is not installed."; fi
running() { /usr/bin/pgrep -f '[g]rade_delivery[.]gui|[G]rade Delivery[.]app/Contents/MacOS/GradeDelivery' >/dev/null; }
if running; then fail running "Quit Grade Delivery before updating."; fi
# Prevent two installers from modifying the application at the same time.
lock="$support/install.lock"
if ! mkdir "$lock" 2>/dev/null; then fail locked "Another installer is running (or a previous one was interrupted)."; fi
stage=""
cleanup() { if [[ -n "$stage" ]]; then rm -rf "$stage"; fi; rmdir "$lock" 2>/dev/null || true; }
trap cleanup EXIT
version="0.6.0"
if [[ -e "$app" ]]; then
  bundle_id=$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$app/Contents/Info.plist")
  if [[ "$bundle_id" != org.grade-delivery.desktop ]]; then fail bundle "Unexpected application at target path."; fi
  current=$(/usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$app/Contents/Info.plist")
  if [[ ! "$current" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then fail bundle "Unknown installed version."; fi
  if [[ "$(/usr/bin/printf '%s\n%s\n' "$current" "$version" | /usr/bin/sort -t . -k1,1n -k2,2n -k3,3n | tail -1)" != "$version" ]]; then fail downgrade "Refusing to downgrade the installed app."; fi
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
  phase="python"
  # The updater is launched by Finder and its PATH may point to Apple's old
  # system Python. Prefer the interpreter already used by the installed app.
  # CPython's venv module creates a fresh environment from the base interpreter
  # even when invoked from an existing venv; never modify the old runtime.
  PYTHON=""
  for py in "$active" "${GRADE_INSTALL_PYTHON:-}" \
      /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
      /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3 || true)" /usr/bin/python3; do
    if [[ -n "$py" && -x "$py" ]] && "$py" -c 'import sys, tkinter, venv, ensurepip; assert sys.version_info >= (3,11)' >/dev/null 2>&1; then
      PYTHON="$py"
      break
    fi
  done
  [[ -n "$PYTHON" ]] || fail python "Install Python 3.11+ with Tk from python.org."
  if [[ "$PYTHON" == "$active" ]]; then
    echo "Creating a new environment using the installed Python runtime."
  else
    echo "Creating a new environment using a compatible Python installation."
  fi
  phase="environment"
  envdir="$(mktemp -d "$runtime/venv-XXXXXX")"
  "$PYTHON" -m venv "$envdir"
  active="$envdir/bin/python"
  phase="dependencies"
  "$active" -m pip install -r requirements.txt
  phase="chromium"
  "$active" -m playwright install chromium
  phase="runtime-validation"
  compatible "$active" || fail runtime-validation "The new runtime or browser could not be verified."
fi
phase="bundles"
stage="$(mktemp -d "$HOME/Applications/.grade-delivery.XXXXXX")"
"$active" tools/make_icons.py "$stage/icons"
# Production ZIP supplies both native binaries. Source builds require clang.
arch="$("$active" tools/native_launcher.py --architecture)"
native="tools/native/GradeDelivery-$arch"
if [[ ! -f "$native" ]]; then
  echo "Building the native desktop launcher from source (requires Xcode Command Line Tools)."
  "$active" tools/native_launcher.py "$stage/native"
  native="$stage/native/GradeDelivery-$arch"
fi
library="$("$active" tools/native_launcher.py --runtime-library)"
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
  if [[ "$module" == grade_delivery.gui ]]; then
    cp "$native" "$target/Contents/MacOS/GradeDelivery"
    printf '%s\n' "$library" > "$target/Contents/Resources/runtime-library"
  fi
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
<key>CFBundleVersion</key><string>15</string>
<key>CFBundleIconFile</key><string>AppIcon.icns</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
  /usr/bin/plutil -lint "$target/Contents/Info.plist"
}
build_bundle "$stage/main.app" "Grade Delivery" "grade_delivery.gui" "org.grade-delivery.desktop"
build_bundle "$stage/updater.app" "Update Grade Delivery" "grade_delivery.updater" "org.grade-delivery.updater"
phase="runtime-validation"
"$stage/main.app/Contents/MacOS/GradeDelivery" --validate-runtime || fail runtime-validation "The native desktop launcher could not load the installed Python environment."
if running; then fail running "Quit Grade Delivery before updating."; fi
phase="replacement"
backupdir="$(mktemp -d "$support/backups/version-XXXXXX")"
if [[ -e "$updater" ]]; then
  updater_id=$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$updater/Contents/Info.plist")
  if [[ "$updater_id" != org.grade-delivery.updater ]]; then fail bundle "Unexpected updater at target path."; fi
  mv "$updater" "$backupdir/updater.app"
fi
if [[ -e "$app" ]]; then
  if ! mv "$app" "$backupdir/main.app"; then
    [[ ! -e "$backupdir/updater.app" ]] || mv "$backupdir/updater.app" "$updater"
    fail replacement "Could not move the existing application."
  fi
fi
if ! mv "$stage/main.app" "$app"; then
  [[ ! -e "$backupdir/main.app" ]] || mv "$backupdir/main.app" "$app"
  [[ ! -e "$backupdir/updater.app" ]] || mv "$backupdir/updater.app" "$updater"
  fail replacement "Could not replace the main application."
fi
if ! mv "$stage/updater.app" "$updater"; then
  mv "$app" "$stage/failed.app"
  [[ ! -e "$backupdir/main.app" ]] || mv "$backupdir/main.app" "$app"
  [[ ! -e "$backupdir/updater.app" ]] || mv "$backupdir/updater.app" "$updater"
  fail replacement "Could not replace the updater."
fi
phase="bundle-validation"
for bundle in "$app" "$updater"; do
  /usr/bin/plutil -lint "$bundle/Contents/Info.plist"
  [[ -x "$bundle/Contents/MacOS/GradeDelivery" ]] || fail bundle-validation "Application launcher could not be verified."
  /usr/bin/touch "$bundle"
done
echo "Installed Grade Delivery $version and Update Grade Delivery."
echo "Both apps are located in: $HOME/Applications"
echo "Existing ~/.grade-delivery settings and Keychain items were not changed."
phase="launch"
if [[ "$no_open" == 0 ]]; then /usr/bin/open "$HOME/Applications"; /usr/bin/open "$app"; fi

