"""Data model: agenda lines, display settings, hotkeys and JSON import/export."""

import copy
import json
import re
import uuid
from dataclasses import dataclass, field, asdict

from .timefmt import parse_duration, format_mmss

FORMAT_VERSION = 1

COUNTDOWN = "countdown"
TIMER = "timer"
KINDS = (COUNTDOWN, TIMER)

START_MANUAL = "manual"
START_AUTO = "auto"

ANCHORS = ("top-left", "top", "top-right", "left", "center", "right",
           "bottom-left", "bottom", "bottom-right")

STYLES = ("digits", "ring", "ring+digits")

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _color(value, default):
    if value is None or value == "":
        return default
    value = str(value).strip()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", value):
        value = "#" + "".join(c * 2 for c in value[1:])
    if not _HEX.match(value):
        raise ValueError("invalid color %r (use #RRGGBB)" % value)
    return value.upper()


def _opt_slide(value):
    if value is None or value == "" or value is False:
        return None
    number = int(value)
    if number < 1:
        raise ValueError("slide numbers start at 1")
    return number


def parse_clock(value):
    """'15:30' / '9:05' / '1530' -> 'HH:MM', None for empty. Raises ValueError."""
    if value is None:
        return None
    text = str(value).strip().replace(".", ":")
    if not text:
        return None
    m = re.fullmatch(r"(\d{1,2}):?(\d{2})", text)
    if not m:
        raise ValueError("use HH:MM for the end time")
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        raise ValueError("invalid time of day")
    return "%02d:%02d" % (h, mi)


def _opt_seconds(value):
    if value is None or value == "":
        return None
    return parse_duration(value)


@dataclass
class Line:
    """One item of the agenda."""
    label: str = "Item"
    kind: str = COUNTDOWN          # "countdown" or "timer" (counts up)
    duration: int = 300            # countdown length / timer target in s (0 = no target)
    start: str = START_MANUAL      # how the line starts when the previous one ends
    color: str = None              # overrides display.color_normal for this line
    warn: int = None               # overrides display.warn_at (seconds left)
    critical: int = None           # overrides display.critical_at (seconds left)
    slide: int = None              # PowerPoint slide number that starts this line
    use_bank: bool = False         # takes the whole time bank when the line starts
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    @property
    def auto(self):
        return self.start == START_AUTO

    @property
    def has_end(self):
        return self.kind == COUNTDOWN or self.duration > 0

    def to_json(self):
        data = {
            "label": self.label,
            "type": self.kind,
            "duration": format_mmss(self.duration),
            "start": self.start,
        }
        if self.color:
            data["color"] = self.color
        if self.warn is not None:
            data["warn"] = format_mmss(self.warn)
        if self.critical is not None:
            data["critical"] = format_mmss(self.critical)
        if self.slide:
            data["slide"] = self.slide
        if self.use_bank:
            data["use_bank"] = True
        return data

    @classmethod
    def from_json(cls, data):
        if not isinstance(data, dict):
            raise ValueError("each line must be an object")
        kind = str(data.get("type", data.get("kind", COUNTDOWN))).lower()
        if kind in ("stopwatch", "countup", "count-up", "up"):
            kind = TIMER
        if kind in ("down", "count-down"):
            kind = COUNTDOWN
        if kind not in KINDS:
            raise ValueError("unknown line type %r" % kind)
        start = data.get("start", START_MANUAL)
        if isinstance(start, bool):
            start = START_AUTO if start else START_MANUAL
        if "auto" in data:
            start = START_AUTO if data["auto"] else START_MANUAL
        start = str(start).lower()
        if start not in (START_AUTO, START_MANUAL):
            raise ValueError("start must be 'auto' or 'manual'")
        duration = data.get("duration", 0 if kind == TIMER else 300)
        return cls(
            label=str(data.get("label", "Item")),
            kind=kind,
            duration=parse_duration(duration) if duration not in (None, "") else 0,
            start=start,
            color=_color(data.get("color"), None),
            warn=_opt_seconds(data.get("warn")),
            critical=_opt_seconds(data.get("critical")),
            slide=_opt_slide(data.get("slide")),
            use_bank=bool(data.get("use_bank", False)),
        )


@dataclass
class Display:
    """How the overlay looks and where it sits."""
    style: str = "digits"          # digits | ring | ring+digits
    show_label: bool = True
    show_bar: bool = True
    font_family: str = "Segoe UI"
    font_size: int = 72            # digit height in pixels
    bold: bool = True
    color_normal: str = "#FFFFFF"
    color_warn: str = "#FFB000"
    color_critical: str = "#FF3B30"
    color_overtime: str = "#FF3B30"
    outline_color: str = "#000000"
    outline_width: int = 2
    opacity: float = 1.0           # 0.2 .. 1.0
    warn_at: int = 120             # seconds left -> amber
    critical_at: int = 30          # seconds left -> pulsing red
    pulse: bool = True             # pulse in the critical phase
    flash_seconds: int = 10        # flash this long after reaching zero (0 = off)
    monitor: int = -1              # -1 = last (secondary) monitor, else index
    anchor: str = "top-right"
    margin_x: int = 40
    margin_y: int = 40
    click_through: bool = False
    visible: bool = True
    sound: bool = False
    show_when_stopped: bool = False  # keep showing the overlay while stopped
    show_end_time: bool = True     # info line: time left until the meeting's end time
    show_bank: bool = False        # info line: time bank (off: keep the audience view calm)

    def to_json(self):
        data = asdict(self)
        data["warn_at"] = format_mmss(self.warn_at)
        data["critical_at"] = format_mmss(self.critical_at)
        return data

    @classmethod
    def from_json(cls, data):
        d = cls()
        if not isinstance(data, dict):
            return d
        for key, default in asdict(d).items():
            if key not in data:
                continue
            raw = data[key]
            if key.startswith("color_") or key == "outline_color":
                setattr(d, key, _color(raw, default))
            elif key in ("warn_at", "critical_at"):
                setattr(d, key, parse_duration(raw))
            elif isinstance(default, bool):
                setattr(d, key, bool(raw))
            elif isinstance(default, int):
                setattr(d, key, int(raw))
            elif isinstance(default, float):
                setattr(d, key, max(0.1, min(1.0, float(raw))))
            else:
                setattr(d, key, str(raw))
        if d.style not in STYLES:
            d.style = "digits"
        if d.anchor not in ANCHORS:
            d.anchor = "top-right"
        d.font_size = max(12, min(600, d.font_size))
        d.outline_width = max(0, min(10, d.outline_width))
        return d


DEFAULT_HOTKEYS = {
    "toggle": "ctrl+alt+space",
    "stop": "ctrl+alt+s",
    "next": "ctrl+alt+right",
    "previous": "ctrl+alt+left",
    "reset": "ctrl+alt+r",
    "plus_minute": "ctrl+alt+up",
    "minus_minute": "ctrl+alt+down",
    "show_hide": "ctrl+alt+h",
    "click_through": "ctrl+alt+l",
    "use_bank": "",
    "show_console": "ctrl+alt+c",
}

HOTKEY_LABELS = {
    "toggle": "Start / pause",
    "stop": "Stop (hide overlay)",
    "use_bank": "Give time bank to line",
    "show_console": "Bring console back (main screen)",
    "next": "Next line",
    "previous": "Previous line",
    "reset": "Reset line",
    "plus_minute": "+1 minute",
    "minus_minute": "-1 minute",
    "show_hide": "Show / hide overlay",
    "click_through": "Lock / unlock overlay",
}


BANK_SHOW = "show"          # only display the bank
BANK_SHORTEN = "shorten"    # spread a deficit over all upcoming countdowns
BANK_NEXT = "next"          # take a deficit from the next countdown first
BANK_MODES = (BANK_SHOW, BANK_SHORTEN, BANK_NEXT)

SHOW_END_ACTIONS = ("keep", "pause", "stop")


@dataclass
class Bank:
    mode: str = BANK_SHOW
    min_share: float = 0.5      # never shorten a line below this share of its plan

    def to_json(self):
        return {"mode": self.mode, "min_share": self.min_share}

    @classmethod
    def from_json(cls, data):
        b = cls()
        if isinstance(data, dict):
            mode = str(data.get("mode", b.mode)).lower()
            b.mode = mode if mode in BANK_MODES else BANK_SHOW
            try:
                b.min_share = max(0.0, min(1.0, float(data.get("min_share", b.min_share))))
            except (TypeError, ValueError):
                pass
        return b


@dataclass
class Triggers:
    powerpoint: bool = True     # follow a running PowerPoint slideshow
    on_show_end: str = "keep"   # keep | pause | stop when the slideshow ends

    def to_json(self):
        return {"powerpoint": self.powerpoint, "on_show_end": self.on_show_end}

    @classmethod
    def from_json(cls, data):
        t = cls()
        if isinstance(data, dict):
            t.powerpoint = bool(data.get("powerpoint", t.powerpoint))
            action = str(data.get("on_show_end", t.on_show_end)).lower()
            t.on_show_end = action if action in SHOW_END_ACTIONS else "keep"
        return t


@dataclass
class Config:
    title: str = "Meeting"
    lines: list = field(default_factory=list)
    display: Display = field(default_factory=Display)
    hotkeys: dict = field(default_factory=lambda: dict(DEFAULT_HOTKEYS))
    end_time: str = None        # "HH:MM" real clock time the meeting must end
    start_time: str = None      # "HH:MM" planned start (default: end time - agenda)
    bank: Bank = field(default_factory=Bank)
    triggers: Triggers = field(default_factory=Triggers)

    def to_json(self):
        return {
            "app": "timekeeper",
            "version": FORMAT_VERSION,
            "title": self.title,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "lines": [line.to_json() for line in self.lines],
            "display": self.display.to_json(),
            "bank": self.bank.to_json(),
            "triggers": self.triggers.to_json(),
            "hotkeys": dict(self.hotkeys),
        }

    @classmethod
    def from_json(cls, data):
        if isinstance(data, list):           # a bare list of lines is fine too
            data = {"lines": data}
        if not isinstance(data, dict):
            raise ValueError("configuration must be a JSON object")
        lines = data.get("lines", [])
        if not isinstance(lines, list):
            raise ValueError("'lines' must be a list")
        hotkeys = dict(DEFAULT_HOTKEYS)
        if isinstance(data.get("hotkeys"), dict):
            for key, value in data["hotkeys"].items():
                if key in hotkeys:
                    hotkeys[key] = str(value or "").strip().lower()
        return cls(
            title=str(data.get("title", "Meeting")),
            lines=[Line.from_json(item) for item in lines],
            display=Display.from_json(data.get("display", {})),
            hotkeys=hotkeys,
            end_time=parse_clock(data.get("end_time")),
            start_time=parse_clock(data.get("start_time")),
            bank=Bank.from_json(data.get("bank")),
            triggers=Triggers.from_json(data.get("triggers")),
        )

    def copy(self):
        return copy.deepcopy(self)


def default_config():
    return Config(
        title="Weekly team meeting",
        lines=[
            Line("Welcome", COUNTDOWN, 2 * 60, START_MANUAL),
            Line("Updates", COUNTDOWN, 10 * 60, START_AUTO),
            Line("Main topic", COUNTDOWN, 20 * 60, START_MANUAL),
            Line("Q&A", COUNTDOWN, 5 * 60, START_AUTO),
            Line("Open end", TIMER, 0, START_MANUAL),
        ],
    )


def load_config(path):
    with open(path, "r", encoding="utf-8-sig") as fh:
        return Config.from_json(json.load(fh))


def save_config(config, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(config.to_json(), fh, indent=2, ensure_ascii=False)
        fh.write("\n")
