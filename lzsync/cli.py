"""lzsync analyze | clock | compare | cuts | synth"""
from __future__ import annotations

import argparse
import os
import sys

from . import clockread
from . import compare as cmpmod
from . import engine, fcpxml_io, media, report


def _remap(clips, pairs):
    for old, new in pairs:
        for c in clips:
            if c.path and c.path.startswith(old):
                c.path = new + c.path[len(old):]
                rep = c.xml.find("media-rep") if c.xml is not None else None
                if rep is not None:
                    from pathlib import Path
                    rep.set("src", Path(c.path).absolute().as_uri())


def load(inp: str, remap=()):
    if os.path.isdir(inp) and not inp.rstrip("/").endswith(".fcpxmld"):
        clips, meta = media.scan(inp), {"formats": {}, "event": os.path.basename(inp.rstrip("/"))}
    else:
        clips, meta = fcpxml_io.read(inp)
    _remap(clips, [m.split("=", 1) for m in remap])
    return clips, meta


def analyze(inp: str, output: str | None = None, *, no_audio=False, reference=None, cache=None,
            channels="mix", split_gap=1800.0, jammed=(), remap=(), json_path=None, log=print,
            with_result=False, progress=None, anchors=None):
    """Shared by CLI and GUI. Returns (summary text, output path[, result, missing])."""
    clips, meta = load(inp, remap)
    missing = [c for c in clips if not (c.path and os.path.exists(c.path))]
    if missing and not no_audio:
        log(f"  {len(missing)}/{len(clips)} Mediendateien nicht gefunden (z. B. {missing[0].path})")
    opt = engine.Options(use_audio=not no_audio, reference=reference or None, cache_dir=cache,
                         channels=channels, split_gap=split_gap, jammed=tuple(jammed),
                         progress=progress, anchors=tuple(clockread.load(anchors or clockread.sidecar(inp))))
    log(f"{len(clips)} Clips, {len({c.device for c in clips})} Geräte")
    res = engine.run(clips, opt, log)
    stem = os.path.splitext(inp.rstrip("/"))[0]
    out = output or (stem + " - lzsync.fcpxml")
    fcpxml_io.write(res, meta, out)
    from . import xmeml_io  # Resolve/Premiere: explicit tracks per device and channel
    xmeml_io.write(res, os.path.splitext(out)[0] + ".xml", name=os.path.basename(stem) + " - lzsync")
    if json_path:
        report.to_json(res, json_path)
    text = report.summary(res)
    if missing and not no_audio:
        hint = (f"ACHTUNG: {len(missing)} von {len(clips)} Mediendateien nicht gefunden, "
                f"z. B. {missing[0].path}\nOhne Medien kein Audio-Abgleich – Laufwerk anschließen "
                "(oder Pfad mit --remap ALT=NEU umbiegen) und erneut starten.\n\n")
        text = hint + text
    if with_result:
        return text, out, res, (0 if no_audio else len(missing))
    return text, out


def cmd_analyze(a):
    log = (lambda s: None) if a.quiet else (lambda s: print(s, file=sys.stderr))
    text, out = analyze(a.input, a.output, no_audio=a.no_audio, reference=a.reference, cache=a.cache,
                        channels=a.channels, split_gap=a.split_gap,
                        jammed=[x for x in (a.jammed or "").split(",") if x],
                        remap=a.remap or [], json_path=a.json, log=log, anchors=a.anchors)
    print(text)
    print(f"\n→ {out}  (Final Cut Pro)")
    print(f"→ {os.path.splitext(out)[0]}.xml  (DaVinci Resolve, Premiere Pro)")


def cmd_clock(a):
    side = clockread.sidecar(a.input)
    known = clockread.load(side)
    if a.remove is not None:
        if not 1 <= a.remove <= len(known):
            raise SystemExit(f"Anker {a.remove} gibt es nicht")
        known.pop(a.remove - 1)
        clockread.save(known, side)
    elif a.clip:
        clips, _ = load(a.input, a.remap or [])
        hits = [c for c in clips if a.clip in (c.name, f"{c.device}/{c.name}")]
        if len(hits) != 1:
            raise SystemExit(f"„{a.clip}“ " + ("nicht gefunden" if not hits else "gibt es mehrfach, bitte als GERÄT/DATEI angeben"))
        c, t, tc, fps = hits[0], a.at, a.tc, a.fps
        if t is None or not (tc or a.box):
            raise SystemExit("Nötig sind --at und entweder --tc oder --box")
        if not tc:
            r = clockread.read_clip(c.path, t, [float(v) for v in a.box.split(",")],
                                    1 / c.frame_duration if c.frame_duration else None, clockread.fps_of(fps) if fps else None)
            if r is None:
                raise SystemExit("Im Rahmen war kein Timecode lesbar. Rahmen enger ziehen oder mit --tc angeben.")
            t, tc, fps = r.t, r.tc, fps or r.fps
            print(f"Gelesen: {tc} bei {t:.3f} s, {r.used} von {r.seen} Bildern einig, {fps} B/s"
                  + ("" if r.fps_sure else " (Bildrate angenommen)"))
        known.append(clockread.Anchor(c.device, c.name, t, tc, fps or "25", a.clock).check())
        clockread.save(known, side)
    for k, x in enumerate(known, 1):
        print(f"{k:3d}  {x.device}/{x.clip}  {x.t:9.3f} s = {x.tc} ({x.fps} B/s)  {x.clock}")
    print(f"{len(known)} Anker in {side}")


def cmd_compare(a):
    ours, ref = fcpxml_io.placements(a.ours), fcpxml_io.placements(a.reference)
    c = cmpmod.compare(ours, ref, a.anchor)
    print(cmpmod.format_report(c, a.fps, a.tol))


def cmd_cuts(a):
    from . import cutlist
    cl = cutlist.read(a.input, a.project, a.by, cutlist.fps_of(a.fps) if a.fps else None,
                      [x.strip() for x in (a.cameras or "").split(",") if x.strip()])
    for path in a.output or []:
        cutlist.write(cl, path)
    print(cutlist.summary(cl))
    for path in a.output or []:
        print(f"→ {path}")


def cmd_synth(a):
    from . import synth
    devs = synth_demo()
    clips, truth = synth.build(a.folder, devs, a.length, a.seed)
    print(f"{len(clips)} Dateien in {a.folder}")


def synth_demo():
    from .synth import Device
    return [
        Device("REC", "free-run", [(5, 880)], noise=0.02, has_video=False),
        Device("CAM_A", "free-run", [(20, 200), (260, 300), (600, 280)], tc_offset=36012.34, drift_ppm=15,
               noise=0.08, lowpass=2500),
        Device("CAM_B", "rec-run", [(0, 90), (120, 1.0), (125, 150), (300, 240), (560, 300)],
               drift_ppm=-8, noise=0.1, echo=0.5),
    ]


def main(argv=None):
    p = argparse.ArgumentParser(prog="lzsync", description="Multicam-/Audio-Sync für die Postproduktion")
    sub = p.add_subparsers(dest="cmd", required=True)
    an = sub.add_parser("analyze", help="FCPXML/.fcpxmld oder Medienordner synchronisieren")
    an.add_argument("input")
    an.add_argument("-o", "--output")
    an.add_argument("--json", help="Sync-Map als JSON schreiben")
    an.add_argument("--remap", action="append", metavar="ALT=NEU", help="Pfadpräfix ersetzen (Laufwerk umbenannt)")
    an.add_argument("--reference", help="Gerät als Referenzuhr (z. B. TENTACLE_1)")
    an.add_argument("--jammed", help="Geräte mit gemeinsam gejammtem Timecode, kommagetrennt")
    an.add_argument("--no-audio", action="store_true", help="nur Timecode/Metadaten")
    an.add_argument("--channels", choices=["mix", "first"], default="mix")
    an.add_argument("--split-gap", type=float, default=1800.0)
    an.add_argument("--cache", help="Cache-Ordner für dekodiertes Audio")
    an.add_argument("--anchors", help="Datei mit abgelesenen Uhren (Standard: „… - Uhren.json“ neben der Quelle)")
    an.add_argument("-q", "--quiet", action="store_true")
    an.set_defaults(func=cmd_analyze)
    cl = sub.add_parser("clock", help="Timecode einer gefilmten Uhr ablesen und als Anker merken")
    cl.add_argument("input", help="dieselbe Quelle wie bei analyze")
    cl.add_argument("--clip", help="Datei oder GERÄT/DATEI, in der die Uhr zu sehen ist")
    cl.add_argument("--at", type=float, help="Sekunden ab Clipanfang")
    cl.add_argument("--box", metavar="X,Y,B,H", help="Rahmen um die Ziffern, als Anteile des Bildes von 0 bis 1")
    cl.add_argument("--tc", help="Timecode abtippen statt ablesen lassen (hh:mm:ss:bb, Drop-Frame mit ;)")
    cl.add_argument("--fps", help="Bildrate der gezeigten Uhr, wenn sie bekannt ist")
    cl.add_argument("--clock", default="Uhr", help="welche Uhr: gleicher Name = gleiche Uhr; der Name eines Geräts meint dessen Timecode")
    cl.add_argument("--remap", action="append", metavar="ALT=NEU")
    cl.add_argument("--remove", type=int, metavar="NR", help="Anker löschen")
    cl.set_defaults(func=cmd_clock)
    cp = sub.add_parser("compare", help="zwei synchronisierte FCPXML clipweise vergleichen")
    cp.add_argument("ours")
    cp.add_argument("reference")
    cp.add_argument("--anchor", nargs="*", help="Clips, auf die ausgerichtet wird")
    cp.add_argument("--fps", type=float, default=25.0)
    cp.add_argument("--tol", type=float, default=1.0, help="Toleranz in Frames")
    cp.set_defaults(func=cmd_compare)
    cu = sub.add_parser("cuts", help="fertigen Schnitt auswerten: welche Kamera wann, wie oft, wie lange")
    cu.add_argument("input", help="FCPXML, .fcpxmld oder EDL (CMX3600)")
    cu.add_argument("-o", "--output", action="append", metavar="DATEI",
                    help=".json (mit Auswertung), .csv oder .txt (für die Kamerakarte in LZ Multicam Planner); mehrfach möglich")
    cu.add_argument("--project", help="Projektname, wenn die Datei mehrere enthält")
    cu.add_argument("--by", choices=["folder", "name"], default="folder",
                    help="Kamera aus dem Medienordner bzw. der Bandnummer (Standard) oder aus dem Dateinamen")
    cu.add_argument("--fps", help="Bildrate der EDL, z. B. 25 oder 29.97 (Standard 25)")
    cu.add_argument("--cameras", help="weitere Kameras des Drehs, kommagetrennt – für „nie geschnitten“")
    cu.set_defaults(func=cmd_cuts)
    sy = sub.add_parser("synth", help="synthetischen Testdreh erzeugen")
    sy.add_argument("folder")
    sy.add_argument("--length", type=float, default=900.0)
    sy.add_argument("--seed", type=int, default=0)
    sy.set_defaults(func=cmd_synth)
    a = p.parse_args(argv)
    a.func(a)


if __name__ == "__main__":
    main()
