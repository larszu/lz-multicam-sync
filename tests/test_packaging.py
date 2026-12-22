"""Both packages carry the app icon from larszu/lz-icons."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_icon_files_are_real_icons():
    assert (ROOT / "packaging/icon.icns").read_bytes()[:4] == b"icns"
    assert (ROOT / "packaging/icon.ico").read_bytes()[:4] == b"\0\0\1\0"


def test_both_builds_use_the_icon():
    assert "--icon packaging/icon.icns" in (ROOT / "packaging/build_mac.sh").read_text(encoding="utf-8")
    assert "--icon packaging/icon.ico" in (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")


def test_mac_build_writes_the_version_into_the_bundle():
    """Ohne plutil-Schritt steht 0.0.0 im App-Bundle, obwohl die DMG die Version traegt."""
    skript = (ROOT / "packaging/build_mac.sh").read_text(encoding="utf-8")
    assert 'plutil -replace CFBundleShortVersionString -string "$VER"' in skript
    assert 'plutil -replace CFBundleVersion -string "$VER"' in skript


def test_mac_build_signs_and_notarizes():
    """Ohne Developer ID warnt Gatekeeper auf jedem fremden Mac."""
    skript = (ROOT / "packaging/build_mac.sh").read_text(encoding="utf-8")
    assert ". packaging/mac-signieren.sh" in skript
    assert 'lz_signiere "dist/LZ Multicam Sync.app" packaging/entitlements.mac.plist' in skript
    assert "lz_notarisiere" in skript
    # Signiert wird nach dem plutil-Schritt: andersherum braeche das Aendern der
    # Info.plist die frische Signatur wieder auf.
    assert skript.index("plutil -replace CFBundleVersion") < skript.index("lz_signiere")


def test_mac_signing_passes_the_secrets():
    lauf = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    for name in ("MAC_CERT_P12_BASE64", "MAC_CERT_PASSWORD", "APPLE_API_KEY_P8_BASE64",
                 "APPLE_API_KEY_ID", "APPLE_API_ISSUER"):
        assert name in lauf, name


def test_entitlements_are_a_valid_plist():
    import plistlib
    rechte = plistlib.loads((ROOT / "packaging/entitlements.mac.plist").read_bytes())
    assert rechte["com.apple.security.cs.allow-jit"] is True
