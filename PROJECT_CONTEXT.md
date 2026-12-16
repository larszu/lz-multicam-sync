# PROJECT_CONTEXT – lz-multicam-sync
Stand 2026-12-16 · erzeugt aus Issues, PRs, Doku, git log, Memory (keine Chats) · Verifikationsstatus je Punkt: getestet / nur gebaut / unklar

## Zweck, Zielgruppe, Reife, Version
- Multicam- und Audio-Sync für die Postproduktion (macOS, Windows): Uhrmodell je Gerät (Versatz + Drift in ppm), globaler Solver, Live-Timeline, FCPXML/.fcpxmld rein, FCP7-XML (Resolve/Premiere) und FCPXML (Final Cut) raus (README; Memory: lz-multicam-sync).
- Zielgruppe: Videografen mit mehreren Kameras und Audiorecordern (README); Repo öffentlich, Lizenz proprietär, kostenlos nutzbar, Quellcode nur zur Transparenz (README "License"; PR #9).
- Reife: frühe Version, 0.x. Neuestes Release v0.5.0 vom 2026-11-17 (Release-Liste; PR #9, #10). Danach nur ein Kontakt-Commit am 2026-12-14 (48c129f).
- Technik: Python 3.10+, NumPy/SciPy, pywebview-Oberfläche (HTML/CSS), Tk als Rückfall, ffmpeg (README; Memory).

## Entscheidungen (Datum, Quelle, wer: Nutzer/KI)
- 2026-10-07: Fremdproduktnamen aus dem Repo entfernt, nur neutral "Referenzwerkzeug" (PR #4; Memory; Nutzer). Historie bewusst nicht bereinigt (Memory: Lars, 07.10.).
- 2026-10-07: Testdaten anonymisiert (FX3_A, TENTACLE_1 …); Kunden-/Vornamen und Echtdaten nie ins öffentliche Repo (Memory; Nutzer).
- 2026-10-08 (0.4.0): Resolve-/Premiere-XML mit festen Spuren je Gerät und Kanal; FCPXML separat für Final Cut (PR #6, README "How it works" 6; Umsetzung durch KI, Ziel von Nutzer, Beleg im PR).
- 2026-11-17 (0.5.0): proprietäre Lizenz wie lz-scopes/lz-display-cam, Oberfläche nach lzm-web (PR #9; Memory; Nutzer).
- 2026-11-17: Live-Timeline-Animation im neuen Design, per Skript aufgenommen (PR #10).
- 2026-12-14: Kontakt-E-Mail der Lizenz korrigiert (48c129f).
- Releases: v-Tag baut per Actions Windows-EXE (ffmpeg gebündelt) und macOS-DMG (README; .github/workflows/release.yml).
- Referenzuhr ist der Audiorecorder mit der meisten Aufnahmezeit (README Option `--reference`; PR #2 "richtige Referenzuhr").

## Abgelehnt oder verworfen (mit Grund)
- Nichts ausdrücklich als "not planned" geschlossen; es gibt keine geschlossenen Issues (gh issue list). Sonst: unbelegt.
- Einzelner Versatz je Clip wird als unzureichend gegenüber dem Uhrmodell dargestellt (README "Why"), kein Beschluss-Dokument dazu.

## Bekannte Bugs und Grenzen
- Audio-Lauf gegen das echte Material des Referenz-Drehs steht aus (README "Accuracy: Open"; Memory).
- macOS-DMG nur Apple Silicon, benötigt ffmpeg per Homebrew; beide Builds unsigniert (README "Download").
- Kamera-Timecode kann zwischen Dateien springen (PR #5); Engine meldet das, korrigiert es nicht blind (README).
- Kurzclips unter ca. 5 s werden nur im Nachbarfenster gesucht und gegen ein zweites Gerät bestätigt (README).
- Material von weit außerhalb des Drehs wird aus der Timeline gehalten (README).
- Keine bekannten offenen Bug-Issues (Issue-Liste).

## Verifikationsstand je Kernfunktion
| Funktion | Stand | Beleg |
| --- | --- | --- |
| Uhrmodell, Huber-Solver, DSP | getestet (Unit-Tests) | tests/test_dsp.py, test_synth.py; README "Accuracy" |
| Synthetischer Dreh (2 h, 9 Geräte, 76 Dateien) | getestet laut README: 75/76, max. Fehler 0,17 ms | README (benchmarks/scale.py), Messwerte nur behauptet |
| Echte Hochzeit, 438 Dateien | getestet laut README/Memory (0.3.0): 438/438 in 34 s | README; Memory (Lauf auf Z440); nicht in CI reproduzierbar |
| FCPXML lesen (inkl. gezipptes .fcpxmld) | getestet | tests/test_fcpxml.py; PR #1 |
| XML-Export Resolve/Premiere, FCPXML-Export | getestet (Struktur); Import in Zielprogramme unklar | tests/test_xmeml.py, test_fcpxml.py; kein Beleg für Resolve-/Final-Cut-Import im Repo |
| Oberfläche, Live-Timeline | nur gebaut / manuell | tests/test_ui_version.py prüft nur Version; PR #3, #10 |
| Windows-EXE / macOS-DMG | nur gebaut | release.yml; v0.5.0 Release |
| CI auf main | unklar: nur release.yml (Tag-Build), kein Testworkflow; letzter Lauf auf main war ein Dependabot-"Graph Update" (success, 2026-12-16) | .github/workflows; gh run list |
| Audio-Lauf gegen Echtmaterial des Referenz-Drehs | offen | README "Open" |

## Abhängigkeiten zu anderen LZ-Repos
- Gestaltung nach lzm-web / Brand Guide (PR #9; Skills lzm-web, lzm-brand).
- Lizenzmodell gleich wie lz-scopes und lz-display-cam (PR #9; Memory).
- lz-multicam-planner soll die Kamerakarten-Grafik aus der Zeitachse von #8 bauen (Issue #8).
- lz-camera-sync ist ein getrenntes Repo (Namensnähe), Abhängigkeit unbelegt.

## Offene Punkte (Issues)
- #7 Timecode vom Kameradisplay ablesen und als Uhr-Anker setzen (Anregung aus Sichtung 27.10.2026; Idee, nicht entschieden; noch nicht umgesetzt).
- #8 Schnittfolge aus FCPXML auslesen: Zeitachse je Kamera, Auswertung (Anteil, Durchschnittsdauer, nie geschnittene Kamera); Grafik gehört nach lz-multicam-planner (Idee, nicht umgesetzt).
- Aus Memory/README: Audio-Lauf gegen Echtmaterial plus `lzsync compare` mit Referenzergebnis (kein Issue vorhanden).

## Widersprüche Doku/Code
- Keine gefunden: Version 0.5.0 in pyproject.toml, lzsync/__init__.py und Release stimmen überein.
- Hinweis: Memory-Beschreibung nennt noch den Fremdproduktnamen; im Repo bewusst entfernt (PR #4). Memory-Notiz "Tk als Rückfall" und README-Beschreibung "pywebview" sind kein Widerspruch.
