"""Clock in the picture -> anchor for the clock model.

A phone, a slate or another camera's display shows a running timecode and was
filmed at some point. Reading it off a few frames tells which time of that
clock belongs to which second of the clip. Two devices that filmed the same
clock are linked that way without any sound or timecode hardware; a display
of a camera's own timecode links straight to that camera's clock.
"""
from __future__ import annotations

import json
import math
import os
import re
import statistics
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path

from .cutlist import fps_of, tc_seconds
from .media import _NOWIN, stem, tool
from .timecode import DAY

# display rates that can be told apart by watching them count
COUNTING = [Fraction(24), Fraction(25), Fraction(30), Fraction(48), Fraction(50), Fraction(60)]
NTSC = {24: Fraction(24000, 1001), 30: Fraction(30000, 1001), 48: Fraction(48000, 1001), 60: Fraction(60000, 1001)}


@dataclass
class Anchor:
    """In `clip` of `device`, `t` seconds after its first frame, `clock` showed `tc`."""

    device: str
    clip: str
    t: float
    tc: str
    fps: str = "25"
    clock: str = "Uhr"

    @property
    def rate(self) -> Fraction:
        return fps_of(self.fps)

    def seconds(self) -> float:
        # a frame number stays on the display for a whole frame: aim at its middle
        return float(tc_seconds(self.tc, self.rate) + Fraction(1, 2) / self.rate)

    def check(self) -> "Anchor":
        r = parse_tc(self.tc)
        if r is None or r[3] >= round(self.rate):
            raise ValueError(f"„{self.tc}“ ist kein Timecode mit {self.fps} Bildern pro Sekunde (hh:mm:ss:bb)")
        if ";" in self.tc and round(self.rate) not in (30, 60):
            raise ValueError("Drop-Frame (mit ;) gibt es nur bei 29.97 und 59.94")
        return self


# ── reading ───────────────────────────────────────────────────────────────

_READ = re.compile(r"(?<!\d)(\d{2})[:;.,\s]{0,2}(\d{2})[:;.,\s]{0,2}(\d{2})([:;.,\s]{0,2})(\d{2})(?!\d)")


def parse_tc(text: str) -> tuple[int, int, int, int, bool] | None:
    """Tolerant: OCR loses separators, never digits – eight digits are required."""
    for m in _READ.finditer(text.replace("O", "0").replace("o", "0")):
        h, mi, s, f = (int(m.group(i)) for i in (1, 2, 3, 5))
        if h < 24 and mi < 60 and s < 60 and f < 60:
            return h, mi, s, f, ";" in m.group(4)
    return None


@dataclass
class Reading:
    t: float  # clip time the result refers to
    tc: str
    fps: str
    used: int  # frames that agree
    seen: int  # frames looked at
    fps_sure: bool  # the counting showed the rate; otherwise it is the assumed one
    spread: float  # seconds, how far the agreeing frames scatter


def fit(samples: list[tuple[float, str]], assumed: Fraction | None = None) -> Reading | None:
    """Several frames, one clock: majority decides, misread frames drop out.

    The rate follows from the counting itself – above all from the last frame
    number before the second changes. 23.976 and 24 (29.97 and 30 …) count alike;
    between those `assumed` decides. No clock counts beyond 60: a 100p or 120p clip
    only suggests 25 or 30, it never overrules the counting.
    """
    likely, fast = assumed, assumed is not None and assumed > 60
    while fast and likely > 30:
        likely /= 2
    reads = [(t, r) for t, r in ((t, parse_tc(x)) for t, x in samples) if r]
    if not reads:
        return None
    step = min((b[0] - a[0] for a, b in zip(reads, reads[1:])), default=0.0)
    changes = [a[1][3] for a, b in zip(reads, reads[1:])  # last frame number of a second
               if b[0] - a[0] < step * 1.5 and (b[1][2] - a[1][2]) % 60 == 1]
    drop = sum(r[4] for _, r in reads) * 2 > len(reads)
    best = None
    for n in COUNTING:
        d = [(t, (r[0] * 3600 + r[1] * 60 + r[2]) + r[3] / n - t) for t, r in reads if r[3] < n]
        if not d:
            continue
        # the densest cluster, not the median: OCR likes to repeat the same mistake
        tol = 1.1 / float(n)
        centre = max(d, key=lambda x: sum(abs(y[1] - x[1]) <= tol for y in d))[1]
        good = [(t, float(v)) for t, v in d if abs(v - centre) <= tol]
        spread = statistics.pstdev([v for _, v in good])
        # filmed with fewer frames per second than the clock shows, the last numbers may be skipped
        rolls = sum(1 if 0 < n - f <= math.ceil(round(float(n) * step, 3)) else -1 for f in changes)
        key = (len(good), rolls, -round(spread, 4), n == round(likely) if likely else n == 25)
        if best is None or key > best[0]:
            best = (key, n, good, spread, rolls)
    _, n, good, spread, rolls = best
    if len(good) * 2 < len(reads):
        return None
    top = max(r[3] for t, r in reads if any(abs(t - g[0]) < 1e-9 for g in good))
    sure = len(good) >= 5 and rolls > 0  # proven only if the count was seen across a full second
    if not sure and assumed and not fast and top < round(assumed):
        n = Fraction(round(assumed))
    rate = NTSC[int(n)] if int(n) in NTSC and (drop or (assumed is not None and assumed.denominator == 1001)) else n
    # one frame in the middle stands for all: shift the median onto it
    vals = {t: r for t, r in reads}
    good.sort()
    med = statistics.median(v for _, v in good)
    t = min(good, key=lambda g: (abs(g[1] - med), abs(g[0] - good[len(good) // 2][0])))[0]
    h, m, s, f, _ = vals[t]
    tc = f"{h:02d}:{m:02d}:{s:02d}{';' if drop and int(n) in (30, 60) else ':'}{f:02d}"
    return Reading(round(t, 6), tc, _fps_text(rate), len(good), len(samples), sure, round(spread, 4))


def _fps_text(f: Fraction) -> str:
    return str(f.numerator) if f.denominator == 1 else f"{float(f):.3f}".rstrip("0")


# ── pictures from the clip ────────────────────────────────────────────────


def still(path: str, t: float, width: int = 960) -> bytes:
    """One JPEG for the window."""
    p = subprocess.run([tool("ffmpeg"), "-v", "error", "-nostdin", "-ss", f"{max(0.0, t):.3f}", "-i", path, "-frames:v", "1",
                        "-vf", f"scale='min({width},iw)':-2", "-f", "image2", "-c:v", "mjpeg", "-q:v", "4", "-"],
                       capture_output=True, **_NOWIN)
    if p.returncode or not p.stdout:
        raise ValueError(p.stderr.decode(errors="replace").strip() or f"kein Bild bei {t:.2f} s")
    return p.stdout


def frames(path: str, t: float, box: tuple[float, float, float, float], fps: float, count: int, folder: str,
           every: int = 1) -> list[tuple[float, str]]:
    """Consecutive frames (or every nth), cropped to the box (fractions of the picture), dark digits on light ground."""
    x, y, w, h = (min(1.0, max(0.0, v)) for v in box)
    w, h = min(w, 1 - x), min(h, 1 - y)
    if w < 0.005 or h < 0.005:
        raise ValueError("Der Rahmen um den Timecode ist zu klein")
    first = max(0, round(t * fps))
    vf = (f"select='not(mod(n,{every}))',crop=iw*{w:.5f}:ih*{h:.5f}:iw*{x:.5f}:ih*{y:.5f},scale=-2:120:flags=lanczos,format=gray,"
          "normalize=smoothing=0,pad=iw+40:ih+40:20:20:color=black")
    out = os.path.join(folder, "f%04d.png")
    # half a frame early, so rounding never lands on the neighbouring frame
    seek = max(0.0, (first - 0.5) / fps)
    p = subprocess.run([tool("ffmpeg"), "-v", "error", "-nostdin", "-ss", f"{seek:.6f}", "-i", path, "-frames:v", str(count),
                        "-vf", vf, "-fps_mode", "passthrough", out], capture_output=True, **_NOWIN)
    if p.returncode:
        raise ValueError(p.stderr.decode(errors="replace").strip()[-300:])
    names = sorted(n for n in os.listdir(folder) if n.startswith("f"))
    return [((first + k * every) / fps, os.path.join(folder, n)) for k, n in enumerate(names)]


# ── text recognition: whatever the computer brings along ──────────────────


def _vision(paths: list[str]) -> list[str]:
    """macOS text recognition (Vision), offline. pyobjc comes with the window toolkit."""
    import objc
    from Foundation import NSURL

    objc.loadBundle("Vision", {}, bundle_path="/System/Library/Frameworks/Vision.framework", scan_classes=False)
    objc.registerMetaDataForSelector(b"VNImageRequestHandler", b"performRequests:error:",
                                     {"arguments": {3: {"type_modifier": b"o"}}})
    out = []
    for p in paths:
        with objc.autorelease_pool():
            req = objc.lookUpClass("VNRecognizeTextRequest").alloc().init()
            req.setRecognitionLevel_(0)  # accurate
            req.setUsesLanguageCorrection_(False)
            handler = objc.lookUpClass("VNImageRequestHandler").alloc().initWithURL_options_(NSURL.fileURLWithPath_(p), {})
            ok, _ = handler.performRequests_error_([req], None)
            lines = [str(o.topCandidates_(1)[0].string()) for o in (req.results() or [])] if ok else []
            out.append(" ".join(lines))
    return out


def _tesseract(paths: list[str]) -> list[str]:
    exe = tool("tesseract")
    return [subprocess.run([exe, p, "-", "--psm", "7", "-c", "tessedit_char_whitelist=0123456789:;."],
                           capture_output=True, text=True, **_NOWIN).stdout.strip() for p in paths]


def recognizer():
    """Function image paths -> texts, or None when this computer has no text recognition."""
    if sys.platform == "darwin":
        try:
            import objc  # noqa: F401
            from Foundation import NSURL  # noqa: F401
            return _vision
        except ImportError:
            pass
    try:
        tool("tesseract")
        return _tesseract
    except FileNotFoundError:
        return None


def read_clip(path: str, t: float, box, clip_fps: Fraction | None = None, assumed: Fraction | None = None,
              recognise=None) -> Reading | None:
    """Reads a little over one second, so the count reaches its last frame."""
    rec = recognise or recognizer()
    if rec is None:
        raise ValueError("Auf diesem Rechner gibt es keine Texterkennung (macOS bringt sie mit, sonst Tesseract "
                         "installieren). Den Timecode bitte abtippen.")
    fps = clip_fps or Fraction(25)
    every = max(1, math.ceil(round(float(fps) * 1.1) / 66))  # slow motion: still a full second, not more pictures
    count = round(float(fps) * 1.1 / every)
    with tempfile.TemporaryDirectory() as d:
        pics = frames(path, t, box, float(fps), count, d, every)
        texts = rec([p for _, p in pics])
    return fit([(at, x) for (at, _), x in zip(pics, texts)], assumed or fps)


# ── file next to the source ───────────────────────────────────────────────


def sidecar(source: str) -> str:
    return stem(source) + " - Uhren.json"


def load(path: str) -> list[Anchor]:
    if not os.path.exists(path):
        return []
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [Anchor(**{k: a[k] for k in ("device", "clip", "t", "tc", "fps", "clock") if k in a}).check() for a in data["anchors"]]


def save(anchors: list[Anchor], path: str) -> None:
    Path(path).write_text(json.dumps({"anchors": [asdict(a) for a in anchors]}, indent=1, ensure_ascii=False), encoding="utf-8")


# ── into the clock model ──────────────────────────────────────────────────


def points(isl, modes, anchors, warnings: list[str]):
    """Equations for the solver plus one virtual island per clock nobody recorded with.

    A clock named like a free-running device *is* that device's timecode.
    """
    from .model import Point
    where = {(c.device, c.name): (i, c) for i in isl for c in i.clips}
    out, clocks, first = [], {}, {}
    for a in anchors:
        hit = where.get((a.device, a.clip))
        if hit is None:
            warnings.append(f"Uhr im Bild: {a.device}/{a.clip} gehört nicht zu dieser Quelle – Anker übersprungen")
            continue
        i, c = hit
        if not 0 <= a.t <= float(c.duration):
            warnings.append(f"Uhr im Bild: {a.device}/{a.clip} ist kürzer als {a.t:.1f} s – Anker übersprungen")
            continue
        ta, shown, sigma = i.rel(c) + a.t, a.seconds(), 0.5 / float(a.rate)
        if a.clock in modes:
            if a.clock == a.device or modes[a.clock] != "free-run":
                why = "zeigt die eigene Uhr" if a.clock == a.device else f"{a.clock} hat keinen durchlaufenden Timecode"
                warnings.append(f"Uhr im Bild: {a.device}/{a.clip}: {why} – Anker übersprungen")
                continue
            # which day and which stretch of that camera: the closest one
            j, tb = min(((j, shown + k * DAY - j.t0) for j in isl if j.device == a.clock for k in range(-1, 4)),
                        key=lambda x: max(0.0, -x[1], x[1] - x[0].length))
            out.append(Point(i.id, ta, j.id, tb, sigma, kind="clock"))
        else:
            ref = first.setdefault(a.clock, shown)
            shown += DAY * round((ref - shown) / DAY)  # same evening on both sides of midnight
            cid = f"Uhr im Bild/{a.clock}"
            clocks[cid] = cid
            out.append(Point(i.id, ta, cid, shown - ref, sigma, kind="clock"))
    for cid in clocks:
        if len({p.a for p in out if p.b == cid}) < 2:
            warnings.append(f"{cid.split('/', 1)[1]}: nur in einer Aufnahme abgelesen – verbindet noch nichts")
    return out, clocks
