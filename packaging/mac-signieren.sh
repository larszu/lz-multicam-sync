#!/bin/sh
# Signiert ein macOS-App-Bundle mit der Developer ID und notarisiert es - aber nur, wenn
# der vollstaendige Satz Secrets gesetzt ist. Sonst wird ad hoc signiert und weitergebaut;
# dieses Skript bricht einen Bau nie wegen fehlender Zertifikate ab.
#
# Gedacht fuer Builds ohne electron-builder (PyInstaller, Rust). Fuer electron-builder gibt es
# electron-builder-signierung.cjs. Quelle und Doku: lz-lizenz/docs/signierung.md
#
# Erwartete Umgebung (Namen wie in docs/signierung.md):
#   MAC_CERT_P12_BASE64      Developer-ID-Zertifikat samt Schluessel, .p12 in base64
#   MAC_CERT_PASSWORD        Passwort der .p12
#   APPLE_API_KEY_P8_BASE64  App-Store-Connect-Schluessel .p8 in base64
#   APPLE_API_KEY_ID         Key ID
#   APPLE_API_ISSUER         Issuer ID
#
# Aufruf:
#   . packaging/mac-signieren.sh                 # richtet ein, setzt LZ_SIGNIERT
#   lz_signiere "dist/Meine App.app" [entitlements.plist]
#   lz_notarisiere "release/Meine-App.dmg"       # notarisiert und heftet an
set -eu

LZ_SIGNIERT=0
LZ_SIGNIER_ORDNER=
LZ_IDENTITAET=

if [ -n "${MAC_CERT_P12_BASE64:-}" ] && [ -n "${MAC_CERT_PASSWORD:-}" ] \
   && [ -n "${APPLE_API_KEY_P8_BASE64:-}" ] && [ -n "${APPLE_API_KEY_ID:-}" ] \
   && [ -n "${APPLE_API_ISSUER:-}" ]; then
  umask 077
  LZ_SIGNIER_ORDNER=$(mktemp -d)
  LZ_SCHLUESSELBUND="$LZ_SIGNIER_ORDNER/bau.keychain-db"

  lz_aufraeumen() {
    security delete-keychain "$LZ_SCHLUESSELBUND" >/dev/null 2>&1 || true
    rm -rf "$LZ_SIGNIER_ORDNER"
  }
  trap lz_aufraeumen EXIT

  printf '%s' "$MAC_CERT_P12_BASE64" | tr -d '[:space:]' | base64 -D > "$LZ_SIGNIER_ORDNER/zert.p12"
  printf '%s' "$APPLE_API_KEY_P8_BASE64" | tr -d '[:space:]' | base64 -D > "$LZ_SIGNIER_ORDNER/schluessel.p8"

  # Eigener Schluesselbund: das Zertifikat landet nie im Anmeldebund des Laeufers.
  LZ_BUNDPASS=$(openssl rand -hex 32)
  security create-keychain -p "$LZ_BUNDPASS" "$LZ_SCHLUESSELBUND"
  security unlock-keychain -p "$LZ_BUNDPASS" "$LZ_SCHLUESSELBUND"
  # shellcheck disable=SC2046
  security list-keychains -d user -s "$LZ_SCHLUESSELBUND" $(security list-keychains -d user | tr -d '"')
  security import "$LZ_SIGNIER_ORDNER/zert.p12" -k "$LZ_SCHLUESSELBUND" -P "$MAC_CERT_PASSWORD" -T /usr/bin/codesign
  security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$LZ_BUNDPASS" "$LZ_SCHLUESSELBUND" >/dev/null

  # Den Namen der Identitaet aus dem Bund lesen, statt ihn als weiteres Secret zu fuehren.
  LZ_IDENTITAET=$(security find-identity -v -p codesigning "$LZ_SCHLUESSELBUND" \
    | sed -n 's/.*"\(Developer ID Application: [^"]*\)".*/\1/p' | head -1)

  unset LZ_BUNDPASS MAC_CERT_PASSWORD MAC_CERT_P12_BASE64 APPLE_API_KEY_P8_BASE64

  if [ -z "$LZ_IDENTITAET" ]; then
    echo "FEHLER: In der .p12 steckt kein \"Developer ID Application\"." >&2
    exit 1
  fi
  LZ_SIGNIERT=1
  echo "macOS: $LZ_IDENTITAET, Notarisierung mit notarytool"
else
  echo "macOS: kein vollstaendiger Satz Signier-Secrets - ad hoc signiert, nicht notarisiert"
fi

# lz_signiere <app-bundle> [entitlements.plist]
lz_signiere() {
  _app=$1
  _rechte=${2:-}
  if [ "$LZ_SIGNIERT" = 1 ]; then
    set -- --options runtime --timestamp --keychain "$LZ_SCHLUESSELBUND" --sign "$LZ_IDENTITAET"
    [ -n "$_rechte" ] && set -- "$@" --entitlements "$_rechte"
    # Erst alles Eingebettete, dann das Bundle; --deep ist dafuer abgekuendigt.
    # Von innen nach aussen: wer ein Framework signiert, bevor dessen Inhalt dran war,
    # bricht die Signatur des Frameworks wieder auf. Deshalb nach Tiefe absteigend.
    find "$_app/Contents" -type f \( -perm -u+x -o -name '*.dylib' -o -name '*.so' \) -print 2>/dev/null \
      | awk -F/ '{ print NF "\t" $0 }' | sort -rn | cut -f2- \
      | while IFS= read -r _datei; do
          if file "$_datei" | grep -q 'Mach-O'; then
            codesign --force "$@" "$_datei"
          fi
        done
    codesign --force "$@" "$_app"
    # --deep beim Pruefen ist in Ordnung und noetig: es geht die eben signierten Teile durch.
    codesign --verify --deep --strict --verbose=2 "$_app"
  else
    codesign --force --deep --sign - --timestamp=none "$_app"
    codesign --verify --deep --strict "$_app"
  fi
}

# lz_notarisiere <datei zum einreichen> [datei zum anheften, sonst dieselbe]
lz_notarisiere() {
  [ "$LZ_SIGNIERT" = 1 ] || { echo "Notarisierung uebersprungen (ad hoc signiert)"; return 0; }
  _einreichen=$1
  _anheften=${2:-$1}
  xcrun notarytool submit "$_einreichen" \
    --key "$LZ_SIGNIER_ORDNER/schluessel.p8" \
    --key-id "$APPLE_API_KEY_ID" --issuer "$APPLE_API_ISSUER" --wait
  xcrun stapler staple "$_anheften"
  xcrun stapler validate "$_anheften"
}
