"""Timer engine: pure logic, no GUI.

Everything that changes the timer goes through :meth:`Engine.command`, so the
console buttons, the global hotkeys and any future trigger source (for example
PowerPoint slide events) all drive the same code path.
"""

import time
from dataclasses import dataclass

from .model import COUNTDOWN
from .timefmt import display_seconds, format_mmss

NORMAL = "normal"
WARN = "warn"
CRITICAL = "critical"
OVERTIME = "overtime"
_PHASE_ORDER = {NORMAL: 0, WARN: 1, CRITICAL: 2, OVERTIME: 3}

COMMANDS = ("start", "pause", "toggle", "reset", "reset_all", "next",
            "previous", "select", "add_time", "plus_minute", "minus_minute")


@dataclass
class Snapshot:
    index: int = -1
    count: int = 0
    label: str = ""
    kind: str = COUNTDOWN
    running: bool = False
    started: bool = False      # line has been started at least once (elapsed > 0)
    text: str = "0:00"
    phase: str = NORMAL
    progress: float = 0.0      # 0..1, share of the line that has elapsed
    over_by: float = 0.0       # seconds past the end (0 if not over)
    remaining: float = 0.0     # seconds left on this line (negative = overtime)
    color: str = None          # per-line color override
    agenda_left: float = 0.0   # seconds left in the whole agenda from now
    has_end: bool = True


class Engine:
    def __init__(self, config, clock=time.monotonic):
        self.config = config
        self.clock = clock
        self.listeners = []
        self.index = 0
        self.running = False
        self._acc = 0.0           # elapsed seconds banked before the last start
        self._since = None        # clock value of the last start while running
        self.bonus = 0            # seconds added/removed with +/- minute
        self._fired = set()
        self._line_id = None
        self._sync_id()

    # ------------------------------------------------------------------ setup
    @property
    def lines(self):
        return self.config.lines

    def set_config(self, config):
        self.config = config
        self.index = 0
        self._reset_line(running=False)
        self._emit("changed")

    def lines_changed(self):
        """Call after lines were edited, added, removed or reordered."""
        if not self.lines:
            self.index = 0
            self._reset_line(running=False)
        else:
            ids = [line.id for line in self.lines]
            if self._line_id in ids:
                self.index = ids.index(self._line_id)
            else:
                self.index = max(0, min(self.index, len(self.lines) - 1))
                self._reset_line(running=False)
        self._sync_id()
        self._emit("changed")

    def add_listener(self, callback):
        """callback(event_name, engine). Events: warn, critical, end,
        advance, changed."""
        self.listeners.append(callback)

    def _emit(self, name):
        for cb in list(self.listeners):
            cb(name, self)

    def _sync_id(self):
        line = self.current
        self._line_id = line.id if line else None

    # ------------------------------------------------------------- properties
    @property
    def current(self):
        if 0 <= self.index < len(self.lines):
            return self.lines[self.index]
        return None

    @property
    def elapsed(self):
        if self.running and self._since is not None:
            return self._acc + (self.clock() - self._since)
        return self._acc

    def _thresholds(self, line):
        """Seconds left at which the warning / critical phase begins.

        Global thresholds are capped for short lines (warning at most half,
        critical at most a quarter of the length), so a 2-minute item does
        not start out amber. Per-line values are used exactly as given.
        """
        d = self.config.display
        length = self._length(line)
        warn = line.warn if line.warn is not None else min(d.warn_at, length / 2.0)
        crit = (line.critical if line.critical is not None
                else min(d.critical_at, length / 4.0))
        return warn, crit

    def _length(self, line):
        return max(0, line.duration + self.bonus)

    # --------------------------------------------------------------- commands
    def command(self, name, *args):
        """Single entry point for buttons, hotkeys and external triggers."""
        if name not in COMMANDS:
            raise ValueError("unknown command %r" % name)
        if name == "plus_minute":
            return self.add_time(60)
        if name == "minus_minute":
            return self.add_time(-60)
        return getattr(self, name)(*args)

    def start(self):
        if not self.current or self.running:
            return
        self.running = True
        self._since = self.clock()
        self._emit("changed")

    def pause(self):
        if not self.running:
            return
        self._acc = self.elapsed
        self.running = False
        self._since = None
        self._emit("changed")

    def toggle(self):
        if self.running:
            self.pause()
        else:
            self.start()

    def reset(self):
        self._reset_line(running=False)
        self._emit("changed")

    def reset_all(self):
        self.index = 0
        self._reset_line(running=False)
        self._emit("changed")

    def select(self, index, run=None):
        """Jump to a line. run=None keeps the current running state."""
        if not self.lines:
            return
        index = max(0, min(int(index), len(self.lines) - 1))
        keep = self.running if run is None else bool(run)
        self.index = index
        self._reset_line(running=keep)
        self._emit("changed")

    def next(self):
        if self.index < len(self.lines) - 1:
            self.select(self.index + 1)
        elif self.running:
            self.pause()

    def previous(self):
        if self.index > 0:
            self.select(self.index - 1)
        else:
            self.select(0)

    def add_time(self, seconds):
        line = self.current
        if not line:
            return
        if line.has_end:
            # never take away more than what is configured
            self.bonus = max(-line.duration, self.bonus + int(seconds))
        else:
            # open-ended stopwatch: shift the clock instead
            self._acc = max(0.0, self._acc + seconds)
        self._refire_phases()
        self._emit("changed")

    def _reset_line(self, running):
        self._acc = 0.0
        self.bonus = 0
        self._fired = set()
        self.running = bool(running) and self.current is not None
        self._since = self.clock() if self.running else None
        self._sync_id()

    def _refire_phases(self):
        """After +/- time, allow warnings to trigger again if we moved back."""
        line = self.current
        if not line:
            return
        phase = self._phase(line, self._length(line) - self.elapsed)
        self._fired = {p for p in self._fired
                       if _PHASE_ORDER[p] <= _PHASE_ORDER[phase]}

    # ------------------------------------------------------------------- tick
    def _phase(self, line, remaining):
        if not line.has_end:
            return NORMAL
        if remaining <= 0:
            return OVERTIME
        warn, crit = self._thresholds(line)
        if remaining <= crit:
            return CRITICAL
        if remaining <= warn:
            return WARN
        return NORMAL

    def tick(self):
        """Advance automatic transitions and return a :class:`Snapshot`."""
        guard = 0
        while self.running and guard < 1000:
            guard += 1
            line = self.current
            if line is None:
                break
            remaining = self._length(line) - self.elapsed
            phase = self._phase(line, remaining)
            for p in (WARN, CRITICAL, OVERTIME):
                if _PHASE_ORDER[phase] >= _PHASE_ORDER[p] and p not in self._fired:
                    self._fired.add(p)
                    # skip warnings that were jumped over by an auto advance
                    if p == phase:
                        self._emit("end" if p == OVERTIME else p)
            if phase != OVERTIME:
                break
            nxt = self.index + 1
            if nxt < len(self.lines) and self.lines[nxt].auto:
                carry = -remaining
                now = self.clock()
                self.index = nxt
                self._reset_line(running=True)
                self._acc = carry
                self._since = now
                self._emit("advance")
                continue
            break
        return self.snapshot()

    def snapshot(self):
        line = self.current
        if line is None:
            return Snapshot(count=len(self.lines), text="--:--")
        elapsed = self.elapsed
        length = self._length(line)
        snap = Snapshot(
            index=self.index,
            count=len(self.lines),
            label=line.label,
            kind=line.kind,
            running=self.running,
            started=elapsed > 0,
            color=line.color,
            has_end=line.has_end,
        )
        if line.kind == COUNTDOWN:
            remaining = length - elapsed
            if remaining > 0:
                snap.text = format_mmss(display_seconds(remaining, True))
            else:
                snap.text = "+" + format_mmss(display_seconds(-remaining, False))
            snap.progress = 1.0 if length <= 0 else min(1.0, elapsed / length)
        else:
            snap.text = format_mmss(display_seconds(elapsed, False))
            if line.has_end:
                remaining = length - elapsed
                snap.progress = 1.0 if length <= 0 else min(1.0, elapsed / length)
            else:
                remaining = 0.0
                snap.progress = (elapsed % 60) / 60.0
        snap.remaining = remaining
        snap.phase = self._phase(line, remaining)
        snap.over_by = max(0.0, -remaining) if line.has_end else 0.0
        later = sum(l.duration for l in self.lines[self.index + 1:])
        snap.agenda_left = (max(0.0, remaining) if line.has_end else 0.0) + later
        return snap
