"""Check, download and open are separate; nothing wrong ever reaches the user's folder."""
import hashlib
import io
import json

import pytest

from lzsync import updates

DATA = b"new version" * 1000
SHA = hashlib.sha256(DATA).hexdigest()


def release(tag="v0.6.0", **over):
    v = tag[1:]
    names = [f"LZ-Multicam-Sync-{v}-macOS-arm64.dmg", f"LZ-Multicam-Sync-{v}.exe"]
    assets = [dict({"name": n, "size": len(DATA), "digest": "sha256:" + SHA, "browser_download_url": f"{updates.FILES}{tag}/{n}"}, **over)
              for n in names]
    return {"tag_name": tag, "published_at": "2026-12-22T10:00:00Z", "body": "Neu", "assets": assets}


def serve(content):
    seen = []

    def opener(url, timeout=0):
        seen.append(url)
        if isinstance(content, Exception):
            raise content
        return io.BytesIO(content if isinstance(content, bytes) else json.dumps(content).encode())
    opener.seen = seen
    return opener


def test_states():
    op = serve(release())
    r = updates.check("0.5.0", op)
    assert (r["state"], r["version"], r["published"], r["notes"]) == ("available", "0.6.0", "2026-12-22", "Neu")
    assert op.seen == [updates.API]  # looking never downloads
    assert updates.check("0.6.0", serve(release()))["state"] == "current"
    assert updates.check("0.7.0", serve(release()))["state"] == "current"  # no way back by accident
    assert updates.check("0.5.0", serve(updates.Offline()))["state"] == "offline"
    bad = updates.check("0.5.0", serve(b"<html>"))
    assert bad["state"] == "failed" and bad["error"]


def test_version_order_is_numeric():
    assert updates.newer("0.10.0", "0.9.0") and not updates.newer("0.9.0", "0.10.0")
    assert not updates.newer("murks", "0.5.0")


@pytest.mark.parametrize("system,machine,name", [
    ("darwin", "arm64", "LZ-Multicam-Sync-0.6.0-macOS-arm64.dmg"), ("win32", "AMD64", "LZ-Multicam-Sync-0.6.0.exe"),
    ("win32", "ARM64", "LZ-Multicam-Sync-0.6.0.exe"), ("darwin", "x86_64", None), ("linux", "x86_64", None)])
def test_package_for_this_system_only(system, machine, name):
    r = updates.parse_release(release(), system, machine)
    assert (r.package.name if r.package else None) == name
    assert bool(r.reason) == (name is None)


def test_names_match_what_the_release_builds():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    assert '--name "LZ-Multicam-Sync-$v"' in (root / ".github/workflows/release.yml").read_text(encoding="utf-8")
    assert 'LZ-Multicam-Sync-$VER-macOS-$(uname -m).dmg' in (root / "packaging/build_mac.sh").read_text(encoding="utf-8")


@pytest.mark.parametrize("over,word", [({"digest": None}, "Prüfsumme"), ({"digest": "md5:1"}, "Prüfsumme"),
                                       ({"browser_download_url": "https://example.com/x.dmg"}, "Downloadadresse"),
                                       ({"name": "anderes.dmg"}, "fehlt")])
def test_package_without_proof_is_refused(over, word):
    r = updates.parse_release(release(**over), "darwin", "arm64")
    assert r.package is None and word in r.reason


def pkg():
    return updates.parse_release(release(), "darwin", "arm64").package


def test_download_is_checked_and_named_last(tmp_path):
    steps = []
    f = updates.download(pkg(), tmp_path, lambda d, t: steps.append((d, t)), opener=serve(DATA))
    assert f.read_bytes() == DATA and steps[-1] == (len(DATA), len(DATA))
    again = serve(updates.Offline())
    assert updates.download(pkg(), tmp_path, opener=again) == f and not again.seen  # already there and intact


@pytest.mark.parametrize("content", [DATA[:-1], DATA + b"x", b"X" + DATA[1:]])
def test_wrong_file_is_thrown_away(tmp_path, content):
    with pytest.raises(ValueError, match="verworfen"):
        updates.download(pkg(), tmp_path, opener=serve(content))
    assert list(tmp_path.iterdir()) == []


def test_cancel_and_lost_connection_leave_nothing(tmp_path):
    with pytest.raises(InterruptedError):
        updates.download(pkg(), tmp_path, cancelled=lambda: True, opener=serve(DATA))
    with pytest.raises(ValueError, match="Verbindung"):
        updates.download(pkg(), tmp_path, opener=serve(ConnectionResetError()))
    assert list(tmp_path.iterdir()) == []


def test_changed_file_is_not_opened(tmp_path, monkeypatch):
    monkeypatch.setattr(updates.subprocess, "run", lambda *a, **k: pytest.fail("opened"))
    f = updates.download(pkg(), tmp_path, opener=serve(DATA))
    f.write_bytes(b"changed")
    with pytest.raises(ValueError, match="verändert"):
        updates.hand_over(f, pkg())
