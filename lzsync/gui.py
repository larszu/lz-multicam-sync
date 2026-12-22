"""Window (HTML/CSS in a native webview); falls back to Tk if no webview is available."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

from . import __version__

UI = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent)) / "lzsync" / "ui"
if not UI.exists():
    UI = Path(__file__).parent / "ui"


class Api:
    def __init__(self):
        self.window = None
        self.busy = False
        self.clock_source, self.clock_clips = None, []
        self.update_pkg = self.update_file = None
        self.update_cancel = threading.Event()
        self.updating = False

    # called from JS -------------------------------------------------------
    def version(self):
        return __version__

    def notices(self):
        """Licence texts of the bundled parts; written by packaging/drittlizenzen.py during the build."""
        f = UI / "THIRD_PARTY_NOTICES.txt"
        return f.read_text(encoding="utf-8") if f.exists() else None

    def pick_file(self):
        import webview
        r = self.window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=False,
                                           file_types=("FCPXML, EDL (*.fcpxml;*.fcpxmld;*.edl)", "Alle Dateien (*.*)"))
        return r[0] if r else None

    def pick_folder(self):
        import webview
        r = self.window.create_file_dialog(webview.FileDialog.FOLDER)
        return r[0] if r else None

    def exists(self, path):
        return bool(path) and os.path.exists(path)

    def run(self, opts: dict):
        if self.busy:
            return False
        self.busy = True
        threading.Thread(target=self._work, args=(opts,), daemon=True).start()
        return True

    def cuts(self, opts: dict):
        """Evaluate a finished edit; writes JSON, CSV and TXT next to it."""
        from . import cutlist
        try:
            src, project = opts["source"], opts.get("project") or None
            names = cutlist.projects(src)
            if len(names) > 1 and project is None:
                project = names[0]
            fps = cutlist.fps_of(opts["fps"]) if (opts.get("fps") or "").strip() else None
            cl = cutlist.read(src, project, "name" if opts.get("byName") else "folder", fps)
            stem = os.path.splitext(src.rstrip("/\\"))[0] + " - Schnittfolge"
            for ext in (".json", ".csv", ".txt"):
                cutlist.write(cl, stem + ext)
            return dict(cutlist.evaluate(cl), cuts=cutlist.rows(cl), projects=names, project=project,
                        edl=src.lower().endswith(".edl"), output=stem + ".csv")
        except Exception as e:  # shown in the window, never a crash
            return {"error": str(e)}

    # updates: three calls, three clicks (updates.py)
    def update_check(self):
        from . import updates
        r = updates.check()
        self.update_pkg = updates.Package(**r["package"]) if r.get("package") and r["state"] == "available" else None
        return dict(r, system=sys.platform)

    def update_download(self):
        if self.update_pkg is None or self.updating:
            return False
        self.updating = True
        self.update_cancel.clear()
        threading.Thread(target=self._download, args=(self.update_pkg,), daemon=True).start()
        return True

    def update_stop(self):
        self.update_cancel.set()

    def update_open(self):
        from . import updates
        try:
            updates.hand_over(self.update_file, self.update_pkg)
            return {}
        except Exception as e:
            return {"error": str(e)}

    def open_releases(self):
        import webbrowser

        from .updates import PAGE
        webbrowser.open(PAGE)

    def _download(self, pkg):
        from . import updates
        last = [-1]

        def progress(done, total):
            pct = done * 100 // total
            if pct != last[0]:
                last[0] = pct
                self._emit("update", {"state": "loading", "percent": pct})
        try:
            self.update_file = updates.download(pkg, Path.home() / "Downloads", progress, self.update_cancel.is_set)
            self._emit("update", {"state": "ready", "file": str(self.update_file)})
        except InterruptedError:
            self._emit("update", {"state": "stopped"})
        except Exception as e:
            self._emit("update", {"state": "broken", "error": str(e)})
        finally:
            self.updating = False

    # clock in the picture
    def clock_open(self, source, remap=""):
        from . import clockread
        from .cli import load
        try:
            clips, _ = load(source, [remap.strip()] if "=" in (remap or "") else [])
            self.clock_source, self.clock_clips = source, [c for c in clips if c.has_video]
            return {
                "clips": [dict(device=c.device, name=c.name, duration=float(c.duration),
                               found=bool(c.path and os.path.exists(c.path)),
                               fps=clockread._fps_text(1 / c.frame_duration) if c.frame_duration else "")
                          for c in self.clock_clips],
                "devices": sorted({c.device for c in clips if c.tc_start}),
                "anchors": [vars(a) for a in clockread.load(clockread.sidecar(source))],
                "reads": clockread.recognizer() is not None,
            }
        except Exception as e:
            return {"error": str(e)}

    def clock_still(self, k, t):
        import base64

        from . import clockread
        try:
            return {"image": "data:image/jpeg;base64," + base64.b64encode(clockread.still(self.clock_clips[k].path, t)).decode()}
        except Exception as e:
            return {"error": str(e)}

    def clock_read(self, k, t, box, fps=""):
        from . import clockread
        try:
            c = self.clock_clips[k]
            r = clockread.read_clip(c.path, t, box, 1 / c.frame_duration if c.frame_duration else None,
                                    clockread.fps_of(fps) if fps else None)
            if r is None:
                return {"error": "Im Rahmen ist kein Timecode lesbar. Rahmen enger um die Ziffern ziehen, einen schärferen Moment wählen oder abtippen."}
            return vars(r)
        except Exception as e:
            return {"error": str(e)}

    def clock_save(self, anchors):
        from . import clockread
        try:
            clockread.save([clockread.Anchor(**a).check() for a in anchors], clockread.sidecar(self.clock_source))
            return {"anchors": anchors}
        except Exception as e:
            return {"error": str(e)}

    def reveal(self, path):
        if sys.platform == "darwin":
            subprocess.run(["open", "-R", path])
        elif os.name == "nt":
            subprocess.run(["explorer", "/select,", os.path.normpath(path)])
        else:
            subprocess.run(["xdg-open", os.path.dirname(path)])

    # worker ---------------------------------------------------------------
    def _emit(self, fn, payload):
        self.window.evaluate_js(f"window.app && app.{fn}({json.dumps(payload, ensure_ascii=False)})")

    def _work(self, o):
        from .cli import analyze
        from .report import overview
        try:
            remap = [o["remap"].strip()] if "=" in (o.get("remap") or "") else []
            text, out, res, missing = analyze(
                o["source"], no_audio=bool(o.get("noAudio")), reference=(o.get("reference") or "").strip(),
                channels="first" if o.get("firstChannel") else "mix",
                jammed=[x.strip() for x in (o.get("jammed") or "").split(",") if x.strip()],
                remap=remap, log=lambda s: self._emit("log", s), with_result=True,
                progress=lambda t, d: self._emit("progress", {"type": t, "data": d}))
            data = overview(res)
            data.update(output=out, output_xml=os.path.splitext(out)[0] + ".xml", missing=missing, text=text)
            self._emit("done", data)
        except Exception as e:  # shown in the window, never a crash
            self._emit("failed", str(e))
        finally:
            self.busy = False


def _on_drop(api, e):
    files = (e.get("dataTransfer") or {}).get("files") or []
    if files and files[0].get("pywebviewFullPath"):
        api._emit("dropped", files[0]["pywebviewFullPath"])


def main():
    try:
        import webview
    except Exception:
        from .gui_tk import main as tk_main
        return tk_main()
    api = Api()
    api.window = webview.create_window(
        f"LZ Multicam Sync {__version__}", url=str(UI / "index.html"), js_api=api,
        width=1080, height=760, min_size=(720, 520), background_color="#132040")

    def wire():
        try:
            from webview.dom import DOMEventHandler
            api.window.dom.document.events.drop += DOMEventHandler(lambda e: _on_drop(api, e), True, True)
        except Exception:
            pass  # drag & drop is a convenience; the pick buttons always work

    webview.start(wire)


if __name__ == "__main__":
    main()
