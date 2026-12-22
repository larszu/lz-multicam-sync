"""Clock in the picture: reading, averaging, and what it does to the clock model."""
import random
import re
import subprocess
from fractions import Fraction
from pathlib import Path

import pytest

from lzsync import cli, clockread, engine
from lzsync.clockread import Anchor, fit, parse_tc
from lzsync.cutlist import tc_string
from lzsync.media import tool
from lzsync.model import Clip


def test_parse_is_tolerant_but_does_not_guess():
    assert parse_tc("01:42:37:04") == (1, 42, 37, 4, False)
    assert parse_tc(" TC 01.42 37;04 ") == (1, 42, 37, 4, True)
    assert parse_tc("01423704") == (1, 42, 37, 4, False)
    assert parse_tc("O1:42:37:04")[0] == 1
    for bad in ("", "1:42:37:04", "01:42:37", "01:62:37:04", "25:00:00:00", "012423704"):
        assert parse_tc(bad) is None, bad


def display(n, video=25, start=3600.0, seconds=1.1, drop=False, t0=4.0, seed=0, wrong=0):
    """What a camera sees that films a counter with n frames per second."""
    rng, out = random.Random(seed), []
    for k in range(round(video * seconds)):
        t = t0 + k / video
        tc = tc_string(int((start + t) * float(n)) / float(n) + 1e-6, Fraction(n), drop)
        out.append((t, tc))
    for k in rng.sample(range(len(out)), wrong):
        t, tc = out[k]
        out[k] = (t, rng.choice([tc[:-1] + str((int(tc[-1]) + 5) % 10), "", "88:88", tc[:6] + "0" + tc[7:]]))
    return out


@pytest.mark.parametrize("n", [24, 25, 30, 50, 60])
def test_rate_follows_from_the_counting(n):
    r = fit(display(n), assumed=Fraction(25))
    assert (r.fps, r.fps_sure) == (str(n), True)
    a = Anchor("A", "x", r.t, r.tc, r.fps)
    assert abs(a.seconds() - r.t - 3600) <= 1 / n


@pytest.mark.parametrize("video", [100, 120, Fraction(120000, 1001), 240])
@pytest.mark.parametrize("n", [25, 30])
def test_slow_motion_clip_reads_a_full_second(video, n, monkeypatch):
    """A 100p clip needs more than 66 frames for a second; the clock still counts 25."""
    rate = Fraction(n * 1000, 1001) if n == 30 and Fraction(video).denominator == 1001 else Fraction(n)
    shown = lambda k: tc_string(int((3600.2 + k / float(video)) * float(rate) + 1e-6) / float(rate) + 1e-6, rate)
    monkeypatch.setattr(clockread, "tool", lambda name: name)

    def ffmpeg(cmd, **kw):
        every = int(re.search(r"mod\(n,(\d+)\)", cmd[cmd.index("-vf") + 1]).group(1)) if "mod(n" in " ".join(cmd) else 1
        for k in range(int(cmd[cmd.index("-frames:v") + 1])):
            Path(cmd[-1] % (k + 1)).write_text(shown(k * every))
        return subprocess.CompletedProcess(cmd, 0, b"", b"")
    monkeypatch.setattr(clockread.subprocess, "run", ffmpeg)
    seen = []
    r = clockread.read_clip("x.mov", 0.0, (0, 0, 1, 1), Fraction(video), recognise=lambda ps: seen.extend(ps) or [Path(p).read_text() for p in ps])
    assert r.fps_sure and round(float(r.fps)) == n and len(seen) <= 66
    assert abs(Anchor("A", "x", r.t, r.tc, r.fps).seconds() - r.t - 3600.2) <= 1.1 / n


def test_slow_motion_rate_is_never_taken_for_the_clock():
    r = fit(display(25, video=100, seconds=0.3), assumed=Fraction(100))
    assert (r.fps, r.fps_sure) == ("25", False)


def test_misread_frames_drop_out():
    good, bad = fit(display(25)), fit(display(25, wrong=9, seed=3))
    a = lambda r: Anchor("A", "x", r.t, r.tc, r.fps).seconds() - r.t
    assert abs(a(good) - a(bad)) < 0.041 and bad.used < bad.seen


def test_drop_frame_and_ntsc():
    r = fit(display(Fraction(30000, 1001), video=30, drop=True), assumed=Fraction(30000, 1001))
    assert r.fps == "29.97" and ";" in r.tc


def test_short_glimpse_does_not_claim_a_rate():
    r = fit(display(50, seconds=0.2)[:4], assumed=Fraction(50))
    assert not r.fps_sure and r.fps == "50"
    assert fit([(0, "nichts")]) is None


def clip(dev, name, dur, tc=None):
    return Clip(id=f"{dev}{name}", name=name, device=dev, path=None, tc_start=Fraction(tc) if tc is not None else None,
                duration=Fraction(dur), frame_duration=Fraction(1, 25))


def test_two_cameras_meet_at_the_same_clock():
    """No sound, no timecode: a phone clock filmed by both, once across midnight."""
    clips = [clip("A", "a.mov", 100), clip("B", "b.mov", 100), clip("C", "c.mov", 50)]
    anchors = (Anchor("A", "a.mov", 10.0, "23:59:50:00", "25", "Handy"), Anchor("B", "b.mov", 5.0, "00:00:15:00", "25", "Handy"),
               Anchor("C", "c.mov", 5.0, "12:00:00:00", "25", "andere Uhr"))
    res = engine.run(clips, engine.Options(use_audio=False, anchors=anchors), log=lambda s: None)
    at = {r.clip.device: r for r in res.clips}
    assert at["B"].start - at["A"].start == pytest.approx(30.0, abs=0.001)  # 25 s later, seen 5 s earlier in the clip
    assert at["A"].method == "timecode" and "Uhr im Bild" in at["A"].note
    assert at["C"].start is None and any("andere Uhr" in w and "nur in einer" in w for w in res.warnings)
    assert set(res.drift_ppm) <= {"A", "B", "C"}


def test_display_of_another_camera_links_to_its_timecode():
    clips = [clip("CAM", "c1.mov", 60, 36000), clip("CAM", "c2.mov", 60, 36300), clip("X", "x.mov", 90)]
    res = engine.run(clips, engine.Options(use_audio=False, anchors=(Anchor("X", "x.mov", 20.0, "10:05:30:00", "25", "CAM"),)),
                     log=lambda s: None)
    at = {r.clip.name: r.start for r in res.clips}
    assert at["x.mov"] - at["c2.mov"] == pytest.approx(10.0, abs=0.03)


def test_one_phone_video_of_all_displays_links_the_cameras():
    """Nothing was jammed: walk round with the phone once and film every camera's timecode."""
    clips = [clip("A", "a1.mov", 60, 36000), clip("A", "a2.mov", 60, 36100), clip("B", "b1.mov", 60, 50000), clip("B", "b2.mov", 60, 50200),
             clip("HANDY", "rundgang.mov", 40)]
    anchors = (Anchor("HANDY", "rundgang.mov", 5.0, "10:03:00:00", "25", "A"), Anchor("HANDY", "rundgang.mov", 25.0, "13:55:00:00", "25", "B"))
    res = engine.run(clips, engine.Options(use_audio=False, anchors=anchors), log=lambda s: None)
    at = {r.clip.name: r.start for r in res.clips}
    # A showed 36180 at 5 s, B 50100 at 25 s: B's clock is 13900 s ahead of A's
    assert at["b1.mov"] - at["a1.mov"] == pytest.approx(50000 - 36000 - 13900, abs=0.05)
    assert all(r.group == 0 for r in res.clips)


def test_anchors_that_cannot_work_are_named():
    clips = [clip("A", "a.mov", 10), clip("A", "b.mov", 10)]
    anchors = (Anchor("A", "a.mov", 50.0, "10:00:00:00"), Anchor("Z", "z.mov", 1.0, "10:00:00:00"), Anchor("A", "b.mov", 1.0, "10:00:00:00", "25", "A"))
    res = engine.run(clips, engine.Options(use_audio=False, anchors=anchors), log=lambda s: None)
    assert sum("übersprungen" in w for w in res.warnings) == 3
    for tc, fps in (("10:00:00:25", "25"), ("murks", "25"), ("10:00:00;10", "25")):
        with pytest.raises(ValueError):
            Anchor("A", "a", 1, tc, fps).check()


# ── with pictures: a counter in Pillow's built-in font, as a phone would show it ──


def draw(text):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("L", (640, 240), 0)
    ImageDraw.Draw(img).text((320, 120), text, 255, ImageFont.load_default(72), anchor="mm")
    return np.asarray(img)


@pytest.fixture(scope="module")
def movie(tmp_path_factory):
    p = tmp_path_factory.mktemp("m") / "CAM" / "uhr.mov"
    p.parent.mkdir()
    raw = b"".join(draw(tc_string(6157 + k / 25, Fraction(25))).tobytes() for k in range(75))
    subprocess.run([tool("ffmpeg"), "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "640x240", "-r", "25", "-i", "-",
                    "-c:v", "mpeg4", "-q:v", "2", str(p)], input=raw, check=True)
    return p


def test_frames_carry_their_clip_time(movie, tmp_path):
    """The crop at second 1.0 is frame 25 exactly – compared with the drawing, not with OCR."""
    import numpy as np
    pics = clockread.frames(str(movie), 1.0, (0, 0, 1, 1), 25, 5, str(tmp_path))
    assert [round(t, 3) for t, _ in pics] == [1.0, 1.04, 1.08, 1.12, 1.16]
    raw = subprocess.run([tool("ffmpeg"), "-v", "error", "-i", pics[3][1], "-vf", "crop=iw-40:ih-40:20:20,scale=640:240",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    got = np.frombuffer(raw, np.uint8).reshape(240, 640).astype(float)
    diff = [abs(got - draw(tc_string(6157 + k / 25, Fraction(25)))).mean() for k in range(75)]
    assert int(np.argmin(diff)) == 28
    (tmp_path / "2").mkdir()
    second = clockread.frames(str(movie), 1.0, (0, 0, 1, 1), 25, 2, str(tmp_path / "2"), every=3)
    assert [round(t, 3) for t, _ in second] == [1.0, 1.12] and Path(second[1][1]).read_bytes() == Path(pics[3][1]).read_bytes()
    assert clockread.still(str(movie), 1.0)[:2] == b"\xff\xd8"


def engines():
    found = []
    try:
        tool("tesseract")
        found.append(clockread._tesseract)
    except FileNotFoundError:
        pass
    if clockread.recognizer() is clockread._vision:
        found.append(clockread._vision)
    return found


@pytest.mark.skipif(not engines(), reason="keine Texterkennung auf diesem Rechner")
@pytest.mark.parametrize("recognise", engines())
def test_reads_a_filmed_counter(movie, recognise):
    r = clockread.read_clip(str(movie), 0.6, (0.1, 0.3, 0.8, 0.4), Fraction(25), recognise=recognise)
    assert r is not None and r.fps == "25"
    a = Anchor("CAM", "uhr.mov", r.t, r.tc, r.fps)
    assert abs(a.seconds() - 0.02 - (6157 + r.t)) < 0.001


def test_folders_with_dots_in_the_name_keep_files_apart(tmp_path):
    a, b, bundle = (tmp_path / n for n in ("2026.12.22 Hochzeit", "2026.12.23 Messe", "Schnitt.fcpxmld"))
    for d in (a, b, bundle):
        d.mkdir()
    assert clockread.sidecar(f"{a}/") == f"{a} - Uhren.json" != clockread.sidecar(str(b))
    assert clockread.sidecar(str(bundle)) == str(tmp_path / "Schnitt - Uhren.json")
    assert clockread.sidecar(str(tmp_path / "Schnitt.fcpxml")) == str(tmp_path / "Schnitt - Uhren.json")


def test_command_line_keeps_anchors_next_to_the_source(movie, capsys):
    src = str(movie.parent.parent)
    cli.main(["clock", src, "--clip", "uhr.mov", "--at", "1", "--tc", "01:42:38:00", "--clock", "Handy"])
    assert "1 Anker" in capsys.readouterr().out
    a, = clockread.load(clockread.sidecar(src))
    assert (a.device, a.clip, a.t, a.tc, a.clock) == ("CAM", "uhr.mov", 1.0, "01:42:38:00", "Handy")
    text, _ = cli.analyze(src, no_audio=True, log=lambda s: None)
    assert "nur in einer Aufnahme abgelesen" in text
    cli.main(["clock", src, "--remove", "1"])
    assert clockread.load(clockread.sidecar(src)) == []


def test_window_reads_and_remembers(movie, monkeypatch):
    from lzsync.gui import Api
    api, src = Api(), str(movie.parent.parent)
    d = api.clock_open(src)
    assert [(c["device"], c["name"], c["found"]) for c in d["clips"]] == [("CAM", "uhr.mov", True)] and d["anchors"] == []
    assert api.clock_still(0, 1.0)["image"].startswith("data:image/jpeg;base64,")
    monkeypatch.setattr(clockread, "recognizer", lambda: lambda paths: [tc_string(6158 + k / 25, Fraction(25)) for k in range(len(paths))])
    r = api.clock_read(0, 1.0, [0.1, 0.3, 0.8, 0.4], "")
    assert (r["fps"], r["used"]) == ("25", r["seen"])
    one = dict(device="CAM", clip="uhr.mov", t=r["t"], tc=r["tc"], fps=r["fps"], clock="Handy")
    assert api.clock_save([one]) == {"anchors": [one]}
    assert api.clock_open(src)["anchors"] == [one]
    assert "kein Timecode" in api.clock_save([dict(one, tc="99:00:00:00")])["error"]
    api.clock_save([])
