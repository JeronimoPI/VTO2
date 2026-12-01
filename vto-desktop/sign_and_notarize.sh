#!/usr/bin/env bash
# Optional: sign + notarize + staple VTO.app and VTO.dmg on macOS.
#
# This script runs in CI only when the signing secrets are present. Without them
# the workflow ships an UNSIGNED app (right-click -> Open on first launch).
#
# Required secrets (set in GitHub -> Settings -> Secrets and variables -> Actions):
#   MACOS_CERT_P12        base64 of your "Developer ID Application" .p12
#   MACOS_CERT_PASSWORD   password of that .p12
#   MACOS_SIGN_IDENTITY   e.g. "Developer ID Application: Your Name (TEAMID)"
#   AC_APPLE_ID           Apple ID email used for notarization
#   AC_PASSWORD           app-specific password for that Apple ID
#   AC_TEAM_ID            your 10-char Apple Developer Team ID
set -euo pipefail
cd "$(dirname "$0")"

APP_NAME="VTO"
APP_PATH="dist/${APP_NAME}.app"
DMG_PATH="${APP_NAME}.dmg"
KEYCHAIN="build.keychain"
KEYCHAIN_PASSWORD="ci-temp-$(date +%s)"

echo "==> Creating temporary keychain"
security create-keychain -p "$KEYCHAIN_PASSWORD" "$KEYCHAIN"
security set-keychain-settings -lut 21600 "$KEYCHAIN"
security unlock-keychain -p "$KEYCHAIN_PASSWORD" "$KEYCHAIN"

echo "==> Importing signing certificate"
echo "$MACOS_CERT_P12" | base64 --decode > cert.p12
security import cert.p12 -k "$KEYCHAIN" -P "$MACOS_CERT_PASSWORD" \
  -T /usr/bin/codesign -T /usr/bin/security
security set-key-partition-list -S apple-tool:,apple:,codesign: \
  -s -k "$KEYCHAIN_PASSWORD" "$KEYCHAIN"
security list-keychains -d user -s "$KEYCHAIN" $(security list-keychains -d user | tr -d '"')
rm -f cert.p12

echo "==> Signing ${APP_PATH} (hardened runtime)"
codesign --force --deep --options runtime --timestamp \
  --sign "$MACOS_SIGN_IDENTITY" "$APP_PATH"
codesign --verify --deep --strict --verbose=2 "$APP_PATH"

echo "==> Rebuilding signed ${DMG_PATH}"
rm -f "$DMG_PATH"
STAGING="$(mktemp -d)"
cp -R "$APP_PATH" "$STAGING/"
ln -s /Applications "$STAGING/Applications"
hdiutil create -volname "$APP_NAME" -srcfolder "$STAGING" -ov -format UDZO "$DMG_PATH"
rm -rf "$STAGING"
codesign --force --timestamp --sign "$MACOS_SIGN_IDENTITY" "$DMG_PATH"

echo "==> Notarizing ${DMG_PATH}"
xcrun notarytool submit "$DMG_PATH" \
  --apple-id "$AC_APPLE_ID" \
  --password "$AC_PASSWORD" \
  --team-id "$AC_TEAM_ID" \
  --wait

echo "==> Stapling ticket"
xcrun stapler staple "$DMG_PATH"
xcrun stapler staple "$APP_PATH" || true

echo "==> Signed, notarized and stapled: ${DMG_PATH}"
