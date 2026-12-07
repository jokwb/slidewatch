"""Watch a running PowerPoint slideshow through COM (Windows + pywin32).

A background thread polls PowerPoint a few times per second and reports
slide changes on :attr:`PowerPointWatcher.events` as tuples:

    ("slide", slide_number, notes_text, presentation_name)
    ("end",)                       slideshow closed
    ("status", text)               human-readable state for the console

Polling (instead of COM event sinks) keeps PowerPoint and Timekeeper fully
decoupled: nothing breaks if PowerPoint is started, closed or restarted
while Timekeeper runs, and a busy PowerPoint never freezes the console.
"""

import queue
import sys
import threading
import time

try:  # pywin32 is optional: without it slide triggers are simply unavailable
    import pythoncom
    import win32com.client
    AVAILABLE = sys.platform == "win32"
except ImportError:
    pythoncom = None
    AVAILABLE = False

UNAVAILABLE_REASON = (
    "" if AVAILABLE else
    "Slide triggers need Windows and the pywin32 package "
    "(included in Timekeeper.exe; from source: pip install pywin32).")


def _notes_text(slide):
    """Text of the speaker notes of a slide ('' if there are none)."""
    try:
        return str(slide.NotesPage.Shapes.Placeholders(2).TextFrame.TextRange.Text)
    except Exception:
        pass
    parts = []
    try:
        for shape in slide.NotesPage.Shapes:
            try:
                if shape.HasTextFrame and shape.TextFrame.HasText:
                    parts.append(str(shape.TextFrame.TextRange.Text))
            except Exception:
                continue
    except Exception:
        pass
    return "\n".join(parts)


class PowerPointWatcher:
    POLL = 0.3          # seconds between polls while PowerPoint runs
    IDLE_POLL = 2.0     # seconds between attempts to find PowerPoint

    def __init__(self):
        self.events = queue.Queue()
        self._stop = threading.Event()
        self._thread = None
        self.status = UNAVAILABLE_REASON or "Starting…"

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if not AVAILABLE or self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="powerpoint", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(2.0)
        self._thread = None
        self._set_status("Slide triggers are off.")

    def _set_status(self, text):
        if text != self.status:
            self.status = text
            self.events.put(("status", text))

    def _run(self):
        pythoncom.CoInitialize()
        try:
            app = None
            in_show = False
            last = None
            while not self._stop.is_set():
                if app is None:
                    try:
                        app = win32com.client.GetActiveObject("PowerPoint.Application")
                    except Exception:
                        app = None
                        if in_show:
                            self.events.put(("end",))
                            in_show, last = False, None
                        self._set_status("Waiting for PowerPoint…")
                        self._stop.wait(self.IDLE_POLL)
                        continue
                try:
                    count = app.SlideShowWindows.Count
                    if count < 1:
                        if in_show:
                            self.events.put(("end",))
                            in_show, last = False, None
                        self._set_status("PowerPoint is open, no slideshow running.")
                        self._stop.wait(self.POLL * 2)
                        continue
                    window = app.SlideShowWindows(1)
                    view = window.View
                    try:
                        slide = view.Slide
                        number = int(slide.SlideIndex)
                    except Exception:
                        # black/white screen or the "end of slideshow" page
                        self._stop.wait(self.POLL)
                        continue
                    try:
                        name = str(window.Presentation.Name)
                    except Exception:
                        name = ""
                    in_show = True
                    key = (name, number)
                    if key != last:
                        last = key
                        self.events.put(("slide", number, _notes_text(slide), name))
                        self._set_status("Slideshow running: %s, slide %d." % (name, number))
                except Exception:
                    # PowerPoint was closed or is busy (e.g. a modal dialog)
                    app = None
                    self._stop.wait(self.POLL)
                    continue
                self._stop.wait(self.POLL)
        finally:
            pythoncom.CoUninitialize()


def wait_for_status(watcher, timeout=5.0):
    """Test helper: wait until the watcher reports a status."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            event = watcher.events.get(timeout=0.1)
        except queue.Empty:
            continue
        if event[0] == "status":
            return event[1]
    return None
