"""Parsing and formatting of durations in (M)M:SS notation."""

import math
import re

_COLON = re.compile(r"^\s*(\d+)\s*:\s*(\d{1,2})\s*$")
_HMS = re.compile(r"^\s*(\d+)\s*:\s*(\d{1,2})\s*:\s*(\d{1,2})\s*$")
_UNITS = re.compile(r"(\d+(?:\.\d+)?)\s*(min|sec|h|m|s)?", re.IGNORECASE)


def parse_duration(value):
    """Turn user input into whole seconds.

    Accepts ints/floats (seconds), "M:SS", "MM:SS", "H:MM:SS",
    a bare number ("5" -> 5 minutes, which is what people type in a meeting
    console) and unit notation such as "1m30s", "90s", "2 min".
    Raises ValueError for anything else.
    """
    if value is None:
        raise ValueError("empty duration")
    if isinstance(value, bool):
        raise ValueError("invalid duration")
    if isinstance(value, (int, float)):
        if value < 0 or math.isnan(value):
            raise ValueError("negative duration")
        return int(round(value))
    text = str(value).strip().lower()
    if not text:
        raise ValueError("empty duration")
    m = _HMS.match(text)
    if m:
        h, mi, s = (int(g) for g in m.groups())
        if mi > 59 or s > 59:
            raise ValueError("minutes/seconds must be below 60")
        return h * 3600 + mi * 60 + s
    m = _COLON.match(text)
    if m:
        mi, s = (int(g) for g in m.groups())
        if s > 59:
            raise ValueError("seconds must be below 60")
        return mi * 60 + s
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return int(round(float(text) * 60))
    pos = 0
    total = 0.0
    found = False
    compact = text.replace(" ", "")
    for m in _UNITS.finditer(compact):
        if m.start() != pos or m.group(2) is None:
            raise ValueError("cannot read duration %r" % value)
        num = float(m.group(1))
        unit = m.group(2)
        total += num * (3600 if unit == "h" else 60 if unit in ("m", "min") else 1)
        pos = m.end()
        found = True
    if not found or pos != len(compact):
        raise ValueError("cannot read duration %r" % value)
    return int(round(total))


def format_mmss(seconds):
    """Format whole seconds as (M)M:SS. Minutes are not wrapped into hours."""
    seconds = int(seconds)
    sign = "-" if seconds < 0 else ""
    seconds = abs(seconds)
    return "%s%d:%02d" % (sign, seconds // 60, seconds % 60)


def display_seconds(value, counting_down):
    """Round a float time for display so a countdown never shows 0:00 early.

    A countdown with 4.2 s left shows 0:05 (ceil); a stopwatch at 4.8 s shows
    0:04 (floor). This matches how every kitchen timer behaves.
    """
    if counting_down:
        return int(math.ceil(value - 1e-9))
    return int(math.floor(value + 1e-9))
