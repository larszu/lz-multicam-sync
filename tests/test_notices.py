"""Third-party notices: every bundled part is named with its licence text, and a gap stops the build."""
import importlib.metadata as md
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("drittlizenzen", ROOT / "packaging/drittlizenzen.py")
dl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dl)


@pytest.fixture(scope="module")
def notices():
    return dl.erzeugen(None)


def test_notices_name_every_part_with_its_text(notices):
    for part in (f"numpy {md.version('numpy')}", f"scipy {md.version('scipy')}", f"Python {sys.version.split()[0]}",
                 "Public Sans", "Tcl/Tk", "bzip2"):
        assert f"\n- {part}" in notices, part
    for text in ("SIL OPEN FONT LICENSE", "PYTHON SOFTWARE FOUNDATION LICENSE", "Regents of the University of"):
        assert text in notices


def test_windows_notices_carry_the_ffmpeg_licence(tmp_path):
    (tmp_path / "README.txt").write_text("Source Code: https://example.org/commit/1", encoding="utf-8")
    (tmp_path / "LICENSE").write_text("GNU GENERAL PUBLIC LICENSE", encoding="utf-8")
    text = dl.erzeugen(tmp_path)
    assert "- FFmpeg" in text and "GNU GENERAL PUBLIC LICENSE" in text and "https://example.org/commit/1" in text


def test_a_package_without_licence_text_stops_the_build(monkeypatch):
    monkeypatch.setattr(dl, "texte_von", lambda d: [])
    with pytest.raises(SystemExit, match="numpy .*kein Lizenztext"):
        dl.erzeugen(None)


def test_a_bundled_file_without_notice_is_reported(notices, tmp_path):
    import numpy
    numpy_file = ("numpy", numpy.__file__)
    assert dl.fehlende({numpy_file, ("struct", __import__("struct").__file__)}, notices) == []
    assert dl.fehlende({numpy_file}, "") == [f"numpy {md.version('numpy')}"]
    foreign = tmp_path / "libfremd.1.dylib"
    assert "unbekannte Herkunft" in dl.fehlende({("libfremd.1.dylib", str(foreign))}, notices)[0]
    ffmpeg = ("ffmpeg.exe", str(ROOT / "ffmpeg.exe"))
    assert "FFmpeg" in dl.fehlende({ffmpeg}, notices)[0]


def test_both_builds_write_and_check_the_notices():
    for script in ("packaging/build_mac.sh", ".github/workflows/release.yml"):
        text = (ROOT / script).read_text(encoding="utf-8")
        write, build, check = (text.index(s) for s in ("drittlizenzen.py erzeugen", "--windowed", "drittlizenzen.py pruefen"))
        assert write < build < check, script


def test_the_window_shows_the_notices():
    assert 'id="upd-notices"' in (ROOT / "lzsync/ui/index.html").read_text(encoding="utf-8")
    assert "api().notices()" in (ROOT / "lzsync/ui/app.js").read_text(encoding="utf-8")
