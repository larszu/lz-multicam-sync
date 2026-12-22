"""Programme cut list: what the viewer sees, from FCPXML and EDL."""
import csv
import json
from fractions import Fraction

import pytest

from lzsync import cli, cutlist

HEAD = """<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE fcpxml>
<fcpxml version="1.10"><resources>
<format id="f1" frameDuration="1/25s" width="1920" height="1080"/>
<asset id="a" name="A1" start="3600s" duration="600s" hasVideo="1" hasAudio="1" format="f1"><media-rep kind="original-media" src="file:///m/CAM_A/A1.mov"/></asset>
<asset id="b" name="B1" start="0s" duration="600s" hasVideo="1" hasAudio="1" format="f1"><media-rep kind="original-media" src="file:///m/CAM_B/B1.mov"/></asset>
<asset id="c" name="C1" start="0s" duration="600s" hasVideo="1" format="f1"><media-rep kind="original-media" src="file:///m/CAM_C/C1.mov"/></asset>
<asset id="r" name="R1" start="0s" duration="600s" hasVideo="0" hasAudio="1"><media-rep kind="original-media" src="file:///m/REC/R1.wav"/></asset>
<effect id="t" name="Title" uid="x"/>
%s</resources><library><event name="e">%s</event></library></fcpxml>"""


def project(spine, name="Film", tc="0s", dur="100s"):
    return f'<project name="{name}"><sequence format="f1" tcStart="{tc}" duration="{dur}"><spine>{spine}</spine></sequence></project>'


def load(tmp_path, body, media="", **kw):
    p = tmp_path / "x.fcpxml"
    p.write_text(HEAD % (media, body), encoding="utf-8")
    return cutlist.read(str(p), **kw)


def seq(cl):
    return [(c.camera, round(c.start, 3), round(c.duration, 3)) for c in cl.cuts]


def test_spine_with_jump_cut_and_gap(tmp_path):
    cl = load(tmp_path, project(
        '<asset-clip ref="a" offset="0s" start="3600s" duration="10s"/>'
        '<asset-clip ref="a" offset="10s" start="3700s" duration="5s"/>'  # jump cut, same camera
        '<asset-clip ref="b" offset="15s" duration="5s"/>'
        '<gap offset="20s" duration="4s"/>'
        '<asset-clip ref="a" offset="24s" start="3600s" duration="6s"/>', dur="30s"))
    assert seq(cl) == [("CAM_A", 0, 15), ("CAM_B", 15, 5), ("CAM_A", 24, 6)]
    e = cutlist.evaluate(cl)
    assert e["never_used"] == ["CAM_C"]  # the sound recorder is no camera
    assert e["without_camera"] == 4
    a = e["cameras"][0]
    assert (a["camera"], a["cuts"], a["seconds"], a["average"], a["longest"], a["longest_tc"]) == \
        ("CAM_A", 2, 21, 10.5, 15, "00:00:00:00")
    assert sum(c["share"] for c in e["cameras"]) == pytest.approx(1, abs=1e-3)


def test_connected_clip_covers_the_primary_and_title_does_not(tmp_path):
    cl = load(tmp_path, project(
        '<asset-clip ref="a" offset="0s" start="3600s" duration="30s">'
        '<asset-clip ref="b" lane="1" offset="3605s" duration="5s"/>'  # parent time starts at 3600 s
        '<asset-clip ref="c" lane="-1" offset="3615s" duration="5s"/>'  # below: hidden
        '<asset-clip ref="c" lane="2" enabled="0" offset="3620s" duration="5s"/>'
        '<asset-clip ref="c" lane="2" srcEnable="audio" offset="3620s" duration="5s"/>'
        '<title ref="t" lane="3" offset="3600s" duration="30s"/>'
        '<spine lane="1" offset="3625s"><asset-clip ref="b" offset="0s" duration="2s"/>'
        '<transition offset="1s" duration="2s"/><asset-clip ref="c" offset="2s" duration="1s"/></spine>'
        '</asset-clip>'))
    assert seq(cl) == [("CAM_A", 0, 5), ("CAM_B", 5, 5), ("CAM_A", 10, 15), ("CAM_B", 25, 2), ("CAM_C", 27, 1), ("CAM_A", 28, 2)]


@pytest.mark.parametrize("zero", ["0s", "0/1s"])
def test_logo_over_the_whole_film_is_no_camera(tmp_path, zero):
    logo = (f'<asset id="l" name="logo" start="0s" duration="{zero}" hasVideo="1" format="f1">'
            '<media-rep kind="original-media" src="file:///m/GFX/logo.png"/></asset>')
    cl = load(tmp_path, project('<asset-clip ref="a" offset="0s" start="3600s" duration="30s">'
                                '<video ref="l" lane="1" offset="3600s" duration="30s"/></asset-clip>', dur="30s"), logo)
    assert seq(cl) == [("CAM_A", 0, 30)]
    assert cl.known == ["CAM_A", "CAM_B", "CAM_C"]


@pytest.mark.parametrize("first", ["0s", "3600s"])  # offsets from zero, or from the timecode as Resolve writes them
def test_timecode_start(tmp_path, first):
    second = {"0s": "4s", "3600s": "3604s"}[first]
    cl = load(tmp_path, project(f'<asset-clip ref="a" offset="{first}" duration="4s"/><asset-clip ref="b" offset="{second}" duration="4s"/>',
                                tc="3600s", dur="8s"))
    assert seq(cl) == [("CAM_A", 0, 4), ("CAM_B", 4, 4)]
    assert cutlist.rows(cl)[1]["timecode"] == "01:00:04:00"


def test_multicam_angles(tmp_path):
    media = ('<media id="mc" name="MC"><multicam format="f1" tcStart="0s">'
             '<mc-angle name="Totale" angleID="1"><asset-clip ref="a" offset="0s" duration="600s"/></mc-angle>'
             '<mc-angle name="Nah" angleID="2"><asset-clip ref="b" offset="0s" duration="600s"/></mc-angle>'
             '<mc-angle name="Kran" angleID="3"><asset-clip ref="c" offset="0s" duration="600s"/></mc-angle>'
             '<mc-angle name="Ton" angleID="4"><asset-clip ref="r" offset="0s" duration="600s"/></mc-angle>'
             '</multicam></media>')
    cl = load(tmp_path, project(
        '<mc-clip ref="mc" offset="0s" duration="8s"><mc-source angleID="4" srcEnable="audio"/><mc-source angleID="1" srcEnable="video"/></mc-clip>'
        '<mc-clip ref="mc" offset="8s" start="8s" duration="3s"><mc-source angleID="2" srcEnable="all"/></mc-clip>'), media)
    assert seq(cl) == [("Totale", 0, 8), ("Nah", 8, 3)]
    assert cl.known == ["Kran", "Nah", "Totale"]
    assert cutlist.evaluate(cl)["never_used"] == ["Kran"]


def test_compound_and_sync_clip_are_opened(tmp_path):
    media = ('<media id="cp" name="CP"><sequence format="f1" tcStart="0s" duration="20s"><spine>'
             '<asset-clip ref="a" offset="0s" duration="10s"/><asset-clip ref="b" offset="10s" duration="10s"/></spine></sequence></media>')
    cl = load(tmp_path, project(
        '<ref-clip ref="cp" offset="0s" start="6s" duration="8s"/>'  # 4 s of A, 4 s of B
        '<sync-clip offset="8s" start="2s" duration="5s"><asset-clip ref="c" offset="0s" duration="60s">'
        '<asset-clip ref="r" lane="-1" offset="0s" duration="60s"/></asset-clip></sync-clip>'), media)
    assert seq(cl) == [("CAM_A", 0, 4), ("CAM_B", 4, 4), ("CAM_C", 8, 5)]


def test_project_must_be_named_if_there_are_several(tmp_path):
    body = project('<asset-clip ref="a" offset="0s" duration="4s"/>', "Lang") + project('<asset-clip ref="b" offset="0s" duration="2s"/>', "Kurz")
    with pytest.raises(ValueError, match="Lang, Kurz"):
        load(tmp_path, body)
    assert seq(load(tmp_path, body, project="Kurz")) == [("CAM_B", 0, 2)]


EDL = """TITLE: Konzert
FCM: NON-DROP FRAME

001  A001     V     C        01:00:00:00 01:00:04:00 10:00:00:00 10:00:04:00
* FROM CLIP NAME: A001_C003.mov
001  A001     A     C        01:00:00:00 01:00:04:00 10:00:00:00 10:00:04:00
002  A001     V     C        01:00:04:00 01:00:04:00 10:00:04:00 10:00:04:00
002  B001     V     D    025 02:00:00:00 02:00:06:00 10:00:04:00 10:00:10:00
* FROM CLIP NAME: A001_C003.mov
* TO CLIP NAME: B001_C007.mov
003  BL       V     C        00:00:00:00 00:00:02:00 10:00:10:00 10:00:12:00
004  AX       V2    C        00:00:00:00 00:00:01:00 10:00:01:00 10:00:02:00
* FROM CLIP NAME: DROHNE_0012.mp4
"""


def test_edl_with_dissolve_black_and_second_track(tmp_path):
    p = tmp_path / "k.edl"
    p.write_text(EDL)
    cl = cutlist.read(str(p), cameras=["C001"])
    assert seq(cl) == [("A001", 0, 1), ("DROHNE", 1, 1), ("A001", 2, 2), ("B001", 4, 6)]
    e = cutlist.evaluate(cl)
    assert e["never_used"] == ["C001"] and e["without_camera"] == 2
    assert cutlist.rows(cl)[3]["timecode"] == "10:00:04:00"
    assert [c.clip for c in cl.cuts][3] == "B001_C007.mov"


def test_edl_with_the_wrong_rate_is_refused(tmp_path):
    p = tmp_path / "k.edl"
    p.write_text("001  A001     V     C        01:00:00:00 01:00:04:00 10:00:00:29 10:00:04:28\n")
    with pytest.raises(ValueError, match="10:00:00:29 passt nicht zu 25"):
        cutlist.read(str(p))
    assert seq(cutlist.read(str(p), fps=Fraction(30))) == [("A001", 0, 3.967)]


def test_drop_frame_timecode_both_ways():
    fps = cutlist.fps_of("29.97")
    for tc in ("00:00:59;29", "00:01:00;02", "00:10:00;00", "01:00:00;00", "10:09:59;29"):
        assert cutlist.tc_string(cutlist.tc_seconds(tc, fps), fps, True) == tc
    assert abs(float(cutlist.tc_seconds("01:00:00;00", fps)) - 3600) < 0.01
    assert cutlist.fps_of("25") == Fraction(25)


def test_command_line_writes_all_formats(tmp_path, capsys):
    p = tmp_path / "k.edl"
    p.write_text(EDL)
    out = [tmp_path / f"cuts.{e}" for e in ("json", "csv", "txt")]
    cli.main(["cuts", str(p)] + [x for o in out for x in ("-o", str(o))])
    text = capsys.readouterr().out
    assert "4 Kamerablöcke" in text and "B001" in text
    data = json.loads(out[0].read_text(encoding="utf-8"))
    assert len(data["cuts"]) == 4 and data["cameras"][0]["camera"] == "B001"
    with open(out[1], encoding="utf-8-sig") as f:
        assert [r["camera"] for r in csv.DictReader(f, delimiter=";")] == ["A001", "DROHNE", "A001", "B001"]
    # one "seconds camera" line per block, last line is the end – what LZ Multicam Planner reads
    assert out[2].read_text(encoding="utf-8").splitlines() == \
        ["# Konzert", "0.000\tA001", "1.000\tDROHNE", "2.000\tA001", "4.000\tB001", "10.000\tEnde"]


def test_own_export_can_be_read_back(tmp_path):
    """The reference timeline has cameras stacked on lanes; only the top one is seen."""
    from pathlib import Path
    cl = cutlist.read(str(Path(__file__).parent / "fixtures" / "reference_output.fcpxml"))
    assert cl.cuts and all(a.start + a.duration <= b.start + 1e-9 for a, b in zip(cl.cuts, cl.cuts[1:]))
    assert not any(c.camera.startswith("TENTACLE") for c in cl.cuts)


def test_window_evaluates_and_writes_next_to_the_source(tmp_path):
    from lzsync.gui import Api
    p = tmp_path / "Konzert.edl"
    p.write_text(EDL)
    d = Api().cuts({"source": str(p), "fps": "25", "project": "", "byName": False})
    assert d["blocks"] == 4 and d["edl"] and d["projects"] == []
    for ext in ("csv", "json", "txt"):
        assert (tmp_path / f"Konzert - Schnittfolge.{ext}").exists()
    body = project('<asset-clip ref="a" offset="0s" duration="4s"/>', "Lang") + project('<asset-clip ref="b" offset="0s" duration="2s"/>', "Kurz")
    x = tmp_path / "x.fcpxml"
    x.write_text(HEAD % ("", body), encoding="utf-8")
    d = Api().cuts({"source": str(x)})
    assert d["projects"] == ["Lang", "Kurz"] and d["project"] == "Lang"  # first one, the others to choose from
    assert Api().cuts({"source": str(x), "project": "Kurz"})["duration"] == 100
    p.write_text("kein Schnitt")
    assert "keine Schnittereignisse" in Api().cuts({"source": str(p)})["error"]
