#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_NAME="Terminal Wallpaper Manager"
DIST_DIR="$ROOT_DIR/dist"
BUILD_DIR="$ROOT_DIR/build"
STAGING_DIR="$BUILD_DIR/dmg-root"
BACKGROUND_PATH="$ROOT_DIR/resources/dmg-background.png"
ICON_PATH="$ROOT_DIR/resources/icon.icns"

PYTHON_BIN="${PYTHON_BIN:-python3}"
VERSION="$(
  cd "$ROOT_DIR" &&
  "$PYTHON_BIN" - <<'PY'
from twm import __version__
print(__version__)
PY
)"
DMG_PATH="$DIST_DIR/Terminal-Wallpaper-Manager-${VERSION}.dmg"

cd "$ROOT_DIR"

rm -rf "$BUILD_DIR" "$DIST_DIR"

"$PYTHON_BIN" setup_app.py py2app

APP_PATH="$DIST_DIR/${APP_NAME}.app"
if [[ ! -d "$APP_PATH" ]]; then
  echo "Expected app bundle not found: $APP_PATH" >&2
  exit 1
fi

mkdir -p "$STAGING_DIR"
cp -R "$APP_PATH" "$STAGING_DIR/"
ln -s /Applications "$STAGING_DIR/Applications"
rm -f "$DMG_PATH"

if command -v create-dmg >/dev/null 2>&1; then
  CREATE_DMG_ARGS=(
    --no-internet-enable
    --volname "$APP_NAME"
    --window-pos 120 120
    --window-size 960 640
    --icon-size 128
    --icon "${APP_NAME}.app" 240 300
    --hide-extension "${APP_NAME}.app"
    --app-drop-link 720 300
  )

  if [[ -f "$ICON_PATH" ]]; then
    CREATE_DMG_ARGS+=(--volicon "$ICON_PATH")
  fi

  if [[ -f "$BACKGROUND_PATH" ]]; then
    CREATE_DMG_ARGS+=(--background "$BACKGROUND_PATH")
  fi

  create-dmg "${CREATE_DMG_ARGS[@]}" "$DMG_PATH" "$STAGING_DIR"
else
  echo "create-dmg not found, falling back to hdiutil." >&2
  hdiutil create \
    -volname "$APP_NAME" \
    -srcfolder "$STAGING_DIR" \
    -ov \
    -format UDZO \
    "$DMG_PATH"
fi

echo "Created DMG: $DMG_PATH"
