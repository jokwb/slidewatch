"""Keep windows on screens that actually exist.

Saved window positions come from whatever screen setup was connected last
time (an external monitor in the office, a projector in a meeting room).
Everything here works on plain numbers so it can be unit-tested.
"""

import re

_GEOMETRY = re.compile(r"^(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)$")

TITLE_BAR = 32          # px of the window top that must be reachable
MIN_VISIBLE = 120       # px of the title bar that must be on a screen


def parse_geometry(text):
    """'900x820+-1910+10' -> (900, 820, -1910, 10); None if unusable."""
    if not text:
        return None
    m = _GEOMETRY.match(str(text).strip())
    if not m:
        return None
    w, h = int(m.group(1)), int(m.group(2))

    def coord(part):
        # Tk writes "+-1910" for a negative offset and "-10" for "from the right"
        if part.startswith("+"):
            return int(part[1:])
        return None
    x, y = coord(m.group(3)), coord(m.group(4))
    if x is None or y is None or w < 50 or h < 50:
        return None
    return w, h, x, y


def format_geometry(w, h, x, y):
    return "%dx%d+%d+%d" % (w, h, x, y)


def _overlap(a0, a1, b0, b1):
    return max(0, min(a1, b1) - max(a0, b0))


def title_bar_visible(x, y, w, monitors):
    """True if a grabbable part of the window's title bar is on a screen."""
    need = min(MIN_VISIBLE, w)
    for m in monitors:
        wx, wy, ww, wh = m.work
        if wy <= y <= wy + wh - TITLE_BAR // 2 and _overlap(x, x + w, wx, wx + ww) >= need:
            return True
    return False


def _monitor_for(x, y, w, h, monitors):
    """The screen holding the window's title bar centre, else the primary."""
    cx, cy = x + w // 2, y + TITLE_BAR // 2
    for m in monitors:
        wx, wy, ww, wh = m.work
        if wx <= cx < wx + ww and wy <= cy < wy + wh:
            return m
    return monitors[0]


def centered(w, h, monitor):
    wx, wy, ww, wh = monitor.work
    w, h = min(w, ww), min(h, wh)
    return w, h, wx + (ww - w) // 2, wy + (wh - h) // 2


def fit_window(geometry, monitors, default_size=(900, 820), strict=True):
    """Return (w, h, x, y) for a window that is guaranteed to be reachable.

    * No / broken / minimised (-32000) geometry -> centred on the primary screen.
    * Title bar not on any current screen -> centred on the primary screen.
    * strict=True (startup): also shrink to the screen and pull it fully inside.
    * strict=False (while running): leave a reachable window alone.
    """
    primary = monitors[0]
    parsed = parse_geometry(geometry)
    if parsed is None:
        return centered(default_size[0], default_size[1], primary)
    w, h, x, y = parsed
    if not title_bar_visible(x, y, w, monitors):
        return centered(w, h, primary)
    if not strict:
        return w, h, x, y
    m = _monitor_for(x, y, w, h, monitors)
    wx, wy, ww, wh = m.work
    w, h = min(w, ww), min(h, wh)
    x = max(wx, min(x, wx + ww - w))
    y = max(wy, min(y, wy + wh - h))
    return w, h, x, y


def monitors_signature(monitors):
    return tuple((m.x, m.y, m.width, m.height, m.work, m.primary) for m in monitors)
