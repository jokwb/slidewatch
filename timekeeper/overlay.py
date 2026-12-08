"""The overlay: only the digits (plus optional ring, bar and label) drawn on
top of everything else, with no visible window around them."""

import math
import re
import tkinter as tk
import tkinter.font as tkfont

from . import winapi
from .engine import WARN, CRITICAL, OVERTIME

# Pixels of exactly this color become fully transparent on Windows. It is
# nearly black, so anti-aliased glyph edges blend into a dark rim that reads
# like part of the outline instead of a colored halo.
TRANSPARENT_KEY = "#010203"


def _rgb(color):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    """Blend color a towards color b by t (0..1)."""
    t = max(0.0, min(1.0, t))
    ra, ga, ba = _rgb(a)
    rb, gb, bb = _rgb(b)
    rgb = (round(ra + (rb - ra) * t), round(ga + (gb - ga) * t), round(ba + (bb - ba) * t))
    out = "#%02X%02X%02X" % rgb
    return "#020304" if out == TRANSPARENT_KEY else out


def phase_color(snap, display, t):
    """The color for the current moment, including pulsing and flashing."""
    base = snap.color or display.color_normal
    if snap.phase == WARN:
        color = display.color_warn
    elif snap.phase == CRITICAL:
        color = display.color_critical
        if display.pulse and snap.running:
            # pulse gets faster as the end approaches: 1 Hz -> 2.5 Hz
            crit = max(1.0, float(display.critical_at))
            urgency = 1.0 - max(0.0, min(1.0, snap.remaining / crit))
            freq = 1.0 + 1.5 * urgency
            wave = 0.5 + 0.5 * math.sin(2 * math.pi * freq * t)
            color = mix(color, "#FFFFFF", 0.55 * wave)
    elif snap.phase == OVERTIME:
        color = display.color_overtime
        if snap.running and display.flash_seconds and snap.over_by < display.flash_seconds:
            if int(t * 4) % 2:
                color = "#FFFFFF"
    else:
        color = base
    if snap.started and not snap.running:
        color = mix(color, "#7F7F7F", 0.55)  # paused: visibly dimmed
    return color


class Renderer:
    """Draws a snapshot onto a canvas. Used for the overlay and for the
    live preview in the console, so both always look the same."""

    def __init__(self, canvas, bg, scale=1.0, align=None):
        self.canvas = canvas
        self.bg = bg
        self.scale = scale
        self.align = align      # None = derive from display.anchor
        self._key = None
        self.items = {}
        self.size = (1, 1)
        self.geo = {}

    def _align(self, display):
        if self.align:
            return self.align
        if display.anchor.endswith("left") or display.anchor == "left":
            return "left"
        if display.anchor.endswith("right") or display.anchor == "right":
            return "right"
        return "center"

    def _layout(self, display, text, label, info=""):
        s = self.scale
        fs = max(8, int(round(display.font_size * s)))
        ow = int(round(display.outline_width * s))
        if display.outline_width and ow == 0:
            ow = 1
        weight = "bold" if display.bold else "normal"
        f_digits = tkfont.Font(family=display.font_family, size=-fs, weight=weight)
        f_label = tkfont.Font(family=display.font_family,
                              size=-max(9, int(round(fs * 0.3))), weight=weight)
        show_digits = display.style in ("digits", "ring+digits")
        show_ring = display.style in ("ring", "ring+digits")
        template = re.sub(r"\d", "0", text)
        line_h = f_digits.metrics("linespace")
        ascent = f_digits.metrics("ascent")
        digits_w = f_digits.measure(template) if show_digits else 0
        ring_d = int(round(fs * (0.82 if show_digits else 1.15))) if show_ring else 0
        gap = int(round(fs * 0.22)) if (show_ring and show_digits) else 0
        row_w = ring_d + gap + digits_w
        row_h = line_h if show_digits else ring_d + 2 * ow + 2
        bar_h = max(3, int(round(fs * 0.07))) if display.show_bar else 0
        bar_gap = max(2, int(round(fs * 0.05))) if display.show_bar else 0
        show_label = display.show_label and bool(label)
        label_w = f_label.measure(label) if show_label else 0
        label_h = f_label.metrics("linespace") if show_label else 0
        f_info = tkfont.Font(family=display.font_family,
                             size=-max(9, int(round(fs * 0.24))), weight=weight)
        info_w = f_info.measure(re.sub(r"\d", "0", info)) if info else 0
        info_h = f_info.metrics("linespace") if info else 0
        pad = ow + 3
        content_w = max(row_w, label_w, info_w)
        width = content_w + 2 * pad
        height = row_h + bar_gap + bar_h + label_h + info_h + 2 * pad
        align = self._align(display)

        def x_for(w):
            if align == "left":
                return pad
            if align == "right":
                return pad + content_w - w
            return pad + (content_w - w) / 2.0

        row_x = x_for(row_w)
        row_mid = pad + row_h / 2.0
        if show_digits:
            # visual middle of the digits (cap height ~0.72 em)
            ring_cy = pad + ascent - 0.36 * fs
        else:
            ring_cy = row_mid
        return {
            "fs": fs, "ow": ow, "f_digits": f_digits, "f_label": f_label,
            "show_digits": show_digits, "show_ring": show_ring,
            "show_label": show_label, "width": int(math.ceil(width)),
            "height": int(math.ceil(height)),
            "digits_x": row_x + ring_d + gap + digits_w / 2.0, "digits_y": row_mid,
            "ring": (row_x, ring_cy - ring_d / 2.0, row_x + ring_d, ring_cy + ring_d / 2.0),
            "bar": (row_x, pad + row_h + bar_gap, row_x + row_w, pad + row_h + bar_gap + bar_h),
            "label_x": x_for(label_w) + label_w / 2.0,
            "label_y": pad + row_h + bar_gap + bar_h + label_h / 2.0,
            "f_info": f_info, "show_info": bool(info),
            "info_x": x_for(info_w) + info_w / 2.0,
            "info_y": pad + row_h + bar_gap + bar_h + label_h + info_h / 2.0,
        }

    def _outlined_text(self, name, x, y, font, ow, outline_color):
        c = self.canvas
        shadows = []
        if ow > 0:
            offsets = set()
            for radius in sorted({ow, max(1, ow // 2)}):
                for k in range(8):
                    a = k * math.pi / 4
                    offsets.add((round(math.cos(a) * radius), round(math.sin(a) * radius)))
            for dx, dy in sorted(offsets):
                shadows.append(c.create_text(x + dx, y + dy, text="", font=font,
                                             fill=outline_color, anchor="center"))
        main = c.create_text(x, y, text="", font=font, anchor="center")
        self.items[name] = main
        self.items[name + "_shadows"] = shadows

    def _build(self, display, text, label, info=""):
        c = self.canvas
        c.delete("all")
        self.items = {}
        g = self._layout(display, text, label, info)
        self.geo = g
        ow = g["ow"]
        oc = display.outline_color
        if g["show_ring"]:
            x0, y0, x1, y1 = g["ring"]
            rw = max(2, ow + 1)
            self.items["ring_disc"] = c.create_oval(x0, y0, x1, y1, outline="", width=0)
            self.items["ring_arc"] = c.create_arc(x0, y0, x1, y1, style="pieslice",
                                                  outline="", width=0)
            self.items["ring_edge"] = c.create_oval(x0, y0, x1, y1, outline=oc, width=rw)
        if display.show_bar:
            x0, y0, x1, y1 = g["bar"]
            self.items["bar_fill"] = c.create_rectangle(x0, y0, x1, y1, outline="", width=0)
            self.items["bar_edge"] = c.create_rectangle(x0, y0, x1, y1, outline=oc,
                                                        width=max(1, ow // 2 + 1))
        if g["show_digits"]:
            self._outlined_text("digits", g["digits_x"], g["digits_y"],
                                g["f_digits"], ow, oc)
        if g["show_label"]:
            self._outlined_text("label", g["label_x"], g["label_y"], g["f_label"],
                                max(1, ow - 1) if ow else 0, oc)
        if g["show_info"]:
            self._outlined_text("info", g["info_x"], g["info_y"], g["f_info"],
                                max(1, ow - 1) if ow else 0, oc)
        self.size = (g["width"], g["height"])
        c.configure(width=g["width"], height=g["height"])

    def render(self, snap, display, t):
        """Draw the snapshot. Returns True if the drawing changed size."""
        text = snap.text
        label = snap.label or ""
        info = snap.info or ""
        key = (display.style, display.show_label, display.show_bar,
               display.font_family, display.font_size, display.bold,
               display.outline_width, display.outline_color, display.anchor,
               re.sub(r"\d", "0", text), label if display.show_label else "",
               re.sub(r"\d", "0", info), self.scale, self.align)
        resized = False
        if key != self._key:
            old = self.size
            self._build(display, text, label, info)
            self._key = key
            resized = self.size != old
        color = phase_color(snap, display, t)
        c = self.canvas
        for name, value in (("digits", text), ("label", label)):
            if name in self.items:
                c.itemconfigure(self.items[name], text=value, fill=color)
                for sid in self.items[name + "_shadows"]:
                    c.itemconfigure(sid, text=value)
        if "info" in self.items:
            info_color = display.color_critical if snap.info_alert else display.color_normal
            if snap.started and not snap.running:
                info_color = mix(info_color, "#7F7F7F", 0.55)
            c.itemconfigure(self.items["info"], text=info, fill=info_color)
            for sid in self.items["info_shadows"]:
                c.itemconfigure(sid, text=info)
        # share of the ring / bar that is still filled
        if snap.has_end:
            # time is up: full, flashing disc / bar
            filled = 1.0 if snap.phase == OVERTIME else 1.0 - snap.progress
        else:
            filled = snap.progress
        if snap.index < 0:
            filled = 0.0
        if "ring_arc" in self.items:
            disc, arc = self.items["ring_disc"], self.items["ring_arc"]
            if filled >= 0.999:
                c.itemconfigure(disc, fill=color, state="normal")
                c.itemconfigure(arc, state="hidden")
            elif filled <= 0.001:
                c.itemconfigure(disc, state="hidden")
                c.itemconfigure(arc, state="hidden")
            else:
                elapsed = 1.0 - filled
                c.itemconfigure(disc, state="hidden")
                # transparent wedge grows clockwise from 12 o'clock
                c.itemconfigure(arc, state="normal", fill=color,
                                start=90 - elapsed * 360, extent=-filled * 360)
        if "bar_fill" in self.items:
            x0, y0, x1, y1 = self.geo["bar"]
            w = (x1 - x0) * max(0.0, min(1.0, filled))
            if self._align(display) == "right":
                c.coords(self.items["bar_fill"], x1 - w, y0, x1, y1)
            else:
                c.coords(self.items["bar_fill"], x0, y0, x0 + w, y1)
            c.itemconfigure(self.items["bar_fill"], fill=color,
                            state="normal" if w >= 1 else "hidden")
        return resized


def anchor_position(display, monitor, width, height):
    """Top-left screen coordinate for the overlay."""
    a = display.anchor
    mx, my = display.margin_x, display.margin_y
    if a in ("top-left", "left", "bottom-left"):
        x = monitor.x + mx
    elif a in ("top-right", "right", "bottom-right"):
        x = monitor.x + monitor.width - width - mx
    else:
        x = monitor.x + (monitor.width - width) // 2 + mx
    if a in ("top-left", "top", "top-right"):
        y = monitor.y + my
    elif a in ("bottom-left", "bottom", "bottom-right"):
        y = monitor.y + monitor.height - height - my
    else:
        y = monitor.y + (monitor.height - height) // 2 + my
    # never leave the screen, e.g. margins saved on a bigger monitor
    x = max(monitor.x, min(x, monitor.x + monitor.width - width))
    y = max(monitor.y, min(y, monitor.y + monitor.height - height))
    return int(x), int(y)


def anchor_from_position(monitor, x, y, width, height):
    """Inverse of anchor_position: nearest anchor and its margins."""
    cx = x + width / 2.0 - monitor.x
    cy = y + height / 2.0 - monitor.y
    col = 0 if cx < monitor.width / 3.0 else (2 if cx > monitor.width * 2 / 3.0 else 1)
    row = 0 if cy < monitor.height / 3.0 else (2 if cy > monitor.height * 2 / 3.0 else 1)
    names = [["top-left", "top", "top-right"],
             ["left", "center", "right"],
             ["bottom-left", "bottom", "bottom-right"]]
    anchor = names[row][col]
    if col == 0:
        mx = x - monitor.x
    elif col == 2:
        mx = monitor.x + monitor.width - width - x
    else:
        mx = x - (monitor.x + (monitor.width - width) // 2)
    if row == 0:
        my = y - monitor.y
    elif row == 2:
        my = monitor.y + monitor.height - height - y
    else:
        my = y - (monitor.y + (monitor.height - height) // 2)
    return anchor, int(mx), int(my)


class Overlay:
    """Borderless, always-on-top window whose background is see-through."""

    def __init__(self, root, get_display, on_moved=None, on_resize_font=None):
        self.root = root
        self.get_display = get_display
        self.on_moved = on_moved
        self.on_resize_font = on_resize_font
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.title("Timekeeper overlay")
        self.transparent = False
        bg = TRANSPARENT_KEY
        try:
            self.win.attributes("-transparentcolor", TRANSPARENT_KEY)
            self.transparent = True
        except tk.TclError:
            try:  # macOS
                self.win.attributes("-transparent", True)
                bg = "systemTransparent"
                self.transparent = True
            except tk.TclError:
                bg = "#000000"   # Linux: no per-pixel transparency in Tk
        self.win.configure(bg=bg)
        self.canvas = tk.Canvas(self.win, bg=bg, highlightthickness=0, bd=0)
        self.canvas.pack()
        self.renderer = Renderer(self.canvas, bg)
        self.shown = False
        self.placed = None
        self._applied = None
        self._drag = None
        self._monitors = None
        self._topmost_counter = 0
        self.canvas.bind("<ButtonPress-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._drag_end)
        self.canvas.bind("<Control-MouseWheel>", self._wheel)
        self.canvas.bind("<Control-Button-4>", lambda e: self._wheel(e, 120))
        self.canvas.bind("<Control-Button-5>", lambda e: self._wheel(e, -120))

    # -------------------------------------------------------------- monitors
    def monitors(self, refresh=False):
        if refresh or self._monitors is None:
            self._monitors = winapi.list_monitors(self.root)
        return self._monitors

    def monitor(self):
        return winapi.pick_monitor(self.monitors(), self.get_display().monitor)

    # ------------------------------------------------------------ rendering
    def render(self, snap, t):
        d = self.get_display()
        want_visible = (d.visible and snap.index >= 0 and
                        (snap.active or d.show_when_stopped))
        if not want_visible:
            if self.shown:
                self.win.withdraw()
                self.shown = False
            return
        resized = self.renderer.render(snap, d, t)
        state = (d.anchor, d.margin_x, d.margin_y, d.monitor, d.opacity,
                 d.click_through, self.renderer.size)
        if not self.shown:
            self.win.deiconify()
            self.shown = True
            self._applied = None
        if (resized or state != self._applied) and self._drag is None:
            self._apply(d)
            self._applied = state
        self._topmost_counter += 1
        if self._topmost_counter >= 40:      # about every 2 s
            self._topmost_counter = 0
            winapi.keep_on_top(self.win)

    def _apply(self, d):
        w, h = self.renderer.size
        x, y = anchor_position(d, self.monitor(), w, h)
        self.win.geometry("%dx%d+%d+%d" % (w, h, x, y))
        try:
            self.win.attributes("-alpha", d.opacity)
        except tk.TclError:
            pass
        self.win.attributes("-topmost", True)
        winapi.configure_overlay_window(self.win, d.click_through)
        winapi.place_window(self.win, x, y, w, h)
        self.placed = (x, y, w, h)

    def refresh(self):
        """Force re-layout and re-placement (after settings changed)."""
        self.renderer._key = None
        self._applied = None

    # --------------------------------------------------------------- mouse
    def _drag_start(self, event):
        self._drag = (event.x_root - self.win.winfo_x(), event.y_root - self.win.winfo_y())

    def _drag_move(self, event):
        if self._drag:
            dx, dy = self._drag
            self.win.geometry("+%d+%d" % (event.x_root - dx, event.y_root - dy))

    def _drag_end(self, event):
        if not self._drag:
            return
        self._drag = None
        x, y = self.win.winfo_x(), self.win.winfo_y()
        w, h = self.renderer.size
        mons = self.monitors(refresh=True)
        cx, cy = x + w // 2, y + h // 2
        index = next((i for i, m in enumerate(mons) if m.contains(cx, cy)), None)
        if index is None:
            index = 0
        anchor, mx, my = anchor_from_position(mons[index], x, y, w, h)
        d = self.get_display()
        d.monitor = -1 if (index == len(mons) - 1 and d.monitor == -1) else index
        d.anchor, d.margin_x, d.margin_y = anchor, mx, my
        self.refresh()
        if self.on_moved:
            self.on_moved()

    def _wheel(self, event, delta=None):
        delta = delta if delta is not None else event.delta
        d = self.get_display()
        step = max(2, d.font_size // 12)
        d.font_size = max(12, min(600, d.font_size + (step if delta > 0 else -step)))
        self.refresh()
        if self.on_resize_font:
            self.on_resize_font()

    def destroy(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass
