#!/usr/bin/env python3
"""Lizenztexte der Fremdbestandteile in der Windows-EXE und der Mac-App.

    python packaging/drittlizenzen.py erzeugen [--ffmpeg ORDNER]   # vor PyInstaller
    python packaging/drittlizenzen.py pruefen                      # danach

erzeugen schreibt lzsync/ui/THIRD_PARTY_NOTICES.txt; PyInstaller nimmt die Datei mit lzsync/ui auf, und
die App zeigt sie hinter der Versionsnummer an. Sie gehört nicht ins Repo: Der Inhalt hängt davon ab, was
auf dem Baurechner installiert ist und mitgepackt werden kann.

pruefen liest die Liste der Dateien, die PyInstaller wirklich eingepackt hat, und bricht den Build ab,
wenn zu einer davon ein Hinweis fehlt.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.metadata as md
import os
import re
import sys
import sysconfig
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TEXTE = Path(__file__).resolve().parent / "lizenztexte"
ZIEL = REPO / "lzsync" / "ui" / "THIRD_PARTY_NOTICES.txt"
LIZENZDATEI = re.compile(r"(^|/)(licen[cs]e|copying|notice|copyright)[^/]*$|\.dist-info/licenses/", re.I)
KEIN_TEXT = {".py", ".pyc", ".pyi", ".so", ".pyd"}

# Pakete ohne Lizenzdatei im Wheel: Text aus dem Quell-Repo.
TEXT_AUS_REPO = {"pyobjc": "pyobjc.txt", "proxy-tools": "proxy_tools.txt"}

# Teile, die in einem Paket stecken, dessen Wheel ihren Lizenztext nicht enthält.
ZUSATZ = {"pywebview": [("Microsoft WebView2 SDK (nur Windows)", "BSD-3-Clause",
                         "https://www.nuget.org/packages/Microsoft.Web.WebView2", "webview2.txt")]}

# Bibliotheken außerhalb der Python-Pakete: Dateiname -> Eintrag.
PYTHON = "Python"
BIBLIOTHEKEN = [
    (r"python3?\d*\.dll|Python", PYTHON),
    (r"lib(ssl|crypto)[-.\d].*", PYTHON),       # Text in „Python: übernommene Software“
    (r"lib(mpdec|expat|ffi|z)[-.\d].*", PYTHON),
    (r"libbz2[-.\d].*", "bzip2"),
    (r"liblzma[-.\d].*", "XZ Utils (liblzma)"),
    (r"(lib)?(tcl|tk)\d.*", "Tcl/Tk"),
    (r"zlib\d.*\.dll", PYTHON),
    (r"libtommath[-.\d].*", "LibTomMath"),
    (r"lib(ncurses|panel|form|menu)w?[-.\d].*", "ncurses"),
    (r"(lib)?sqlite3[-.\d].*", "SQLite"),
    (r"ff(mpeg|probe)\.exe", "FFmpeg"),
    (r"(api-ms-win-|ucrtbase|vcruntime|msvcp).*\.dll", "Microsoft Visual C++ Runtime"),
]
WEITERE = [
    ("bzip2", "bzip2-1.0.6", "https://sourceware.org/bzip2/", "bzip2.txt"),
    ("XZ Utils (liblzma)", "0BSD", "https://tukaani.org/xz/", "xz.txt"),
    ("Tcl/Tk", "TCL", "https://www.tcl-lang.org/", "tcl-tk.txt"),
    ("LibTomMath", "Unlicense", "https://www.libtom.net/", "libtommath.txt"),
    ("ncurses", "X11", "https://invisible-island.net/ncurses/", "ncurses.txt"),
    ("SQLite", "gemeinfrei (Public Domain)", "https://sqlite.org/copyright.html", None),
    ("Microsoft Visual C++ Runtime", "Microsoft-Lizenz, weiterverteilbar (nur Windows)",
     "https://visualstudio.microsoft.com/license-terms/", None),
]

KOPF = """LZ Multicam Sync – Lizenzen von Drittanbietern / Third-party notices
Lars Zumpe Medienproduktion · https://github.com/larszu/lz-multicam-sync

Beim Bauen erzeugt mit packaging/drittlizenzen.py.

Diese Fremdbestandteile sind in dieser Fassung enthalten oder waren beim Bauen beteiligt. Für sie gelten
ihre eigenen Lizenzen.
These third-party components are contained in this build or were used to build it. They keep their own
licences.
"""


def schluessel(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def pakete() -> list[md.Distribution]:
    """Alles, was PyInstaller aus dieser Umgebung einpacken kann; lzsync selbst ist kein Fremdteil."""
    eindeutig = {schluessel(d.name): d for d in md.distributions() if schluessel(d.name) not in {"lzsync", "pip"}}
    return [eindeutig[n] for n in sorted(eindeutig)]


def lizenz_von(d: md.Distribution) -> str:
    kurz = d.metadata.get("License-Expression") or (d.metadata.get("License") or "").strip().split("\n")[0]
    if not kurz or kurz.startswith("Copyright") or len(kurz) > 160:
        klassen = [k.split(" :: ")[-1] for k in d.metadata.get_all("Classifier") or [] if k.startswith("License ::")]
        kurz = ", ".join(klassen)
    return kurz or "siehe Text"


def texte_von(d: md.Distribution) -> list[str]:
    texte = []
    for datei in sorted(d.files or [], key=str):
        pfad = Path(str(d.locate_file(datei)))
        if LIZENZDATEI.search(datei.as_posix()) and datei.suffix not in KEIN_TEXT and pfad.is_file():
            texte.append(lies(pfad))
    if not texte:
        name = schluessel(d.name)
        ersatz = next((t for n, t in TEXT_AUS_REPO.items() if name == n or name.startswith(n + "-")), None)
        if ersatz:
            texte.append(lies(TEXTE / ersatz))
    return [t for t in texte if t]


def lies(pfad: Path) -> str:
    return pfad.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").strip()


def python_lizenz() -> Path:
    for ordner in (Path(sysconfig.get_path("stdlib")), Path(sys.base_prefix)):
        if (ordner / "LICENSE.txt").is_file():
            return ordner / "LICENSE.txt"
    raise SystemExit("LICENSE.txt der Python-Installation nicht gefunden")


def erzeugen(ffmpeg: Path | None) -> str:
    eintraege, fehlt = [], []  # (Name, Lizenz, Quelle, [Texte])
    eintraege.append((f"{PYTHON} {sys.version.split()[0]}", "PSF-2.0", "https://www.python.org/", [lies(python_lizenz())]))
    eintraege.append(("Python: übernommene Software (OpenSSL, expat, libffi, zlib, libmpdec u. a.)", "siehe Text",
                      "https://docs.python.org/3.12/license.html", [lies(TEXTE / "python-incorporated.txt")]))
    eintraege.append(("Public Sans (Schrift)", "OFL-1.1", "https://github.com/uswds/public-sans",
                      [lies(REPO / "lzsync/ui/assets/OFL-public-sans.txt")]))
    if ffmpeg:
        # Der Ordner aus dem Archiv von gyan.dev; README.txt nennt Fassung, Bibliotheken und Quelltext.
        eintraege.append(("FFmpeg (ffmpeg.exe, ffprobe.exe, eigene Programme)", "GPL-3.0",
                          "https://www.gyan.dev/ffmpeg/builds/", [lies(ffmpeg / "README.txt"), lies(ffmpeg / "LICENSE")]))
    for name, lizenz, quelle, text in WEITERE:
        eintraege.append((name, lizenz, quelle, [lies(TEXTE / text)] if text else []))
    for d in pakete():
        texte = texte_von(d)
        if not texte:
            fehlt.append(f"{d.name} {d.version}: kein Lizenztext (TEXT_AUS_REPO ergänzen)")
        eintraege.append((f"{d.name} {d.version}", lizenz_von(d), f"https://pypi.org/project/{d.name}/", texte))
        for name, lizenz, quelle, text in ZUSATZ.get(schluessel(d.name), []):
            eintraege.append((name, lizenz, quelle, [lies(TEXTE / text)]))
    if fehlt:
        raise SystemExit("Lizenzhinweise fehlen (packaging/drittlizenzen.py):\n  " + "\n  ".join(fehlt))

    gruppen: dict[str, tuple[str, list[str]]] = {}  # gleiche Texte nur einmal
    for name, _, _, texte in eintraege:
        for text in texte:
            namen = gruppen.setdefault(hashlib.sha256(text.encode()).hexdigest(), (text, []))[1]
            if name not in namen:
                namen.append(name)
    linie = "=" * 78
    teile = [KOPF, linie, f"BESTANDTEILE / COMPONENTS ({len(eintraege)})", linie, ""]
    teile += [f"- {n} · {lizenz} · {quelle}" for n, lizenz, quelle, _ in eintraege]
    teile += ["", linie, "LIZENZTEXTE / LICENCE TEXTS", linie, ""]
    for text, namen in gruppen.values():
        teile += [f"----- {', '.join(namen)} -----", "", text, ""]
    return "\n".join(teile).rstrip() + "\n"


def eingepackt(build: Path) -> set[tuple[str, str]]:
    """(Name im Paket, Quelldatei) aus der Analysis von PyInstaller."""
    tocs = sorted(build.glob("*/Analysis-*.toc"))
    if not tocs:
        raise SystemExit(f"Keine Analysis-*.toc unter {build}: erst PyInstaller laufen lassen")
    gefunden: set[tuple[str, str]] = set()

    def sammeln(teil):
        if isinstance(teil, tuple) and len(teil) == 3 and all(isinstance(x, str) for x in teil):
            if teil[2] != "SYMLINK" and Path(teil[1]).is_absolute():
                gefunden.add((teil[0], teil[1]))
        elif isinstance(teil, (list, tuple)):
            for x in teil:
                sammeln(x)
    for toc in tocs:
        sammeln(ast.literal_eval(toc.read_text(encoding="utf-8")))
    return gefunden


def fehlende(dateien: set[tuple[str, str]], hinweise: str) -> list[str]:
    genannt = [zeile[2:] for zeile in hinweise.splitlines() if zeile.startswith("- ")]
    besitzer = {}  # Pfad relativ zu site-packages -> "Name Version"; d.name liest jedes Mal METADATA neu
    for d in md.distributions():
        kennung = "lzsync" if schluessel(d.name) == "lzsync" else f"{d.name} {d.version}"
        besitzer.update((os.path.normcase(str(datei)), kennung) for datei in d.files or [])
    pakete_in = {sysconfig.get_path("purelib"), sysconfig.get_path("platlib")}
    wurzeln = [os.path.join(os.path.normcase(w), "") for w in pakete_in | {os.path.realpath(p) for p in pakete_in}]
    stdlib = [Path(sysconfig.get_path("stdlib")).resolve(), Path(sys.base_prefix).resolve() / "DLLs"]
    fehlt = set()
    for _, quelle in dateien:
        norm = os.path.normcase(os.path.normpath(quelle))
        wurzel = next((w for w in wurzeln if norm.startswith(w)), None)
        pfad = Path(quelle).resolve()
        if wurzel:
            kennung = besitzer.get(norm[len(wurzel):])
            if kennung is None:
                fehlt.add(f"{quelle}: gehört zu keinem installierten Paket")
            elif kennung != "lzsync" and not any(g.startswith(f"{kennung} ·") for g in genannt):
                fehlt.add(kennung)
            continue
        name = pfad.name
        eintrag = next((e for muster, e in BIBLIOTHEKEN if re.fullmatch(muster, name, re.I)), None)
        if eintrag is None and (re.search(r"[/\\](tcl|tk)\d*[/\\\d.]", str(pfad)) or name.startswith("_tkinter")):
            eintrag = "Tcl/Tk"
        if eintrag is None and any(s in pfad.parents for s in stdlib):
            eintrag = PYTHON
        if eintrag is None and pfad.suffix == ".plist" and "Python.framework" in str(pfad):
            eintrag = PYTHON
        if eintrag is None and REPO in pfad.parents and pfad.suffix not in {".dll", ".exe", ".so", ".dylib", ".pyd"}:
            continue  # eigener Code und eigene Oberfläche
        if eintrag is None or not any(g.startswith(eintrag) for g in genannt):
            fehlt.add(f"{quelle}: {eintrag or 'unbekannte Herkunft'}")
    return sorted(fehlt)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="was", required=True)
    e = sub.add_parser("erzeugen")
    e.add_argument("--ffmpeg", type=Path, help="Ordner des mitgelieferten ffmpeg-Archivs")
    sub.add_parser("pruefen")
    a = p.parse_args(argv)
    if a.was == "erzeugen":
        ZIEL.write_text(erzeugen(a.ffmpeg), encoding="utf-8", newline="\n")
        print(f"{ZIEL.name}: {ZIEL.stat().st_size // 1024} KiB")
        return
    if not ZIEL.is_file():
        raise SystemExit(f"{ZIEL} fehlt: erst erzeugen")
    dateien = eingepackt(REPO / "build")
    if not any(Path(q).name == ZIEL.name for _, q in dateien):
        raise SystemExit(f"{ZIEL.name} ist nicht im Paket")
    if fehlt := fehlende(dateien, ZIEL.read_text(encoding="utf-8")):
        raise SystemExit("Lizenzhinweise fehlen (packaging/drittlizenzen.py):\n  " + "\n  ".join(fehlt))
    print(f"Lizenzhinweise vollständig, {len(dateien)} eingepackte Dateien geprüft")


if __name__ == "__main__":
    main()
