"""Finished edit -> which camera is on air when, and how much each one was used.

Reads the programme of an FCPXML (.fcpxml, .fcpxmld, zipped) or a CMX3600 EDL.
What counts is the picture the viewer sees: with several video layers the
topmost enabled one wins, titles, generators and stills (a logo in the corner)
do not hide a camera, and neighbouring pieces of the same camera are one block – a jump cut inside one
camera is no change of camera. A transition counts as a cut at its edit point.
"""
from __future__ import annotations

import csv
import json
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path, PurePosixPath

from .fcpxml_io import device_of, parse, rt, src_to_path
from .timecode import natural_key

RATES = {"23.976": Fraction(24000, 1001), "23.98": Fraction(24000, 1001), "29.97": Fraction(30000, 1001),
         "47.952": Fraction(48000, 1001), "47.95": Fraction(48000, 1001),
         "59.94": Fraction(60000, 1001), "119.88": Fraction(120000, 1001)}


@dataclass
class Cut:
    start: float  # seconds from the programme start
    duration: float
    camera: str
    clip: str


@dataclass
class CutList:
    title: str
    fps: Fraction
    tc_start: Fraction  # programme start as seconds of timecode
    duration: float
    cuts: list[Cut]
    known: list[str] = field(default_factory=list)  # every camera in the project, used or not
    drop: bool = False


@dataclass
class _Seg:
    start: Fraction
    end: Fraction
    lane: tuple[int, ...]
    camera: str
    clip: str


def fps_of(text: str) -> Fraction:
    text = str(text).strip().replace(",", ".")
    f = RATES.get(text) or Fraction(text)
    if f <= 0:
        raise ValueError(f"Bildrate {text} ist nicht möglich")
    return f


def tc_string(seconds: float, fps: Fraction, drop: bool = False) -> str:
    n = round(fps)
    f = round(Fraction(seconds) * fps)
    sep = ":"
    if drop and n in (30, 60):
        d, sep = n // 15, ";"
        ten, rest = divmod(f, n * 600 - 9 * d)
        f += 9 * d * ten + (d * ((rest - d) // (n * 60 - d)) if rest >= d else 0)
    return f"{f // (3600 * n) % 24:02d}:{f // (60 * n) % 60:02d}:{f // n % 60:02d}{sep}{f % n:02d}"


def tc_seconds(tc: str, fps: Fraction, drop: bool = False) -> Fraction:
    n = round(fps)
    h, m, s, f = (int(x) for x in re.split(r"[:;.]", tc))
    if f >= n:  # counting on would silently shift every cut
        raise ValueError(f"{tc} passt nicht zu {float(fps):g} Bildern pro Sekunde, bitte die Bildrate angeben")
    frames = (h * 3600 + m * 60 + s) * n + f
    if (drop or ";" in tc) and n in (30, 60):
        minutes = h * 60 + m
        frames -= n // 15 * (minutes - minutes // 10)
    return Fraction(frames) / fps


def _stem_device(name: str) -> str:
    """A001_0007.mov -> A001 (same rule as for loose files in a media folder)."""
    stem = PurePosixPath(name).stem
    return stem.rstrip("0123456789_- ") or stem or "?"


# ── FCPXML ────────────────────────────────────────────────────────────────

_CONTENT = ("asset-clip", "clip", "video", "ref-clip", "sync-clip", "mc-clip", "gap", "title", "audio", "audition")


class _Fcpxml:
    def __init__(self, root: ET.Element, by: str):
        self.root, self.by = root, by
        self.assets = {a.get("id"): a for a in root.iter("asset")}
        self.media = {m.get("id"): m for m in root.iter("media")}

    def camera(self, asset: ET.Element) -> str:
        rep = asset.find("media-rep")
        src = src_to_path(rep.get("src")) if rep is not None else src_to_path(asset.get("src") or "")
        name = asset.get("name") or PurePosixPath(src).name
        if self.by == "name" or "/" not in src.strip("/"):
            return _stem_device(PurePosixPath(src).name or name)
        return device_of(src)

    def _asset(self, ref: str | None):
        """The asset if a camera can have recorded it: with picture, and not a still (duration 0)."""
        a = self.assets.get(ref)
        return a if a is not None and a.get("hasVideo") == "1" and rt(a.get("duration")) else None

    def spine(self, spine: ET.Element, origin: Fraction, lane: tuple[int, ...], depth: int) -> list[_Seg]:
        """origin: programme position of the spine's own zero."""
        out = []
        cursor = origin
        for c in spine:
            if c.tag not in _CONTENT:
                continue  # transitions overlap both neighbours; the cut stays at the edit point
            at = origin + rt(c.get("offset")) if c.get("offset") else cursor
            out += self.item(c, at, lane, depth)
            cursor = at + rt(c.get("duration"))
        return out

    def item(self, e: ET.Element, at: Fraction, lane: tuple[int, ...], depth: int = 0) -> list[_Seg]:
        if depth > 12:
            return []
        if e.tag == "audition":  # the first entry is the active one
            first = next((c for c in e if c.tag in _CONTENT), None)
            return self.item(first, at, lane, depth + 1) if first is not None else []
        dur, start = rt(e.get("duration")), self.local_start(e)
        end = at + dur
        out: list[_Seg] = []
        if e.get("enabled", "1") != "0" and e.get("srcEnable", "all") != "audio":
            name = e.get("name") or ""
            if e.tag in ("asset-clip", "video"):
                a = self._asset(e.get("ref"))  # a <video> can also point at a generator
                if a is not None:
                    if not dur:
                        end = at + rt(a.get("duration"))
                    out.append(_Seg(at, end, lane, self.camera(a), name or a.get("name") or ""))
            elif e.tag in ("clip", "sync-clip"):
                inner = [c for c in e if c.tag in _CONTENT + ("spine",) and c.get("lane", "0") == "0"]
                out += self.window(inner, at - start, at, end, lane, depth)
            elif e.tag == "ref-clip":
                m = self.media.get(e.get("ref"))
                sp = m.find("sequence/spine") if m is not None else None
                if sp is not None:
                    zero = _spine_zero(m.find("sequence"))
                    out += _clip(self.spine(sp, at - start + zero, lane, depth + 1), at, end)
            elif e.tag == "mc-clip":
                out += self.multicam(e, at, end, lane)
        for c in e:  # everything attached to this clip, in this clip's own time
            if c.tag in _CONTENT + ("spine",) and c.get("lane", "0") != "0":
                pos = at + rt(c.get("offset")) - start
                sub = lane + (int(c.get("lane")),)
                out += self.spine(c, pos, sub, depth + 1) if c.tag == "spine" else self.item(c, pos, sub, depth + 1)
        return out

    def local_start(self, e: ET.Element) -> Fraction:
        """In-point; without one a clip begins where its media begins."""
        if e.get("start"):
            return rt(e.get("start"))
        if e.tag == "asset-clip" and e.get("ref") in self.assets:
            return rt(self.assets[e.get("ref")].get("start"))
        m = self.media.get(e.get("ref")) if e.tag in ("ref-clip", "mc-clip") else None
        if m is not None:
            box = m.find("sequence") if e.tag == "ref-clip" else m.find("multicam")
            return rt(box.get("tcStart")) if box is not None else Fraction(0)
        return Fraction(0)

    def window(self, inner, origin, at, end, lane, depth):
        segs = []
        for c in inner:
            pos = origin + rt(c.get("offset"))
            segs += self.spine(c, pos, lane, depth + 1) if c.tag == "spine" else self.item(c, pos, lane, depth + 1)
        # layers attached to the content may run past it, but not past the container
        return _clip(segs, at, end)

    def multicam(self, e, at, end, lane):
        want = next((s.get("angleID") for s in e.findall("mc-source")
                     if s.get("srcEnable", "all") in ("all", "video")), None)
        m = self.media.get(e.get("ref"))
        angles = m.findall("multicam/mc-angle") if m is not None else []
        angle = next((a for a in angles if a.get("angleID") == want), None)
        if angle is None and want is None and angles:
            angle = angles[0]
        cam = angle.get("name") if angle is not None else None
        return [_Seg(at, end, lane, cam or want or "?", e.get("name") or "")]

    def known(self) -> list[str]:
        angles = [a for m in self.media.values() for a in m.findall("multicam/mc-angle")]
        inside = {c.get("ref") for a in angles for c in a.iter() if c.get("ref")}
        cams = {a.get("name") or a.get("angleID") for a in angles
                if any(self._asset(c.get("ref")) is not None for c in a.iter())}
        cams |= {self.camera(a) for i, a in self.assets.items()
                 if i not in inside and self._asset(i) is not None}
        return sorted(cams, key=natural_key)


def _spine_zero(seq: ET.Element) -> Fraction:
    """Timecode at which offsets in this sequence count zero.

    Resolve counts them from the timecode start (first offset 3600s at
    01:00:00:00), other programs from 0s whatever the timecode says.
    """
    tc0 = rt(seq.get("tcStart"))
    first = next((rt(c.get("offset")) for c in seq.find("spine") if c.get("offset")), Fraction(0))
    return Fraction(0) if first >= tc0 else tc0


def _clip(segs: list[_Seg], lo: Fraction, hi: Fraction) -> list[_Seg]:
    return [_Seg(max(s.start, lo), min(s.end, hi), s.lane, s.camera, s.clip)
            for s in segs if min(s.end, hi) > max(s.start, lo)]


def _flatten(segs: list[_Seg]) -> list[Cut]:
    """Topmost layer at every moment; the same camera in one piece stays one block."""
    marks = sorted({t for s in segs for t in (s.start, s.end)})
    out: list[Cut] = []
    raw: list[tuple[Fraction, Fraction, _Seg]] = []
    active: list[_Seg] = []
    todo = sorted(segs, key=lambda s: s.start)
    k = 0
    for a, b in zip(marks, marks[1:]):
        while k < len(todo) and todo[k].start <= a:
            active.append(todo[k])
            k += 1
        active = [s for s in active if s.end > a]
        if not active:
            continue
        top = max(active, key=lambda s: _height(s.lane))
        if raw and raw[-1][1] == a and raw[-1][2].camera == top.camera:
            raw[-1] = (raw[-1][0], b, raw[-1][2])
        else:
            raw.append((a, b, top))
    for a, b, s in raw:
        out.append(Cut(float(a), float(b - a), s.camera, s.clip))
    return out


def _height(lane: tuple[int, ...]) -> tuple[int, ...]:
    # (1,) lies above () and (-1,) below it: pad with zeros so the tuples compare
    return lane + (0,) * (16 - len(lane))


def _projects(root: ET.Element) -> list[tuple[str, ET.Element]]:
    return [(p.get("name") or "", p.find("sequence")) for p in root.iter("project") if p.find("sequence") is not None]


def projects(path: str) -> list[str]:
    """Names to choose from; an EDL holds one programme and has none."""
    return [] if path.lower().endswith(".edl") else [n for n, _ in _projects(parse(path))]


def read_fcpxml(path: str, project: str | None = None, by: str = "folder") -> CutList:
    root = parse(path)
    projects = _projects(root)
    if project:
        hits = [p for p in projects if p[0] == project]
        if not hits:
            raise ValueError(f"Projekt „{project}“ nicht gefunden. Vorhanden: {', '.join(n for n, _ in projects) or 'keins'}")
        projects = hits
    if not projects:
        raise ValueError(f"{Path(path).name}: kein Projekt mit Timeline gefunden")
    if len(projects) > 1:
        raise ValueError(f"Mehrere Projekte gefunden, bitte eines wählen (--project): {', '.join(n for n, _ in projects)}")
    name, seq = projects[0]
    fmt = next((f for f in root.iter("format") if f.get("id") == seq.get("format")), None)
    fd = rt(fmt.get("frameDuration")) if fmt is not None and fmt.get("frameDuration") else Fraction(1, 25)
    fx = _Fcpxml(root, by)
    tc0 = rt(seq.get("tcStart"))
    sp = seq.find("spine")
    cuts = _flatten(fx.spine(sp, _spine_zero(seq) - tc0, (), 0)) if sp is not None else []
    end = max((c.start + c.duration for c in cuts), default=0.0)
    return CutList(name or Path(path).stem, 1 / fd, tc0, max(end, float(rt(seq.get("duration")))), cuts, fx.known(),
                   seq.get("tcFormat") == "DF")


# ── EDL (CMX3600) ─────────────────────────────────────────────────────────

_TC = r"\d{2}[:;.]\d{2}[:;.]\d{2}[:;.]\d{2,3}"
_EVENT = re.compile(rf"^\s*(\d+)\s+(\S+)\s+(\S+)\s+([CDK]|W\d+)\S*\s+(?:[BO]\s+)?(\d+\s+)?({_TC})\s+({_TC})\s+({_TC})\s+({_TC})", re.I)
_CLIPNAME = re.compile(r"^\s*\*?\s*(FROM|TO) CLIP NAME\s*:\s*(.+?)\s*$", re.I)


def read_edl(path: str, fps: Fraction, by: str = "folder") -> CutList:
    """by='name' uses the clip name; otherwise the reel, unless it is only a filler (AX, 001 …)."""
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    title, drop, any_drop = Path(path).stem, False, False
    events: list[dict] = []
    for line in text.splitlines():
        if line.upper().startswith("TITLE:"):
            title = line.split(":", 1)[1].strip() or title
        elif line.upper().startswith("FCM:"):
            drop = "NON" not in line.upper()
            any_drop |= drop
        elif m := _EVENT.match(line):
            num, reel, track, kind, _, _, _, rin, rout = m.groups()
            events.append(dict(num=num, reel=reel, track=track.upper(), kind=kind.upper(), name="",
                               start=tc_seconds(rin, fps, drop), end=tc_seconds(rout, fps, drop)))
        elif (m := _CLIPNAME.match(line)) and events:
            # a dissolve has two lines with one number: FROM belongs to the first, TO to the second
            pair = [e for e in events[-2:] if e["num"] == events[-1]["num"]]
            (pair[0] if m.group(1).upper() == "FROM" else pair[-1])["name"] = m.group(2)
    if not events:
        raise ValueError(f"{Path(path).name}: keine Schnittereignisse gefunden (erwartet wird CMX3600)")
    segs = []
    for e in events:
        vis = re.search(r"V(\d*)", e["track"]) or (re.match(r"B(\d*)$", e["track"]))
        if not vis or e["end"] <= e["start"] or e["reel"].upper() in ("BL", "BLACK"):
            continue
        generic = e["reel"].upper() == "AX" or e["reel"].isdigit()
        cam = _stem_device(e["name"]) if e["name"] and (by == "name" or generic) else e["reel"]
        segs.append(_Seg(e["start"], e["end"], (int(vis.group(1) or 1),), cam, e["name"] or e["reel"]))
    if not segs:
        raise ValueError(f"{Path(path).name}: keine Bildereignisse in der EDL")
    t0 = min(e["start"] for e in events)
    segs = [_Seg(s.start - t0, s.end - t0, s.lane, s.camera, s.clip) for s in segs]
    cuts = _flatten(segs)
    end = float(max(e["end"] for e in events) - t0)
    return CutList(title, fps, t0, end, cuts, sorted({s.camera for s in segs}, key=natural_key), any_drop)


def read(path: str, project: str | None = None, by: str = "folder", fps: Fraction | None = None,
         cameras: list[str] | None = None) -> CutList:
    if path.lower().endswith(".edl"):
        cl = read_edl(path, fps or Fraction(25), by)
    else:
        cl = read_fcpxml(path, project, by)
    if cameras:  # names the edit does not know about, e.g. a camera nobody even imported
        cl.known = sorted(set(cl.known) | set(cameras), key=natural_key)
    return cl


# ── evaluation and output ─────────────────────────────────────────────────

def evaluate(cl: CutList) -> dict:
    """Share, number, average and longest block per camera; cameras never cut to."""
    on_air = sum(c.duration for c in cl.cuts)
    cams = []
    for name in sorted(set(cl.known) | {c.camera for c in cl.cuts}, key=natural_key):
        own = [c for c in cl.cuts if c.camera == name]
        total = sum(c.duration for c in own)
        longest = max(own, key=lambda c: c.duration, default=None)
        cams.append(dict(
            camera=name, cuts=len(own), seconds=round(total, 3), share=round(total / on_air, 4) if on_air else 0.0,
            average=round(total / len(own), 3) if own else None,
            shortest=round(min(c.duration for c in own), 3) if own else None,
            longest=round(longest.duration, 3) if longest else None,
            longest_tc=_tc(cl, longest.start) if longest else None))
    cams.sort(key=lambda c: -c["seconds"])  # stable: equal cameras stay in name order
    return dict(title=cl.title, fps=round(float(cl.fps), 3), duration=round(cl.duration, 3),
                without_camera=round(max(0.0, cl.duration - on_air), 3), blocks=len(cl.cuts),
                average=round(on_air / len(cl.cuts), 3) if cl.cuts else None, cameras=cams,
                never_used=[c["camera"] for c in cams if not c["cuts"]])


def _tc(cl: CutList, t: float) -> str:
    return tc_string(float(cl.tc_start) + t, cl.fps, cl.drop)


def rows(cl: CutList) -> list[dict]:
    return [dict(start=round(c.start, 3), duration=round(c.duration, 3), timecode=_tc(cl, c.start),
                 camera=c.camera, clip=c.clip) for c in cl.cuts]


def write(cl: CutList, path: str) -> None:
    """.json: cuts and evaluation · .csv: cuts · .txt: list for the camera map in LZ Multicam Planner."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        Path(path).write_text(json.dumps(dict(evaluate(cl), cuts=rows(cl)), indent=1, ensure_ascii=False), encoding="utf-8")
    elif ext == ".csv":
        with open(path, "w", newline="", encoding="utf-8-sig") as f:  # BOM: Excel reads umlauts correctly
            w = csv.DictWriter(f, ["start", "duration", "timecode", "camera", "clip"], delimiter=";")
            w.writeheader()
            w.writerows(rows(cl))
    elif ext == ".txt":
        lines, end = [f"# {cl.title}"], 0.0
        for c in cl.cuts:
            lines.append(f"{c.start:.3f}\t{c.camera}")
            end = c.start + c.duration
        Path(path).write_text("\n".join(lines + [f"{end:.3f}\tEnde"]) + "\n", encoding="utf-8")
    else:
        raise ValueError(f"Unbekanntes Ausgabeformat „{ext or path}“ – möglich sind .json, .csv und .txt")


def summary(cl: CutList) -> str:
    e = evaluate(cl)
    num = lambda v, w, d=1: f"{v:{w}.{d}f}".replace(".", ",") if v is not None else "–".rjust(w)
    lines = [f"{e['title']}: {_clock(e['duration'])} · {e['blocks']} Kamerablöcke · Ø {num(e['average'], 0)} s", "",
             f"{'Kamera':24s} {'Anteil':>8s} {'Zeit':>9s} {'Blöcke':>7s} {'Ø s':>7s} {'längster':>9s}  bei"]
    for c in e["cameras"]:
        lines.append(f"{c['camera']:24s} {num(c['share'] * 100, 6)} % {_clock(c['seconds']):>9s} {c['cuts']:7d} "
                     f"{num(c['average'], 7)} {num(c['longest'], 9)}  {c['longest_tc'] or ''}".rstrip())
    if e["without_camera"] >= 0.5 / float(cl.fps):
        lines += ["", f"Ohne Kamerabild: {_clock(e['without_camera'])}"]
    if e["never_used"]:
        lines += ["", "Nie geschnitten: " + ", ".join(e["never_used"])]
    return "\n".join(lines)


def _clock(s: float) -> str:
    s = round(s)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"
