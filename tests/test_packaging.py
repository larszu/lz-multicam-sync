"""Both packages carry the app icon from larszu/lz-icons."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_icon_files_are_real_icons():
    assert (ROOT / "packaging/icon.icns").read_bytes()[:4] == b"icns"
    assert (ROOT / "packaging/icon.ico").read_bytes()[:4] == b"\0\0\1\0"


def test_both_builds_use_the_icon():
    assert "--icon packaging/icon.icns" in (ROOT / "packaging/build_mac.sh").read_text(encoding="utf-8")
    assert "--icon packaging/icon.ico" in (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
