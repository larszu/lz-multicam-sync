#!/bin/sh
# Builds "LZ Multicam Sync.app" and a DMG into dist/. Run from the repo root.
set -e
PY=${PY:-.venv/bin/python}
VER=$($PY -c "import lzsync; print(lzsync.__version__)")
rm -rf build dist
$PY packaging/drittlizenzen.py erzeugen
$PY -m PyInstaller --noconfirm --windowed --name "LZ Multicam Sync" \
  --icon packaging/icon.icns --osx-bundle-identifier de.zumpelars.lzsync \
  --add-data "lzsync/ui:lzsync/ui" --collect-submodules lzsync --collect-submodules webview \
  packaging/entry.py
$PY packaging/drittlizenzen.py pruefen
# PyInstaller schreibt ohne diese Angabe 0.0.0 in das Bundle.
PLIST="dist/LZ Multicam Sync.app/Contents/Info.plist"
plutil -replace CFBundleShortVersionString -string "$VER" "$PLIST"
plutil -replace CFBundleVersion -string "$VER" "$PLIST"

mkdir -p dist/dmg
cp -R "dist/LZ Multicam Sync.app" dist/dmg/
ln -s /Applications dist/dmg/Programme
hdiutil create -volname "LZ Multicam Sync $VER" -srcfolder dist/dmg -ov -format UDZO \
  "dist/LZ-Multicam-Sync-$VER-macOS-$(uname -m).dmg"
rm -rf dist/dmg
