<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/lzm_hauptlogo_offwhite.svg" />
    <img src="docs/brand/lzm_hauptlogo_navy.svg" alt="Lars Zumpe Medienproduktion" width="220" />
  </picture>
</p>

<h1 align="center">LZ Multicam Sync</h1>

[Product page](https://multicam-sync.zumpelars.de/en/) · [Downloads](https://multicam-sync.zumpelars.de/en/#download) · Free to use.

<p align="center">
  <b>Multicam and audio sync for post-production on macOS and Windows.</b><br />
  Drop in a shoot day, get every camera and recorder on one timeline – with a reason for every clip.
</p>

<p align="center">
  <a href="https://github.com/larszu/lz-multicam-sync/releases/latest">
    <img src="https://img.shields.io/badge/Download-macOS%20%26%20Windows-1D324F?style=for-the-badge&logo=github&logoColor=white" alt="Download LZ Multicam Sync for macOS and Windows" height="40" />
  </a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/app-light.png" />
    <img src="docs/screenshots/app-dark.png" alt="LZ Multicam Sync — solved timeline per device, reference clock, drift and timecode offset per camera" width="860" />
  </picture>
</p>

---

## Why LZ Multicam Sync

- **One clock model per device.** Every camera and recorder gets an offset *and*
  a drift in ppm. A camera that runs 25 ppm fast is 0.2 s off after two hours –
  a single offset per clip cannot fix that, a clock model can.
- **Solved together, not clip by clip.** Every audio match becomes an equation;
  all of them are solved at once with robust least squares. A wrong match shows
  up as an outlier and drops out instead of dragging the timeline.
- **Timecode understood.** Rec-run and free-run are detected per camera, a
  timecode that rolls over midnight is unwrapped, jammed recorders are checked
  against each other, and a timecode that jumps between files (re-jam, battery
  swap) is reported from the audio instead of trusted blindly.
- **Short clips found.** One-second takes that other tools leave as *not synced*
  are searched inside the narrow window their neighbouring files allow, and
  confirmed against a second device.
- **Watch it sort.** The timeline shows the real clips while the engine works:
  input order, timecode islands, every audio match pulling clips into place,
  then the solved result.
- **Sub-frame audio.** Audio-only clips keep their exact position through the
  in-point (1/48000 s); video snaps to the nearest frame.
- **Honest output.** Per clip: method, confidence, measurement points, residual.
  Per device: timecode mode, drift, timecode offset to the reference. Material
  from outside the shoot stays out of the timeline.
- **The right file for every editor.** Reads `.fcpxml`, `.fcpxmld` bundles
  (also zipped) or a plain media folder. Writes an **XML for DaVinci Resolve
  and Premiere Pro** with fixed tracks – one video track per camera, one audio
  track per device *and channel*, so every lavalier and every recorder channel
  lands on its own track, picture and sound linked – and an **FCPXML for Final
  Cut Pro** with the real video formats (5.8K open gate, vertical, 29.97 …) and
  all audio channels.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/live-timeline-light.gif" />
    <img src="docs/screenshots/live-timeline-dark.gif" alt="Live timeline: clips start in input order, audio matches pull them into place, the solver settles the final positions" width="820" />
  </picture>
</p>

## How it compares

What an established commercial sync tool did with a real shoot (90 files, 11 devices) and what LZ Multicam Sync does differently. Details: [docs/referenz-analyse.md](docs/referenz-analyse.md).

| | **LZ Multicam Sync** | Reference tool (observed) |
| --- | --- | --- |
| Time model | **Offset + drift per device, solved globally** | offset per clip |
| Rec-run / free-run timecode | **Detected per camera** | used |
| Timecode over midnight | **Unwrapped** | – |
| Clips under ~5 s | **Searched in the neighbour window, cross-checked** | left as *Not synced* |
| Clip recorded hours before the shoot | **Kept out, with a note** | placed at timeline start |
| Groups without a link to the rest | **Kept in sync among themselves** | – |
| Explanation per clip | **Method, confidence, residual** | match quality |
| Live view while syncing | **Real clips moving into place** | progress bar |
| Export for Resolve / Premiere | **XML with fixed tracks per device and channel** | XML / FCPXML |
| Duplicated files | **Detected, kept on their own tracks** | – |
| Price | **Free to use** | commercial |

## Accuracy

- **Project-sized synthetic shoot** (`benchmarks/scale.py`: 2 h, 9 devices, 76
  files, rec-run, drift −40…+25 ppm, midnight rollover, short clips): 75/76
  placed – the missing one is deliberately unrelated audio –, largest error
  0.17 ms, every drift within 0.1 ppm, 2:40 min on an Apple-Silicon Mac.
- **Real wedding from the archive** (one Panasonic camera with 432 files, a
  Deity PR4 and two DBTX lavalier recorders, 14 h of timecode across midnight):
  438/438 files placed in 34 s with cached audio – 114 by their own audio
  match, 262 by camera timecode between audio anchors, 56 morning files by
  timecode only. The three recorders agree within 31 ms; the engine reported
  two timecode jumps the audio revealed (the PR4 1.45 s between files, the
  camera 2.28 s across a battery swap) instead of silently trusting them.
- **Real shoot, metadata only** (anonymised fixture in `tests/fixtures`):
  timecode mode of every camera detected, layout inside each free-run camera
  matches the reference tool within 0.25 s – the rest is clock drift that only the audio
  pass measures.
- Open: audio run against the real material of that shoot.

## Download & first start

[Releases](https://github.com/larszu/lz-multicam-sync/releases/latest):

| | |
| --- | --- |
| **Windows** `.exe` | ffmpeg included. Unsigned: *More info → Run anyway*. |
| **macOS** `.dmg` (Apple Silicon) | needs ffmpeg: `brew install ffmpeg`. Signed and notarised by Apple. |

**Updates:** at start the app asks GitHub whether a newer version exists – nothing
else is sent, nothing is loaded. Click the version number to see the changes, then
download, then open: three separate clicks. The package for your system is compared
with size and SHA-256 of the release; a mismatch is thrown away. You put
the new version in place yourself and the installed one stays untouched until then.

Pick an FCPXML or a media folder (or drop it on the window), press
**Synchronisieren**; the result is written next to it as `… - lzsync.fcpxml`
and imports into Resolve or Final Cut Pro. Started with arguments, the same
file is the command-line tool.

## Command line

```bash
lzsync analyze "Shoot.fcpxml" --json sync.json        # FCPXML / .fcpxmld
lzsync analyze /Volumes/DRIVE/01_FOOTAGE              # or a media folder
lzsync compare "Shoot - lzsync.fcpxml" "Shoot - other tool.fcpxml"
```

| Option | Effect |
| --- | --- |
| `--remap OLD=NEW` | replace a path prefix when the drive is named differently |
| `--reference DEVICE` | reference clock (default: the audio recorder with the most recording time) |
| `--jammed A,B,C` | devices sharing jammed timecode – linked even without audio |
| `--channels first` | first channel only instead of a mix (phase cancellation) |
| `--no-audio` | timecode and metadata only |
| `--split-gap S` | pause in seconds after which a free-run camera starts a new island |

## A clock in the picture

Nothing was jammed and there is no usable sound? If a running timecode is visible
somewhere – a phone, a slate, another camera's display – *Uhr im Bild ablesen*
turns it into an anchor for the clock model: choose the clip, draw a frame around
the digits, *Ablesen*. A good second of frames is read, misread ones drop out, and
the frame rate follows from the counting. Two cameras that filmed the same clock are
linked; if the picture shows the timecode of a free-running camera, enter that
camera's name as the clock. One phone video of all camera displays, added to the
shoot, therefore links every camera.

Text recognition: macOS brings it along, elsewhere [Tesseract](https://github.com/tesseract-ocr/tesseract)
is used if installed; otherwise type the timecode. Everything stays on the computer.
The anchors are kept in `… - Uhren.json` next to the source and used by every run.

```bash
lzsync clock SHOOT --clip CAM_A/A0001.MP4 --at 12.5 --box 0.3,0.4,0.4,0.2 --clock Phone
lzsync clock SHOOT --clip CAM_B/B0007.MP4 --at 3 --tc 01:42:37:04 --clock Phone
```

## Which camera was used how much

*Schnitt auswerten* in the window, or `lzsync cuts`, reads a finished edit – FCPXML
or a CMX3600 EDL – and tells which camera is on air when, its share, number of
blocks, average and longest block, and which camera was never cut to. It counts
what the viewer sees: the topmost video layer wins, titles and logos do not hide a camera,
multicam angles, compound and synchronised clips are opened, and a jump cut inside
one camera is no change of camera. An EDL lists only used material; add the rest
of the crew with `--cameras`.

```bash
lzsync cuts "Edit.fcpxml" -o cuts.json -o cuts.csv
lzsync cuts "Edit.edl" --fps 29.97 --cameras CAM_A,CAM_B,CRANE -o cuts.txt
```

`.json` holds the cuts and the evaluation, `.csv` the cuts; the `.txt` list feeds the
animated camera map in [LZ Multicam Planner](https://github.com/larszu/lz-multicam-planner).
The camera is the media folder (FCPXML) or the reel (EDL); `--by name` takes it
from the file name instead.

## How it works

1. **Islands.** Clips whose relative timing is known form an island: all clips of a
   free-run camera, or each file of a rec-run camera on its own.
2. **Coarse match.** Log-energy envelope at 100 Hz with the trend removed;
   masked normalised cross-correlation between islands of different devices –
   gaps between clips do not count. Every lag is judged by its own overlap
   (ncc · √overlap, robustly normalised), so half an hour of weak but real
   correlation beats twenty seconds of chance.
3. **Fine match.** GCC-PHAT on the raw audio at up to 40 places of each overlap,
   sub-sample peak, robust line fit.
4. **Global solve.** `global = offset + t · (1 + ppm)` per device; audio matches
   plus weak hints from timecode, wall-clock time and `--jammed`; Huber IRLS.
5. **Checks.** A camera cannot record two files at once; short-clip window
   search; out-of-session material.
6. **Output.** FCPXML has no tracks, only lanes, and Resolve packs connected
   audio onto the next free track – so a recorder ends up between camera clips.
   lzsync therefore writes two files: FCP7 XML (`… - lzsync.xml`) with explicit
   tracks for Resolve and Premiere, structured the way Resolve exports it
   itself, and FCPXML 1.10 (`… - lzsync.fcpxml`) for Final Cut Pro with real
   `<format>`s, `audioChannels` and an `audio-channel-source` per clip. Files of
   one device that overlap (copies, a second card) get an extra track group.

Background and sources: [docs/forschung.md](docs/forschung.md).

## Build from source

Requires Python 3.10+ and ffmpeg.

```bash
python3.12 -m venv .venv && .venv/bin/pip install -e '.[dev,gui]'
.venv/bin/pytest                 # tests
.venv/bin/lzsync-gui             # window
sh packaging/build_mac.sh        # app + DMG into dist/
```

The window is HTML/CSS in the system web view (pywebview), designed to the
Lars Zumpe Medienproduktion web guidelines; open `lzsync/ui/index.html?demo=sim`
in a browser to see the live timeline without Python. A `v*` tag builds the
Windows EXE and macOS DMG with GitHub Actions and attaches them to the release.

Built with Python, NumPy, SciPy, pywebview and ffmpeg.

## Author & support

Built and maintained by **Lars Zumpe** — Lars Zumpe Medienproduktion.
If it saves you an evening of lining up clips: [PayPal](https://paypal.me/larszumpe).
Donations are optional; the app stays free.

## License

Proprietary – free to use, source published for transparency, not open
source. See [LICENSE](LICENSE). Bundled: Public Sans (SIL OFL 1.1,
`lzsync/ui/assets/OFL-public-sans.txt`); the Windows EXE contains ffmpeg (GPL,
[gyan.dev builds](https://www.gyan.dev/ffmpeg/builds/)). Every build writes the
licence texts of its bundled parts (`packaging/drittlizenzen.py`) and stops if
one is missing; the app shows them behind the version number. The Lars Zumpe
Medienproduktion logo and signet are trademarks of Lars Zumpe.
