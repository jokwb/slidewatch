"""Turn PowerPoint slide changes into timer commands (pure logic, no COM).

Two ways to tie slides to the agenda:

* a line's "Start at slide" number, and
* tags in a slide's speaker notes, e.g. ``[timer: next]``,
  ``[timer: Q&A]`` (a line label), ``[timer: line 3]``, ``[timer: pause]``.

Slide triggers only move the agenda forward. Going back a slide to show
something again does not restart an earlier item.
"""

import re

TAG = re.compile(r"\[\s*timer\s*:?\s*([^\]]*)\]", re.IGNORECASE)
SIMPLE = {"start": "start", "resume": "start", "go": "start", "pause": "pause",
          "stop": "stop", "next": "next", "reset": "reset", "toggle": "toggle"}


def parse_notes(text):
    """Return the timer tags found in slide notes, in order."""
    if not text:
        return []
    return [m.group(1).strip() for m in TAG.finditer(text) if m.group(1).strip()]


class SlideRouter:
    def __init__(self, engine):
        self.engine = engine
        self.last_slide = None

    def reset(self):
        self.last_slide = None

    def _line_index(self, target):
        """'3', 'line 3', '#3' -> index 2; otherwise match a label."""
        lines = self.engine.lines
        m = re.fullmatch(r"(?:line\s*|#)?(\d+)", target, re.IGNORECASE)
        if m:
            i = int(m.group(1)) - 1
            return i if 0 <= i < len(lines) else None
        wanted = target.casefold()
        for i, line in enumerate(lines):
            if line.label.strip().casefold() == wanted:
                return i
        return None

    def _go_to(self, index):
        eng = self.engine
        if index == eng.index:
            if not eng.running:
                eng.command("start")
            return "start %d" % (index + 1)
        if index > eng.index or not eng.active:
            eng.command("select", index, True)
            return "line %d" % (index + 1)
        return None     # going back: leave the agenda alone

    def on_slide(self, slide, notes=""):
        """Call when the slideshow shows a slide. Returns a list of what
        happened (for the status bar)."""
        if slide == self.last_slide:
            return []
        self.last_slide = slide
        done = []
        for tag in parse_notes(notes):
            word = tag.casefold()
            if word in SIMPLE:
                self.engine.command(SIMPLE[word])
                done.append(SIMPLE[word])
                continue
            index = self._line_index(tag)
            if index is not None:
                result = self._go_to(index)
                if result:
                    done.append(result)
        if not done:
            matches = [i for i, line in enumerate(self.engine.lines) if line.slide == slide]
            if matches:
                forward = [i for i in matches if i >= self.engine.index]
                result = self._go_to(forward[0] if forward else matches[0])
                if result:
                    done.append(result)
        return done

    def on_show_end(self, action):
        self.last_slide = None
        if action == "pause":
            self.engine.command("pause")
            return ["pause"]
        if action == "stop":
            self.engine.command("stop")
            return ["stop"]
        return []
