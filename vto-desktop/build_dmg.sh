#!/usr/bin/env bash
# Build VTO.app and a VTO.dmg on macOS.
#
# Prerequisites (run once, Python 3.11 — see .python-version):
#   python3.11 -m venv .venv && source .venv/bin/activate
#   python -m pip install -r requirements-build.txt -c constraints.txt
#   # optional nicer DMG layout:  brew install create-dmg
#
# Then:  ./build_dmg.sh
set -euo pipefail
cd "$(dirname "$0")"

APP_NAME="VTO"
DIST="dist"
PYTHON="${PYTHON:-python}"

echo "==> Cleaning previous build"
rm -rf build "$DIST" "${APP_NAME}.dmg"

echo "==> Building ${APP_NAME}.app with PyInstaller"
"$PYTHON" -m PyInstaller vto.spec --noconfirm

APP_PATH="${DIST}/${APP_NAME}.app"
if [ ! -d "$APP_PATH" ]; then
  echo "ERROR: ${APP_PATH} was not produced." >&2
  exit 1
fi

echo "==> Self-test of the bundled app (all dependencies present?)"
"${APP_PATH}/Contents/MacOS/${APP_NAME}" --self-test selftest.json

echo "==> Startup test of the bundled app (main window + 120 fps capture to file)"
"${APP_PATH}/Contents/MacOS/${APP_NAME}" --smoke-test startup.json

echo "==> Creating ${APP_NAME}.dmg"
if command -v create-dmg >/dev/null 2>&1; then
  create-dmg \
    --volname "${APP_NAME}" \
    --window-size 540 360 \
    --icon-size 96 \
    --icon "${APP_NAME}.app" 140 170 \
    --app-drop-link 400 170 \
    "${APP_NAME}.dmg" \
    "$APP_PATH"
else
  echo "   (create-dmg not found; using hdiutil fallback)"
  STAGING="$(mktemp -d)"
  cp -R "$APP_PATH" "$STAGING/"
  ln -s /Applications "$STAGING/Applications"
  hdiutil create -volname "${APP_NAME}" -srcfolder "$STAGING" \
    -ov -format UDZO "${APP_NAME}.dmg"
  rm -rf "$STAGING"
fi

echo "==> Done: $(pwd)/${APP_NAME}.dmg"
echo "Note: this build is unsigned. On first launch, right-click the app -> Open,"
echo "or run: xattr -dr com.apple.quarantine \"/Applications/${APP_NAME}.app\""
