"""App updates in three separate steps: check, download, open.

Nothing is fetched or replaced without a click. The packages are unsigned, so
the app never swaps itself: it downloads the package for exactly this system,
compares size and SHA-256 with what GitHub recorded at upload, and hands it
over. The installed version stays as it is until the new one is put in place.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

from . import __version__

REPO = "larszu/lz-multicam-sync"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"
FILES = f"https://github.com/{REPO}/releases/download/"


class Offline(Exception):
    pass


@dataclass
class Package:
    name: str
    url: str
    size: int
    sha256: str


@dataclass
class Release:
    version: str
    published: str
    notes: str
    package: Package | None
    reason: str = ""  # why there is no package for this computer


def _numbers(v: str) -> tuple[int, ...] | None:
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", v.strip())
    return tuple(map(int, m.groups())) if m else None


def newer(candidate: str, installed: str) -> bool:
    a, b = _numbers(candidate), _numbers(installed)
    return bool(a and b and a > b)


def package_name(version: str, system: str | None = None, machine: str | None = None) -> str | None:
    """File name as release.yml builds it – None where no package is built."""
    system, machine = system or sys.platform, (machine or platform.machine()).lower()
    if system == "darwin" and machine == "arm64":
        return f"LZ-Multicam-Sync-{version}-macOS-arm64.dmg"
    if system == "win32" and machine in ("amd64", "x86_64", "arm64"):  # Windows on ARM runs the x64 build
        return f"LZ-Multicam-Sync-{version}.exe"
    return None


def parse_release(data: dict, system: str | None = None, machine: str | None = None) -> Release:
    tag = str(data.get("tag_name") or "")
    if _numbers(tag) is None or data.get("draft") or data.get("prerelease"):
        raise ValueError(f"Unerwartete Veröffentlichung „{tag}“")
    version = tag.lstrip("v")
    want = package_name(version, system, machine)
    rel = Release(version, str(data.get("published_at") or "")[:10], str(data.get("body") or "").strip(), None)
    asset = next((a for a in data.get("assets") or [] if a.get("name") == want), None) if want else None
    if want is None:
        rel.reason = "Für dieses System gibt es kein fertiges Paket."
    elif asset is None:
        rel.reason = f"Das Paket {want} fehlt in dieser Veröffentlichung."
    else:
        digest = re.fullmatch(r"sha256:([0-9a-f]{64})", str(asset.get("digest") or ""))
        url = str(asset.get("browser_download_url") or "")
        if not digest:
            rel.reason = "Zu diesem Paket fehlt die Prüfsumme."
        elif url != f"{FILES}{tag}/{want}":
            rel.reason = "Die Downloadadresse gehört nicht zu dieser Veröffentlichung."
        else:
            rel.package = Package(want, url, int(asset["size"]), digest.group(1))
    return rel


def _open(url: str, timeout: float = 15):
    ctx = ssl.create_default_context()
    if sys.platform == "darwin":  # a packaged Python on macOS has no certificate store of its own
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            pass
    req = urllib.request.Request(url, headers={"User-Agent": "lz-multicam-sync", "Accept": "application/vnd.github+json, */*"})
    try:
        return urllib.request.urlopen(req, timeout=timeout, context=ctx)
    except urllib.error.HTTPError as e:
        raise ValueError(f"GitHub antwortet mit Fehler {e.code}") from None
    except (urllib.error.URLError, OSError) as e:
        if isinstance(getattr(e, "reason", None), ssl.SSLError):
            raise ValueError(f"Verbindung nicht vertrauenswürdig: {e.reason}") from None
        raise Offline() from None


def check(installed: str = __version__, opener=_open) -> dict:
    """state: available | current | offline | failed. Downloads nothing."""
    base = dict(installed=installed, page=PAGE)
    try:
        with opener(API) as r:
            rel = parse_release(json.loads(r.read(2_000_000)))
    except Offline:
        return dict(base, state="offline")
    except Exception as e:
        return dict(base, state="failed", error=str(e))
    return dict(base, state="available" if newer(rel.version, installed) else "current", **asdict(rel))


def download(pkg: Package, folder: str | Path, progress=lambda done, total: None, cancelled=lambda: False, opener=_open) -> Path:
    """Into a .part file first; only a complete and matching package gets its name."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target, part = folder / pkg.name, folder / (pkg.name + ".part")
    if target.exists() and _sha256(target) == pkg.sha256:
        return target
    h, done = hashlib.sha256(), 0
    try:
        with opener(pkg.url, 30) as r, open(part, "wb") as f:
            while block := r.read(1 << 18):
                if cancelled():
                    raise InterruptedError("Download abgebrochen")
                f.write(block)
                h.update(block)
                done += len(block)
                if done > pkg.size:
                    break
                progress(done, pkg.size)
        if done != pkg.size or h.hexdigest() != pkg.sha256:
            raise ValueError("Die geladene Datei stimmt nicht mit der Veröffentlichung überein und wurde verworfen.")
        os.replace(part, target)
    except (Offline, TimeoutError, ConnectionError):
        raise ValueError("Die Verbindung ist abgebrochen. Bitte erneut laden.") from None
    finally:
        part.unlink(missing_ok=True)
    return target


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def hand_over(path: str | Path, pkg: Package) -> None:
    """Opens the disk image or shows the EXE – after checking the file once more."""
    path = Path(path)
    if not path.exists() or _sha256(path) != pkg.sha256:
        raise ValueError("Die Datei wurde nach dem Laden verändert oder gelöscht. Bitte erneut laden.")
    if sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=True)
    elif os.name == "nt":
        subprocess.run(["explorer", "/select,", os.path.normpath(path)])
    else:
        subprocess.run(["xdg-open", str(path.parent)])
