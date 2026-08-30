#!/usr/bin/env bash
set -euo pipefail

PYTHON_BIN="${PYTHON_BIN:-python3}"
VERSION="${1:-1.0.0}"
APP_NAME="FanController"
PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
WORK_DIR="${FAN_CONTROLLER_BUILD_DIR:-$PROJECT_DIR/.build_fan_controller}"
DIST_DIR="$WORK_DIR/dist"
PKG_ROOT="$WORK_DIR/pkg_root"
OUTPUT_DIR="$PROJECT_DIR/installer"
SCRIPT="$PROJECT_DIR/fan_controller_ui.py"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "python3 not found."
  exit 1
fi

if [ ! -f "$SCRIPT" ]; then
  echo "UI script not found: $SCRIPT"
  exit 1
fi

mkdir -p "$OUTPUT_DIR"
rm -rf "$WORK_DIR" "$OUTPUT_DIR"/*.pkg "$OUTPUT_DIR"/*.dmg
mkdir -p "$WORK_DIR" "$PKG_ROOT/Applications"

APP_BUNDLE="$DIST_DIR/$APP_NAME.app"
use_pyinstaller=1

if ! "$PYTHON_BIN" -m PyInstaller --version >/dev/null 2>&1; then
  echo "PyInstaller not found. Trying offline-safe fallback app bundle build."
  use_pyinstaller=0
fi

if [ "$use_pyinstaller" = 1 ]; then
  "$PYTHON_BIN" -m PyInstaller \
    --noconfirm \
    --clean \
    --windowed \
    --name "$APP_NAME" \
    --distpath "$DIST_DIR" \
    --workpath "$WORK_DIR/pyi_work" \
    "$SCRIPT"
else
  # Fallback: create a minimal macOS app bundle that executes the python script directly.
  mkdir -p \
    "$PKG_ROOT/Applications/$APP_NAME.app/Contents/MacOS" \
    "$PKG_ROOT/Applications/$APP_NAME.app/Contents/Resources"

  cat > "$PKG_ROOT/Applications/$APP_NAME.app/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
  <dict>
    <key>CFBundleExecutable</key>
    <string>${APP_NAME}</string>
    <key>CFBundleDisplayName</key>
    <string>${APP_NAME}</string>
    <key>CFBundleIdentifier</key>
    <string>com.local.fancontroller</string>
    <key>CFBundleName</key>
    <string>${APP_NAME}</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>NSHighResolutionCapable</key>
    <true/>
    <key>LSMinimumSystemVersion</key>
    <string>12.0</string>
    <key>CFBundleVersion</key>
    <string>${VERSION}</string>
  </dict>
</plist>
PLIST

  cat > "$PKG_ROOT/Applications/$APP_NAME.app/Contents/MacOS/$APP_NAME" <<'LAUNCHER'
#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
RES_DIR="$SCRIPT_DIR/../Resources"
APP_SCRIPT="$RES_DIR/fan_controller_ui.py"

if [ ! -f "$APP_SCRIPT" ]; then
  echo "Missing app script: $APP_SCRIPT" >&2
  exit 1
fi

if command -v python3 >/dev/null 2>&1; then
  PY_BIN="$(command -v python3)"
elif [ -x "/usr/local/bin/python3" ]; then
  PY_BIN="/usr/local/bin/python3"
elif [ -x "/opt/homebrew/bin/python3" ]; then
  PY_BIN="/opt/homebrew/bin/python3"
elif [ -x "/Library/Frameworks/Python.framework/Versions/3/bin/python3" ]; then
  PY_BIN="/Library/Frameworks/Python.framework/Versions/3/bin/python3"
elif [ -x "/Library/Frameworks/Python.framework/Versions/Current/bin/python3" ]; then
  PY_BIN="/Library/Frameworks/Python.framework/Versions/Current/bin/python3"
elif [ -x "/usr/bin/python3" ]; then
  PY_BIN="/usr/bin/python3"
else
  echo "Python3 executable not found. PATH=$PATH" >&2
  exit 1
fi

exec "$PY_BIN" "$APP_SCRIPT"
LAUNCHER

  chmod +x "$PKG_ROOT/Applications/$APP_NAME.app/Contents/MacOS/$APP_NAME"
  cp "$SCRIPT" "$PKG_ROOT/Applications/$APP_NAME.app/Contents/Resources/fan_controller_ui.py"
  cp "$PROJECT_DIR/fan_controller.py" "$PKG_ROOT/Applications/$APP_NAME.app/Contents/Resources/fan_controller.py"
  if [ -f "$PROJECT_DIR/fan_controller_config.json" ]; then
    cp "$PROJECT_DIR/fan_controller_config.json" "$PKG_ROOT/Applications/$APP_NAME.app/Contents/Resources/fan_controller_config.json"
  fi
  if [ -f "$PROJECT_DIR/com.m2max.fancontroller.plist" ]; then
    cp "$PROJECT_DIR/com.m2max.fancontroller.plist" "$PKG_ROOT/Applications/$APP_NAME.app/Contents/Resources/com.m2max.fancontroller.plist"
  fi
fi

if [ "$use_pyinstaller" = 1 ]; then
  if [ ! -d "$APP_BUNDLE" ]; then
    echo "Build failed: app bundle not found at $APP_BUNDLE"
    exit 1
  fi
  cp -R "$APP_BUNDLE" "$PKG_ROOT/Applications/"
else
  APP_BUNDLE="$PKG_ROOT/Applications/$APP_NAME.app"
fi

PKG_FILE="$OUTPUT_DIR/${APP_NAME}-${VERSION}.pkg"
DMG_FILE="$OUTPUT_DIR/${APP_NAME}-${VERSION}.dmg"

pkgbuild \
  --identifier "com.local.fancontroller" \
  --version "$VERSION" \
  --root "$PKG_ROOT" \
  --install-location / \
  "$PKG_FILE"

if hdiutil create -volname "$APP_NAME" -srcfolder "$PKG_ROOT/Applications/$APP_NAME.app" -ov -format UDZO "$DMG_FILE"; then
  :
else
  echo "Warning: DMG creation failed. pkg-only installer was created successfully."
fi

echo "Installer package generated:"
echo "  - $PKG_FILE"
if [ -f "$DMG_FILE" ]; then
  echo "  - $DMG_FILE"
fi
if [ "$use_pyinstaller" = 1 ]; then
  echo "Build mode: pyinstaller"
else
  echo "Build mode: fallback source bundle (requires system python3)"
  echo "Tip: use root privileges only for fan write mode in app runtime."
fi
echo "Install command: sudo installer -pkg \"$PKG_FILE\" -target /"
