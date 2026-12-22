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

# Signieren vor dem Packen; die Version steht zu diesem Zeitpunkt schon in der plist,
# denn ein spaeteres plutil -replace wuerde die frische Signatur wieder aufbrechen.
# Ohne vollstaendigen Satz Secrets wird ad hoc signiert und weitergebaut.
. packaging/mac-signieren.sh
lz_signiere "dist/LZ Multicam Sync.app" packaging/entitlements.mac.plist

mkdir -p dist/dmg
cp -R "dist/LZ Multicam Sync.app" dist/dmg/
ln -s /Applications dist/dmg/Programme
DMG="dist/LZ-Multicam-Sync-$VER-macOS-$(uname -m).dmg"
hdiutil create -volname "LZ Multicam Sync $VER" -srcfolder dist/dmg -ov -format UDZO "$DMG"
rm -rf dist/dmg

# Eingereicht und geheftet wird die DMG; das Bundle darin ist schon signiert.
lz_notarisiere "$DMG" "$DMG"
