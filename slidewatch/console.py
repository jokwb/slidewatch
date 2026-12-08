"""The control console: agenda editor, transport controls and settings."""

import json
import os
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, filedialog, messagebox, colorchooser

from . import APP_NAME, __version__, sound, winapi, powerpoint, screens
from .engine import Engine, WARN, CRITICAL, OVERTIME
from .model import (Config, Line, COUNTDOWN, TIMER, START_AUTO, START_MANUAL,
                    ANCHORS, STYLES, DEFAULT_HOTKEYS, HOTKEY_LABELS,
                    BANK_SHORTEN, BANK_NEXT, BANK_SHOW, SHOW_END_ACTIONS,
                    default_config, load_config, save_config, parse_clock)
from .triggers import SlideRouter
from .overlay import Overlay, Renderer
from .timefmt import parse_duration, format_mmss

TICK_MS = 50
PREVIEW_BG = "#1F2023"
STYLE_NAMES = {"digits": "Digits", "ring": "Ring", "ring+digits": "Ring + digits"}
ANCHOR_NAMES = {a: a.replace("-", " ").capitalize() for a in ANCHORS}
PHASE_NAMES = {WARN: "warning", CRITICAL: "almost over", OVERTIME: "time is up"}
SHOW_END_NAMES = {"keep": "keep the timer running", "pause": "pause the timer",
                  "stop": "stop the timer (hide overlay)"}


def signed(seconds):
    """+1:05 / −1:05 for the time bank."""
    seconds = int(round(seconds))
    return ("+" if seconds >= 0 else "−") + format_mmss(abs(seconds))


def seconds_until(clock_text, now=None):
    """Seconds from now until HH:MM today (negative once it has passed)."""
    now = time.time() if now is None else now
    lt = time.localtime(now)
    h, m = (int(x) for x in clock_text.split(":"))
    target = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, m, 0, 0, 0, -1))
    delta = target - now
    if delta < -12 * 3600:      # an end time "tomorrow morning" for a late meeting
        delta += 24 * 3600
    return delta


def app_data_dir():
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        path = os.path.join(base, APP_NAME)
    else:
        path = os.path.join(os.path.expanduser("~"), ".config", "slidewatch")
    os.makedirs(path, exist_ok=True)
    _migrate_old_session(path)
    return path


def _migrate_old_session(path):
    """Slidewatch used to be called Timekeeper: keep the user's last session."""
    new = os.path.join(path, "session.json")
    if os.path.exists(new):
        return
    if sys.platform == "win32":
        old_dir = os.path.join(os.path.dirname(path), "Timekeeper")
    else:
        old_dir = os.path.join(os.path.dirname(path), "timekeeper")
    old = os.path.join(old_dir, "session.json")
    if os.path.exists(old):
        try:
            import shutil
            shutil.copyfile(old, new)
        except OSError:
            pass


def asset_path(name):
    """Files in slidewatch/assets, from source and from the PyInstaller exe."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", name)


class Tooltip:
    def __init__(self, widget, text):
        self.widget, self.text, self.tip = widget, text, None
        widget.bind("<Enter>", self.show, add="+")
        widget.bind("<Leave>", self.hide, add="+")

    def show(self, _event=None):
        if self.tip or not self.text:
            return
        x = self.widget.winfo_rootx() + 10
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip = tk.Toplevel(self.widget)
        self.tip.overrideredirect(True)
        self.tip.geometry("+%d+%d" % (x, y))
        tk.Label(self.tip, text=self.text, bg="#FFFFE0", relief="solid", bd=1,
                 padx=6, pady=2).pack()

    def hide(self, _event=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


class Swatch(tk.Label):
    """A clickable color sample."""

    def __init__(self, parent, get, set_, allow_default=False, title="Pick a color"):
        super().__init__(parent, width=4, relief="groove", bd=2, cursor="hand2")
        self.get, self.set_, self.title = get, set_, title
        self.allow_default = allow_default
        self.bind("<Button-1>", self.pick)
        self.refresh()

    def refresh(self):
        color = self.get()
        if color:
            self.configure(bg=color, text="")
        else:
            self.configure(bg=self.master.cget("bg") if "bg" in self.master.keys()
                           else "#F0F0F0", text="auto")

    def pick(self, _event=None):
        _, hex_color = colorchooser.askcolor(color=self.get() or "#FFFFFF",
                                             title=self.title, parent=self)
        if hex_color:
            self.set_(hex_color.upper())
            self.refresh()


class App:
    def __init__(self, path=None):
        winapi.set_dpi_aware()
        winapi.set_app_id("Slidewatch.Slidewatch")   # own taskbar icon/group
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title(APP_NAME)
        self._set_icon()
        self._pick_theme()
        self.data_dir = app_data_dir()
        self.session_path = os.path.join(self.data_dir, "session.json")
        self.path = None
        self.dirty = False
        self._autosave_job = None
        self._loading = False
        self._last_ui = None
        self._last_info = 0
        self.hotkey_errors = {}

        config, session = self._initial_config(path)
        self.config = config
        self.engine = Engine(self.config)
        self.engine.add_listener(self._on_engine_event)
        self.router = SlideRouter(self.engine)
        self.ppt = powerpoint.PowerPointWatcher()
        self.hotkeys = winapi.HotkeyManager()
        self.overlay = Overlay(self.root, lambda: self.config.display,
                               on_moved=self._on_overlay_moved,
                               on_resize_font=self._on_overlay_moved)
        self._build_ui()
        self._load_into_ui()
        self._register_hotkeys(show_errors=False)
        self._apply_triggers()
        # The saved position may belong to a screen that is not connected any
        # more (office monitor vs. meeting room): only reuse it if it fits.
        self._screens_sig = None
        self._screen_check = 0
        saved = session.get("geometry") if session else None
        monitors = winapi.list_monitors(self.root)
        w, h, x, y = screens.fit_window(saved, monitors)
        self._normal_geometry = screens.format_geometry(w, h, x, y)
        self.root.minsize(min(820, w), min(660, h))
        self.root.geometry(self._normal_geometry)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.deiconify()
        self._tick()

    # ================================================================ setup
    def _set_icon(self):
        try:
            if sys.platform == "win32":
                self.root.iconbitmap(default=asset_path("slidewatch.ico"))
            else:
                self._icon_image = tk.PhotoImage(file=asset_path("slidewatch.png"))
                self.root.iconphoto(True, self._icon_image)
        except (tk.TclError, OSError):
            pass    # an icon is nice to have, never a reason not to start

    def _pick_theme(self):
        style = ttk.Style(self.root)
        for theme in ("vista", "winnative", "clam"):
            if theme in style.theme_names():
                style.theme_use(theme)
                break
        style.configure("Big.TButton", padding=(6, 4))
        style.configure("Info.TLabel", font=("Segoe UI", 10))
        style.configure("Head.TLabel", font=("Segoe UI", 12, "bold"))
        style.configure("Error.TLabel", foreground="#C0392B")

    def _initial_config(self, path):
        session = {}
        if os.path.exists(self.session_path):
            try:
                with open(self.session_path, "r", encoding="utf-8") as fh:
                    raw = json.load(fh)
                session = raw.get("console", {}) if isinstance(raw, dict) else {}
                if not path:
                    cfg = Config.from_json(raw)
                    self.path = session.get("file") or None
                    self.dirty = bool(session.get("dirty"))
                    return cfg, session
            except Exception:
                session = {}
        if path:
            try:
                cfg = load_config(path)
                self.path = os.path.abspath(path)
                return cfg, session
            except Exception as exc:
                messagebox.showerror(APP_NAME, "Could not open %s:\n%s" % (path, exc))
        return default_config(), session

    # ============================================================ UI build
    def _build_ui(self):
        root = self.root
        self._build_menu()
        outer = ttk.Frame(root, padding=10)
        outer.pack(fill="both", expand=True)

        # ---- live panel: preview + info
        live = ttk.Frame(outer)
        live.pack(fill="x")
        prev_frame = tk.Frame(live, bg=PREVIEW_BG, width=330, height=170)
        prev_frame.pack(side="left")
        prev_frame.pack_propagate(False)
        self.preview_canvas = tk.Canvas(prev_frame, bg=PREVIEW_BG, highlightthickness=0)
        self.preview_canvas.place(relx=0.5, rely=0.5, anchor="center")
        self.preview = Renderer(self.preview_canvas, PREVIEW_BG, align="center")
        Tooltip(prev_frame, "Live preview of the overlay")
        info = ttk.Frame(live, padding=(14, 0, 0, 0))
        info.pack(side="left", fill="both", expand=True)
        self.lbl_line = ttk.Label(info, style="Head.TLabel", text="")
        self.lbl_line.pack(anchor="w")
        self.lbl_state = ttk.Label(info, style="Info.TLabel", text="")
        self.lbl_state.pack(anchor="w", pady=(4, 0))
        self.lbl_next = ttk.Label(info, style="Info.TLabel", text="")
        self.lbl_next.pack(anchor="w", pady=(4, 0))
        self.lbl_agenda = ttk.Label(info, style="Info.TLabel", text="")
        self.lbl_agenda.pack(anchor="w", pady=(4, 0))
        self.lbl_end = ttk.Label(info, style="Info.TLabel", text="")
        self.lbl_end.pack(anchor="w", pady=(4, 0))
        self.lbl_bank = ttk.Label(info, style="Info.TLabel", text="")
        self.lbl_bank.pack(anchor="w", pady=(4, 0))

        # ---- transport buttons (clickable counterparts of the hotkeys)
        bar = ttk.Frame(outer, padding=(0, 10, 0, 6))
        bar.pack(fill="x")
        self.buttons = {}

        def button(key, text, cmd, hotkey_action=None):
            b = ttk.Button(bar, text=text, command=cmd, style="Big.TButton", width=-4)
            b.pack(side="left", padx=(0, 4))
            self.buttons[key] = b
            if hotkey_action:
                b._tip = Tooltip(b, "")
                b._hotkey_action = hotkey_action
            return b

        button("previous", "\u23EE Prev", lambda: self.do("previous"), "previous")
        button("toggle", "\u25B6 Start", lambda: self.do("toggle"), "toggle")
        button("stop", "\u25A0 Stop", lambda: self.do("stop"), "stop")
        button("next", "Next \u23ED", lambda: self.do("next"), "next")
        button("reset", "\u21BA Reset", lambda: self.do("reset"), "reset")
        button("minus", "\u22121 min", lambda: self.do("minus_minute"), "minus_minute")
        button("plus", "+1 min", lambda: self.do("plus_minute"), "plus_minute")
        button("bank", "Use bank", lambda: self.do("use_bank"), "use_bank")
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=6)
        button("show", "Hide overlay", lambda: self.do("show_hide"), "show_hide")
        button("lock", "Lock overlay", lambda: self.do("click_through"), "click_through")

        # ---- tabs
        self.notebook = ttk.Notebook(outer)
        self.notebook.pack(fill="both", expand=True, pady=(4, 0))
        self._build_agenda_tab()
        self._build_display_tab()
        self._build_time_tab()
        self._build_hotkey_tab()

        # ---- status bar
        self.status = ttk.Label(root, text="", anchor="w", padding=(10, 3),
                                relief="sunken")
        self.status.pack(fill="x", side="bottom")

    def _build_menu(self):
        m = tk.Menu(self.root)
        f = tk.Menu(m, tearoff=False)
        f.add_command(label="New agenda", accelerator="Ctrl+N", command=self.new_file)
        f.add_command(label="Open\u2026", accelerator="Ctrl+O", command=self.open_file)
        f.add_command(label="Append lines from file\u2026", command=self.append_file)
        f.add_separator()
        f.add_command(label="Save", accelerator="Ctrl+S", command=self.save_file)
        f.add_command(label="Save as\u2026", accelerator="Ctrl+Shift+S",
                      command=self.save_file_as)
        f.add_separator()
        f.add_command(label="Exit", command=self.quit)
        m.add_cascade(label="File", menu=f)

        t = tk.Menu(m, tearoff=False)
        for label, cmd in (("Start / pause", "toggle"), ("Stop (hide overlay)", "stop"),
                           ("Next line", "next"),
                           ("Previous line", "previous"), ("Reset line", "reset"),
                           ("+1 minute", "plus_minute"), ("\u22121 minute", "minus_minute")):
            t.add_command(label=label, command=lambda c=cmd: self.do(c))
        t.add_command(label="Give time bank to current line", command=lambda: self.do("use_bank"))
        t.add_separator()
        t.add_command(label="Restart agenda from the top", command=lambda: self.do("reset_all"))
        t.add_command(label="Play test sound", command=lambda: sound.play("test", self.root))
        m.add_cascade(label="Timer", menu=t)

        v = tk.Menu(m, tearoff=False)
        v.add_command(label="Show / hide overlay", command=lambda: self.do("show_hide"))
        v.add_command(label="Lock / unlock overlay (click-through)",
                      command=lambda: self.do("click_through"))
        v.add_command(label="Put overlay back in its corner", command=self.reset_overlay_position)
        v.add_command(label="Move console to the main screen", command=self.bring_console_back)
        m.add_cascade(label="Overlay", menu=v)

        h = tk.Menu(m, tearoff=False)
        h.add_command(label="Quick help", command=self.show_help)
        h.add_command(label="About", command=lambda: messagebox.showinfo(
            APP_NAME, "%s %s\nA minimal meeting timer that floats over your slides."
            % (APP_NAME, __version__), parent=self.root))
        m.add_cascade(label="Help", menu=h)
        self.root.configure(menu=m)
        self.root.bind_all("<Control-n>", lambda e: self.new_file())
        self.root.bind_all("<Control-o>", lambda e: self.open_file())
        self.root.bind_all("<Control-s>", lambda e: self.save_file())
        self.root.bind_all("<Control-S>", lambda e: self.save_file_as())

    # ------------------------------------------------------------- agenda
    def _build_agenda_tab(self):
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="Agenda")

        top = ttk.Frame(tab)
        top.pack(fill="x")
        ttk.Label(top, text="Meeting title:").pack(side="left")
        self.var_title = tk.StringVar()
        ttk.Entry(top, textvariable=self.var_title).pack(side="left", fill="x",
                                                          expand=True, padx=(6, 12))
        ttk.Label(top, text="Starts at:").pack(side="left")
        self.var_start = tk.StringVar()
        e = ttk.Entry(top, textvariable=self.var_start, width=7)
        e.pack(side="left", padx=(6, 12))
        Tooltip(e, "Planned start, e.g. 14:00 (empty = end time minus the agenda).\n"
                   "Starting later puts the delay into the time bank as a deficit.")
        ttk.Label(top, text="Ends at:").pack(side="left")
        self.var_end = tk.StringVar()
        e = ttk.Entry(top, textvariable=self.var_end, width=7)
        e.pack(side="left", padx=(6, 0))
        Tooltip(e, "Real clock time the meeting has to end, e.g. 15:30 (empty = none)")
        self.var_title.trace_add("write", self._on_title)
        self.var_end.trace_add("write", self._on_end_time)
        self.var_start.trace_add("write", self._on_start_time)

        # editor for the selected line (packed first so it never gets clipped)
        ed = ttk.LabelFrame(tab, text="Selected line", padding=10)
        ed.pack(side="bottom", fill="x", pady=(10, 0))
        mid = ttk.Frame(tab, padding=(0, 8, 0, 0))
        mid.pack(fill="both", expand=True)
        side = ttk.Frame(mid, padding=(8, 0, 0, 0))
        side.pack(side="right", fill="y")
        cols = ("num", "label", "type", "length", "start", "slide", "color")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", height=8,
                                 selectmode="browse")
        widths = {"num": 46, "label": 180, "type": 84, "length": 60, "start": 104,
                  "slide": 48, "color": 72}
        heads = {"num": "#", "label": "Label", "type": "Type", "length": "Length",
                 "start": "Starts", "slide": "Slide", "color": "Color"}
        for c in cols:
            self.tree.heading(c, text=heads[c])
            self.tree.column(c, width=widths[c], stretch=(c == "label"),
                             anchor="w" if c == "label" else "center")
        self.tree.tag_configure("current", background="#DCEBFF")
        self.tree.tag_configure("running", background="#D5F5DD")
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._load_editor())
        self.tree.bind("<Double-1>", lambda e: self.jump_to_selected())
        self.tree.bind("<Delete>", lambda e: self.remove_line())

        for text, cmd in (("Add line", self.add_line), ("Duplicate", self.duplicate_line),
                          ("Remove", self.remove_line), ("Move up", lambda: self.move_line(-1)),
                          ("Move down", lambda: self.move_line(1))):
            ttk.Button(side, text=text, command=cmd, width=13).pack(fill="x", pady=2)
        ttk.Separator(side).pack(fill="x", pady=6)
        b = ttk.Button(side, text="Make current", command=self.jump_to_selected)
        b.pack(fill="x", pady=2)
        Tooltip(b, "Switch the timer to the selected line (double-click works too)")

        self.ed = ed
        self.var_label = tk.StringVar()
        self.var_kind = tk.StringVar(value=COUNTDOWN)
        self.var_length = tk.StringVar()
        self.var_auto = tk.BooleanVar()
        self.var_warn = tk.StringVar()
        self.var_crit = tk.StringVar()
        self.var_slide = tk.StringVar()
        self.var_use_bank = tk.BooleanVar()

        ttk.Label(ed, text="Label").grid(row=0, column=0, sticky="w")
        ttk.Entry(ed, textvariable=self.var_label, width=30).grid(
            row=0, column=1, columnspan=3, sticky="we", padx=6)
        ttk.Label(ed, text="Type").grid(row=1, column=0, sticky="w", pady=(6, 0))
        kinds = ttk.Frame(ed)
        kinds.grid(row=1, column=1, columnspan=3, sticky="w", padx=6, pady=(6, 0))
        ttk.Radiobutton(kinds, text="Countdown", value=COUNTDOWN,
                        variable=self.var_kind).pack(side="left")
        ttk.Radiobutton(kinds, text="Timer (counts up)", value=TIMER,
                        variable=self.var_kind).pack(side="left", padx=(12, 0))
        self.lbl_length = ttk.Label(ed, text="Length")
        self.lbl_length.grid(row=2, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(ed, textvariable=self.var_length, width=10).grid(
            row=2, column=1, sticky="w", padx=6, pady=(6, 0))
        self.lbl_length_hint = ttk.Label(ed, text="M:SS, or minutes (\u201c5\u201d = 5:00)",
                                         foreground="#666")
        self.lbl_length_hint.grid(row=2, column=2, columnspan=2, sticky="w", pady=(6, 0))
        af = ttk.Frame(ed)
        af.grid(row=3, column=1, columnspan=3, sticky="w", padx=6, pady=(6, 0))
        ttk.Checkbutton(af, text="Start automatically when the previous line ends",
                        variable=self.var_auto).pack(side="left")
        ttk.Label(af, text="     or at PowerPoint slide").pack(side="left")
        ttk.Entry(af, textvariable=self.var_slide, width=5).pack(side="left", padx=(6, 0))
        ttk.Label(ed, text="Color").grid(row=4, column=0, sticky="w", pady=(6, 0))
        cf = ttk.Frame(ed)
        cf.grid(row=4, column=1, columnspan=3, sticky="w", padx=6, pady=(6, 0))
        self.line_swatch = Swatch(cf, self._line_color_get, self._line_color_set,
                                  title="Color of this line")
        self.line_swatch.pack(side="left")
        ttk.Button(cf, text="Use default", command=lambda: self._line_color_set(None)).pack(
            side="left", padx=6)
        bf = ttk.Frame(ed)
        bf.grid(row=4, column=3, sticky="e", pady=(6, 0))
        b = ttk.Checkbutton(bf, text="Use the time bank", variable=self.var_use_bank)
        b.pack(side="right")
        Tooltip(b, "When this line starts it takes the whole time bank:\n"
                   "saved time makes it longer, a deficit makes it shorter\n"
                   "(never below the minimum share). Handy for a closing discussion.")
        ttk.Label(ed, text="Warn at").grid(row=5, column=0, sticky="w", pady=(6, 0))
        wf = ttk.Frame(ed)
        wf.grid(row=5, column=1, columnspan=3, sticky="w", padx=6, pady=(6, 0))
        ttk.Entry(wf, textvariable=self.var_warn, width=8).pack(side="left")
        ttk.Label(wf, text="  almost over at").pack(side="left")
        ttk.Entry(wf, textvariable=self.var_crit, width=8).pack(side="left", padx=(6, 0))
        ttk.Label(wf, text="  (time left; empty = global setting)",
                  foreground="#666").pack(side="left")
        self.lbl_ed_error = ttk.Label(ed, text="", style="Error.TLabel")
        self.lbl_ed_error.grid(row=6, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ed.columnconfigure(3, weight=1)
        for var in (self.var_label, self.var_kind, self.var_length, self.var_auto,
                    self.var_warn, self.var_crit, self.var_slide, self.var_use_bank):
            var.trace_add("write", self._on_editor_change)

    # ------------------------------------------------------------ display
    def _build_display_tab(self):
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="Display")
        self.dvars = {}
        d_get = lambda: self.config.display  # noqa: E731

        look = ttk.LabelFrame(tab, text="Look", padding=8)
        look.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=(0, 6))
        urg = ttk.LabelFrame(tab, text="Urgency", padding=8)
        urg.grid(row=0, column=1, sticky="nsew", pady=(0, 6))
        pos = ttk.LabelFrame(tab, text="Position", padding=8)
        pos.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        col = ttk.LabelFrame(tab, text="Colors", padding=8)
        col.grid(row=1, column=1, sticky="nsew")
        tab.columnconfigure(0, weight=1)
        tab.columnconfigure(1, weight=1)

        def row(frame, r, text):
            ttk.Label(frame, text=text).grid(row=r, column=0, sticky="w", pady=2)

        # look
        row(look, 0, "Style")
        v = self._dvar("style", tk.StringVar, to_ui=lambda s: STYLE_NAMES[s],
                       from_ui=lambda s: {n: k for k, n in STYLE_NAMES.items()}[s])
        ttk.Combobox(look, textvariable=v, state="readonly", width=16,
                     values=[STYLE_NAMES[s] for s in STYLES]).grid(row=0, column=1, sticky="w")
        row(look, 1, "Font")
        v = self._dvar("font_family", tk.StringVar)
        fams = sorted(set(tkfont.families(self.root)))
        preferred = [f for f in ("Segoe UI", "Segoe UI Semibold", "Bahnschrift", "Arial",
                                 "Consolas", "Calibri", "Verdana") if f in fams]
        ttk.Combobox(look, textvariable=v, width=22, values=preferred + fams).grid(
            row=1, column=1, sticky="w")
        row(look, 2, "Size (px)")
        sf = ttk.Frame(look)
        sf.grid(row=2, column=1, sticky="w")
        v = self._dvar("font_size", tk.StringVar, from_ui=lambda s: max(12, min(600, int(s))))
        ttk.Spinbox(sf, from_=12, to=600, increment=4, width=6, textvariable=v).pack(side="left")
        v = self._dvar("bold", tk.BooleanVar)
        ttk.Checkbutton(sf, text="Bold", variable=v).pack(side="left", padx=8)
        row(look, 3, "Outline (px)")
        v = self._dvar("outline_width", tk.StringVar, from_ui=lambda s: max(0, min(10, int(s))))
        ttk.Spinbox(look, from_=0, to=10, width=6, textvariable=v).grid(row=3, column=1, sticky="w")
        row(look, 4, "Opacity")
        v = self._dvar("opacity", tk.DoubleVar, from_ui=lambda x: round(float(x), 2))
        ttk.Scale(look, from_=0.2, to=1.0, variable=v).grid(row=4, column=1, sticky="we")
        v = self._dvar("show_label", tk.BooleanVar)
        ttk.Checkbutton(look, text="Show line label", variable=v).grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(4, 0))
        v = self._dvar("show_bar", tk.BooleanVar)
        ttk.Checkbutton(look, text="Show progress bar", variable=v).grid(
            row=6, column=0, columnspan=2, sticky="w")
        look.columnconfigure(1, weight=1)

        # urgency
        row(urg, 0, "Warn (amber) at")
        v = self._dvar("warn_at", tk.StringVar, to_ui=format_mmss, from_ui=parse_duration)
        ttk.Entry(urg, textvariable=v, width=8).grid(row=0, column=1, sticky="w")
        ttk.Label(urg, text="time left", foreground="#666").grid(row=0, column=2, sticky="w", padx=4)
        row(urg, 1, "Almost over (red) at")
        v = self._dvar("critical_at", tk.StringVar, to_ui=format_mmss, from_ui=parse_duration)
        ttk.Entry(urg, textvariable=v, width=8).grid(row=1, column=1, sticky="w")
        ttk.Label(urg, text="time left", foreground="#666").grid(row=1, column=2, sticky="w", padx=4)
        v = self._dvar("pulse", tk.BooleanVar)
        ttk.Checkbutton(urg, text="Pulse while almost over (speeds up)", variable=v).grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        row(urg, 3, "Flash at zero for")
        v = self._dvar("flash_seconds", tk.StringVar, from_ui=lambda s: max(0, int(s)))
        ttk.Spinbox(urg, from_=0, to=600, width=6, textvariable=v).grid(row=3, column=1, sticky="w")
        ttk.Label(urg, text="seconds", foreground="#666").grid(row=3, column=2, sticky="w", padx=4)
        sf = ttk.Frame(urg)
        sf.grid(row=4, column=0, columnspan=3, sticky="w", pady=(4, 0))
        v = self._dvar("sound", tk.BooleanVar)
        ttk.Checkbutton(sf, text="Beep at warning, almost over and zero",
                        variable=v).pack(side="left")
        ttk.Button(sf, text="Test", width=6,
                   command=lambda: sound.play("test", self.root)).pack(side="left", padx=6)

        # position
        row(pos, 0, "Screen")
        pf = ttk.Frame(pos)
        pf.grid(row=0, column=1, sticky="w")
        self.var_monitor = tk.StringVar()
        self.cb_monitor = ttk.Combobox(pf, textvariable=self.var_monitor, state="readonly",
                                       width=24)
        self.cb_monitor.pack(side="left")
        self.cb_monitor.bind("<<ComboboxSelected>>", self._on_monitor)
        ttk.Button(pf, text="\u21BB", width=3, command=self._fill_monitors).pack(side="left", padx=4)
        row(pos, 1, "Corner")
        v = self._dvar("anchor", tk.StringVar, to_ui=lambda a: ANCHOR_NAMES[a],
                       from_ui=lambda s: {n: k for k, n in ANCHOR_NAMES.items()}[s])
        ttk.Combobox(pos, textvariable=v, state="readonly", width=14,
                     values=[ANCHOR_NAMES[a] for a in ANCHORS]).grid(row=1, column=1, sticky="w")
        row(pos, 2, "Distance x / y")
        mf = ttk.Frame(pos)
        mf.grid(row=2, column=1, sticky="w")
        v = self._dvar("margin_x", tk.StringVar, from_ui=int)
        ttk.Spinbox(mf, from_=-4000, to=4000, increment=10, width=6, textvariable=v).pack(side="left")
        v = self._dvar("margin_y", tk.StringVar, from_ui=int)
        ttk.Spinbox(mf, from_=-4000, to=4000, increment=10, width=6, textvariable=v).pack(
            side="left", padx=4)
        v = self._dvar("click_through", tk.BooleanVar)
        ttk.Checkbutton(pos, text="Lock overlay (clicks go through to the slides)",
                        variable=v).grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        v = self._dvar("show_when_stopped", tk.BooleanVar)
        ttk.Checkbutton(pos, text="Show overlay while stopped (not only when started)",
                        variable=v).grid(row=4, column=0, columnspan=2, sticky="w")
        ttk.Label(pos, text="Tip: drag the overlay with the mouse; Ctrl + mouse wheel "
                            "on the overlay changes its size.",
                  foreground="#666", wraplength=330).grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))

        # colors
        self.swatches = []
        for r, (attr, text) in enumerate((("color_normal", "Normal"),
                                          ("color_warn", "Warning"),
                                          ("color_critical", "Almost over"),
                                          ("color_overtime", "Time is up"),
                                          ("outline_color", "Outline"))):
            row(col, r, text)
            sw = Swatch(col, lambda a=attr: getattr(d_get(), a),
                        lambda c, a=attr: self._set_display(a, c), title=text)
            sw.grid(row=r, column=1, sticky="w", padx=6, pady=2)
            self.swatches.append(sw)
        ttk.Button(col, text="Reset display settings", command=self.reset_display).grid(
            row=6, column=0, columnspan=2, sticky="w", pady=(10, 0))

        self.lbl_display_error = ttk.Label(tab, text="", style="Error.TLabel")
        self.lbl_display_error.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def _dvar(self, attr, var_type, to_ui=None, from_ui=None, target="display"):
        """A settings widget variable bound to config.<target>.<attr>."""
        var = var_type()
        key = attr if target == "display" else "%s.%s" % (target, attr)
        self.dvars[key] = (var, to_ui, from_ui, target, attr)

        def changed(*_):
            if self._loading:
                return
            try:
                raw = var.get()
                value = from_ui(raw) if from_ui else raw
            except (ValueError, KeyError, tk.TclError):
                self.set_status("Invalid value for %s" % attr.replace("_", " "))
                self.lbl_display_error.configure(text="Invalid value for %s" %
                                                 attr.replace("_", " "))
                return
            self.lbl_display_error.configure(text="")
            self._set_setting(target, attr, value)
        var.trace_add("write", changed)
        return var

    def _set_display(self, attr, value):
        self._set_setting("display", attr, value)

    def _set_setting(self, target, attr, value):
        obj = getattr(self.config, target)
        if getattr(obj, attr) == value:
            return
        setattr(obj, attr, value)
        if target == "display":
            self.overlay.refresh()
            self.preview._key = None
            if attr == "click_through":
                self._update_buttons(force=True)
        elif target == "bank":
            self.engine.lines_changed()
        elif target == "triggers" and attr == "powerpoint":
            self._apply_triggers()
        self.mark_dirty()

    # ------------------------------------------------------- time & triggers
    def _build_time_tab(self):
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="Time & triggers")
        tab.columnconfigure(0, weight=1)

        bank = ttk.LabelFrame(tab, text="Time bank", padding=8)
        bank.grid(row=0, column=0, sticky="nsew", pady=(0, 6))
        ttk.Label(bank, wraplength=760, justify="left", foreground="#444", text=(
            "The bank compares each finished line with its planned length: time saved "
            "goes in (+), overruns go out (\u2212). Overtime of the running line counts "
            "immediately.")).grid(row=0, column=0, columnspan=3, sticky="w")
        v = self._dvar("mode", tk.StringVar, target="bank")
        for r, (mode, text) in enumerate((
                (BANK_SHOW, "Only show it. \u201cUse bank\u201d gives the bank to the "
                            "current line; lines ticked \u201cUse the time bank\u201d "
                            "take it automatically."),
                (BANK_SHORTEN, "Absorb deficits: shorten all upcoming countdowns "
                               "proportionally."),
                (BANK_NEXT, "Absorb deficits: take them from the next countdown first.")),
                start=1):
            ttk.Radiobutton(bank, text=text, value=mode, variable=v).grid(
                row=r, column=0, columnspan=3, sticky="w", pady=1)
        mf = ttk.Frame(bank)
        mf.grid(row=4, column=0, columnspan=3, sticky="w", pady=(4, 0))
        ttk.Label(mf, text="Never shorten a line below").pack(side="left")
        v = self._dvar("min_share", tk.StringVar, target="bank",
                       to_ui=lambda x: str(int(round(x * 100))),
                       from_ui=lambda s_: max(0, min(100, int(s_))) / 100.0)
        ttk.Spinbox(mf, from_=0, to=100, increment=10, width=5, textvariable=v).pack(
            side="left", padx=6)
        ttk.Label(mf, text="% of its planned length").pack(side="left")
        v = self._dvar("show_bank", tk.BooleanVar)
        ttk.Checkbutton(bank, text="Show the bank on the overlay", variable=v).grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(4, 0))

        endf = ttk.LabelFrame(tab, text="End time", padding=8)
        endf.grid(row=1, column=0, sticky="nsew", pady=(0, 6))
        ttk.Label(endf, foreground="#444", text=(
            "Set the meeting's real clock times in Agenda \u2192 Starts at / Ends at. "
            "Starting later than planned puts the delay into the time bank.\n"
            "Without a start time, the plan starts at the end time minus the agenda.")).grid(
            row=0, column=0, sticky="w")
        v = self._dvar("show_end_time", tk.BooleanVar)
        ttk.Checkbutton(endf, text="Show the time left until the end time on the overlay "
                                   "(turns red when the agenda no longer fits)",
                        variable=v).grid(row=1, column=0, sticky="w", pady=(4, 0))

        ppt = ttk.LabelFrame(tab, text="PowerPoint slide triggers", padding=8)
        ppt.grid(row=2, column=0, sticky="nsew")
        v = self._dvar("powerpoint", tk.BooleanVar, target="triggers")
        ttk.Checkbutton(ppt, text="Follow the running PowerPoint slideshow",
                        variable=v).grid(row=0, column=0, columnspan=2, sticky="w")
        self.lbl_ppt = ttk.Label(ppt, text="", foreground="#1F618D")
        self.lbl_ppt.grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 4))
        ttk.Label(ppt, text="When the slideshow ends:").grid(row=2, column=0, sticky="w")
        v = self._dvar("on_show_end", tk.StringVar, target="triggers",
                       to_ui=lambda a: SHOW_END_NAMES[a],
                       from_ui=lambda t: {n: k for k, n in SHOW_END_NAMES.items()}[t])
        ttk.Combobox(ppt, textvariable=v, state="readonly", width=28,
                     values=[SHOW_END_NAMES[a] for a in SHOW_END_ACTIONS]).grid(
            row=2, column=1, sticky="w", padx=6)
        ttk.Label(ppt, wraplength=760, justify="left", foreground="#444", text=(
            "Two ways to connect slides and agenda:\n"
            "\u2022 Give a line a slide number (Agenda \u2192 \u201cor at PowerPoint "
            "slide\u201d). Reaching that slide starts the line.\n"
            "\u2022 Write a tag into a slide\u2019s speaker notes: [timer: next], "
            "[timer: Q&A] (a line label), [timer: line 3], [timer: start], "
            "[timer: pause] or [timer: stop].\n"
            "Triggers only move forward: going back a slide never restarts an earlier "
            "item.")).grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

    # ------------------------------------------------------------ hotkeys
    def _build_hotkey_tab(self):
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="Hotkeys")
        if winapi.HotkeyManager.available:
            note = ("These shortcuts work everywhere, even while PowerPoint is in front.\n"
                    "Format: ctrl / alt / shift / win + a key such as space, left, right, up, "
                    "down, a\u2013z, 0\u20139, f1\u2013f24, pageup, pagedown.")
        else:
            note = "Global hotkeys are only available on Windows."
        ttk.Label(tab, text=note, foreground="#444", justify="left").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        self.hk_vars = {}
        self.hk_status = {}
        for r, action in enumerate(DEFAULT_HOTKEYS, start=1):
            ttk.Label(tab, text=HOTKEY_LABELS[action]).grid(row=r, column=0, sticky="w", pady=2)
            var = tk.StringVar()
            ttk.Entry(tab, textvariable=var, width=22).grid(row=r, column=1, sticky="w", padx=6)
            st = ttk.Label(tab, text="")
            st.grid(row=r, column=2, sticky="w")
            self.hk_vars[action] = var
            self.hk_status[action] = st
        r = len(DEFAULT_HOTKEYS) + 1
        bf = ttk.Frame(tab)
        bf.grid(row=r, column=0, columnspan=3, sticky="w", pady=(10, 0))
        ttk.Button(bf, text="Apply", command=self._apply_hotkeys).pack(side="left")
        ttk.Button(bf, text="Restore defaults", command=self._default_hotkeys).pack(
            side="left", padx=6)

    def _apply_hotkeys(self):
        for action, var in self.hk_vars.items():
            self.config.hotkeys[action] = var.get().strip().lower()
        self._register_hotkeys(show_errors=True)
        self.mark_dirty()

    def _default_hotkeys(self):
        for action, var in self.hk_vars.items():
            var.set(DEFAULT_HOTKEYS[action])
        self._apply_hotkeys()

    def _register_hotkeys(self, show_errors):
        self.hotkey_errors = self.hotkeys.register(self.config.hotkeys)
        for action, label in self.hk_status.items():
            err = self.hotkey_errors.get(action)
            if not self.config.hotkeys.get(action):
                label.configure(text="(off)", foreground="#666")
            elif err:
                label.configure(text="\u2717 " + err, foreground="#C0392B")
            else:
                label.configure(text="\u2713", foreground="#1E8449")
        for b in self.buttons.values():
            if hasattr(b, "_hotkey_action"):
                key = self.config.hotkeys.get(b._hotkey_action, "")
                b._tip.text = ("Hotkey: " + key.replace("+", " + ").title()) if key else ""
        if show_errors and winapi.HotkeyManager.available:
            bad = [a for a in self.hotkey_errors if self.config.hotkeys.get(a)]
            if bad:
                self.set_status("Some hotkeys could not be registered: " +
                                ", ".join(HOTKEY_LABELS[a] for a in bad))
            else:
                self.set_status("Hotkeys active.")

    # ================================================== config <-> widgets
    def _load_into_ui(self):
        self._loading = True
        try:
            self.var_title.set(self.config.title)
            d = self.config.display
            for var, to_ui, _, target, attr in self.dvars.values():
                value = getattr(getattr(self.config, target), attr)
                var.set(to_ui(value) if to_ui else value)
            self.var_end.set(self.config.end_time or "")
            self.var_start.set(self.config.start_time or "")
            for sw in self.swatches:
                sw.refresh()
            for action, var in self.hk_vars.items():
                var.set(self.config.hotkeys.get(action, ""))
            self._fill_monitors()
        finally:
            self._loading = False
        self._refresh_tree(select=0 if self.config.lines else None)
        self.overlay.refresh()
        self.preview._key = None
        self._update_title()

    def _fill_monitors(self):
        mons = self.overlay.monitors(refresh=True)
        values = ["Automatic (last screen)"] + [m.describe(i) for i, m in enumerate(mons)]
        self.cb_monitor.configure(values=values)
        idx = self.config.display.monitor
        self.cb_monitor.current(0 if idx < 0 or idx >= len(mons) else idx + 1)
        self.overlay.refresh()

    def _on_monitor(self, _event=None):
        self._set_display("monitor", self.cb_monitor.current() - 1)

    def _on_title(self, *_):
        if self._loading:
            return
        self.config.title = self.var_title.get()
        self.mark_dirty()

    def _on_start_time(self, *_):
        if self._loading:
            return
        try:
            value = parse_clock(self.var_start.get())
        except ValueError:
            self.set_status("Start time: use HH:MM, for example 14:00.")
            return
        if value != self.config.start_time:
            self.config.start_time = value
            self.set_status("Planned start: %s" % (value or "end time minus the agenda"))
            self.mark_dirty()

    def _start_offset(self, index):
        """Seconds the agenda (entered at line `index`) starts early (+) or
        late (-) compared to the plan; None if there is no plan."""
        lines = self.config.lines
        before = sum(l.duration for l in lines[:index])
        if self.config.start_time:
            return seconds_until(self.config.start_time) + before
        if self.config.end_time:
            return seconds_until(self.config.end_time) - sum(l.duration for l in lines) + before
        return None

    def _on_end_time(self, *_):
        if self._loading:
            return
        try:
            value = parse_clock(self.var_end.get())
        except ValueError:
            self.set_status("End time: use HH:MM, for example 15:30.")
            return
        if value != self.config.end_time:
            self.config.end_time = value
            self.set_status("Meeting end time: %s" % (value or "none"))
            self.mark_dirty()

    # ------------------------------------------------------------- the tree
    def _refresh_tree(self, select="keep"):
        if select == "keep":
            select = self._selected_index()
        self.tree.delete(*self.tree.get_children())
        snap_index = self.engine.index
        for i, line in enumerate(self.config.lines):
            self.tree.insert("", "end", iid=str(i), values=self._row(i, line, snap_index),
                             tags=self._row_tags(i))
        if select is not None and self.config.lines:
            select = max(0, min(select, len(self.config.lines) - 1))
            self.tree.selection_set(str(select))
            self.tree.see(str(select))
        self._load_editor()

    def _row(self, i, line, current):
        marker = ""
        if i == current:
            marker = "\u25B6 " if self.engine.running else "\u25CF "
        if line.kind == COUNTDOWN:
            kind, length = "Countdown", format_mmss(line.duration)
        else:
            kind = "Timer"
            length = format_mmss(line.duration) if line.duration else "open"
        if line.use_bank and line.has_end:
            length += " \u00B1"
        start = "after previous" if line.auto else "manually"
        return (marker + str(i + 1), line.label, kind, length, start,
                line.slide or "", line.color or "default")

    def _row_tags(self, i):
        if i != self.engine.index:
            return ()
        return ("running",) if self.engine.running else ("current",)

    def _update_tree_marks(self):
        for i, line in enumerate(self.config.lines):
            iid = str(i)
            if self.tree.exists(iid):
                self.tree.item(iid, values=self._row(i, line, self.engine.index),
                               tags=self._row_tags(i))

    def _selected_index(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def _selected_line(self):
        i = self._selected_index()
        if i is None or i >= len(self.config.lines):
            return None
        return self.config.lines[i]

    # ---------------------------------------------------------- line editor
    def _load_editor(self):
        line = self._selected_line()
        self._loading = True
        try:
            state = "normal" if line else "disabled"
            for child in self._walk(self.ed):
                try:
                    child.configure(state=state)
                except tk.TclError:
                    pass
            if line:
                self.var_label.set(line.label)
                self.var_kind.set(line.kind)
                self.var_length.set(format_mmss(line.duration))
                self.var_auto.set(line.auto)
                self.var_warn.set(format_mmss(line.warn) if line.warn is not None else "")
                self.var_crit.set(format_mmss(line.critical) if line.critical is not None else "")
                self.var_slide.set(str(line.slide) if line.slide else "")
                self.var_use_bank.set(line.use_bank)
                self._update_length_label(line.kind)
            else:
                for var in (self.var_label, self.var_length, self.var_warn, self.var_crit,
                            self.var_slide):
                    var.set("")
            self.line_swatch.refresh()
            self.lbl_ed_error.configure(text="")
        finally:
            self._loading = False

    def _walk(self, widget):
        for child in widget.winfo_children():
            yield child
            yield from self._walk(child)

    def _update_length_label(self, kind):
        if kind == TIMER:
            self.lbl_length.configure(text="Target")
            self.lbl_length_hint.configure(text="optional, 0:00 = open end; warnings use the target")
        else:
            self.lbl_length.configure(text="Length")
            self.lbl_length_hint.configure(text="M:SS, or minutes (\u201c5\u201d = 5:00)")

    def _on_editor_change(self, *_):
        if self._loading:
            return
        line = self._selected_line()
        if not line:
            return
        errors = []
        line.label = self.var_label.get()
        line.kind = self.var_kind.get()
        self._update_length_label(line.kind)
        line.start = START_AUTO if self.var_auto.get() else START_MANUAL
        line.use_bank = bool(self.var_use_bank.get())
        try:
            text = self.var_length.get()
            line.duration = parse_duration(text) if text.strip() else 0
        except ValueError:
            errors.append("length")
        for attr, var in (("warn", self.var_warn), ("critical", self.var_crit)):
            text = var.get().strip()
            try:
                setattr(line, attr, parse_duration(text) if text else None)
            except ValueError:
                errors.append(attr)
        text = self.var_slide.get().strip()
        try:
            slide = int(text) if text else None
            if slide is not None and slide < 1:
                raise ValueError
            line.slide = slide
        except ValueError:
            errors.append("slide")
        self.lbl_ed_error.configure(
            text=("Cannot read: " + ", ".join(errors) + " (use M:SS, e.g. 4:30)") if errors else "")
        self._line_edited()

    def _line_color_get(self):
        line = self._selected_line()
        return line.color if line else None

    def _line_color_set(self, color):
        line = self._selected_line()
        if not line:
            return
        line.color = color
        self.line_swatch.refresh()
        self._line_edited()

    def _line_edited(self):
        i = self._selected_index()
        if i is not None and self.tree.exists(str(i)):
            self.tree.item(str(i), values=self._row(i, self.config.lines[i], self.engine.index))
        self.engine.lines_changed()
        self.preview._key = None
        self.mark_dirty()

    # ------------------------------------------------------- line commands
    def add_line(self):
        i = self._selected_index()
        pos = len(self.config.lines) if i is None else i + 1
        prev = self.config.lines[pos - 1] if pos > 0 else None
        line = Line("Item %d" % (len(self.config.lines) + 1), COUNTDOWN,
                    prev.duration if prev and prev.kind == COUNTDOWN else 300, START_MANUAL)
        self.config.lines.insert(pos, line)
        self._after_structure_change(pos)

    def duplicate_line(self):
        i = self._selected_index()
        if i is None:
            return
        src = self.config.lines[i]
        copy_ = Line(src.label, src.kind, src.duration, src.start, src.color,
                     src.warn, src.critical,   # slide trigger is not copied
                     use_bank=src.use_bank)
        self.config.lines.insert(i + 1, copy_)
        self._after_structure_change(i + 1)

    def remove_line(self):
        i = self._selected_index()
        if i is None:
            return
        del self.config.lines[i]
        self._after_structure_change(min(i, len(self.config.lines) - 1))

    def move_line(self, delta):
        i = self._selected_index()
        if i is None:
            return
        j = i + delta
        if not 0 <= j < len(self.config.lines):
            return
        lines = self.config.lines
        lines[i], lines[j] = lines[j], lines[i]
        self._after_structure_change(j)

    def _after_structure_change(self, select):
        self.engine.lines_changed()
        self._refresh_tree(select=select if self.config.lines else None)
        self.mark_dirty()

    def jump_to_selected(self):
        i = self._selected_index()
        if i is not None:
            self.do("select", i)

    # ============================================================ commands
    def do(self, action, *args):
        """All buttons, menu entries and hotkeys end up here."""
        d = self.config.display
        if action == "show_console":
            self.bring_console_back()
            return
        if action == "show_hide":
            d.visible = not d.visible
            self.overlay.refresh()
            self.set_status("Overlay shown." if d.visible else "Overlay hidden.")
            self._update_buttons(force=True)
            self.mark_dirty(autosave_only=True)
            return
        if action == "click_through":
            d.click_through = not d.click_through
            self._loading = True
            self.dvars["click_through"][0].set(d.click_through)
            self._loading = False
            self.overlay.refresh()
            self.set_status("Overlay locked: clicks go through to the slides." if
                            d.click_through else "Overlay unlocked: you can drag it.")
            self._update_buttons(force=True)
            self.mark_dirty(autosave_only=True)
            return
        self.engine.command(action, *args)

    def _on_engine_event(self, name, engine):
        if name == "agenda_start":
            offset = self._start_offset(engine.index)
            if offset is not None and abs(offset) < 3 * 3600:
                offset = int(round(offset))
                engine.start_offset = float(offset)
                if offset < -1:
                    self.set_status("Started %s late: time bank %s" % (
                        format_mmss(int(-offset)), signed(offset)))
                elif offset > 1:
                    self.set_status("Started %s early: time bank %s" % (
                        format_mmss(int(offset)), signed(offset)))
            return
        if name in ("warn", "critical", "end") and self.config.display.sound:
            sound.play(name, self.root)
        if name == "advance":
            line = engine.current
            self.set_status("Started automatically: %s" % (line.label if line else ""))

    # ================================================================ loop
    def _tick(self):
        try:
            while True:
                action = self.hotkeys.events.get_nowait()
                self.do(action)
        except Exception:
            pass
        self._poll_powerpoint()
        t = time.monotonic()
        snap = self.engine.tick()
        d = self.config.display
        snap.info, snap.info_alert = self._info_line(snap)
        self.overlay.render(snap, t)
        self.preview.scale = min(1.0, 56.0 / max(1, d.font_size))
        self.preview.render(snap, d, t)
        self._update_info(snap)
        self._screen_check += 1
        if self._screen_check >= 40:          # about every 2 s
            self._screen_check = 0
            self._check_screens()
        self.root.after(TICK_MS, self._tick)

    # ============================================================= screens
    def _check_screens(self, force=False):
        """React to screens being plugged in or removed while running, and
        rescue a console window that ended up outside every screen."""
        try:
            monitors = winapi.list_monitors(self.root)
        except Exception:
            return
        sig = screens.monitors_signature(monitors)
        changed = sig != self._screens_sig
        if changed and self._screens_sig is not None:
            self.set_status("Screen setup changed: %d screen(s)." % len(monitors))
        if changed:
            self._screens_sig = sig
            self.overlay._monitors = monitors
            self.overlay.refresh()
            self._loading = True
            try:
                self._fill_monitors()
            finally:
                self._loading = False
        if self.root.state() != "normal":
            return            # minimised / maximised: Windows handles those
        current = self.root.geometry()
        parsed = screens.parse_geometry(current)
        if parsed is None:
            return
        w, h, x, y = screens.fit_window(current, monitors, strict=False)
        if (x, y) != parsed[2:] or force:
            self.root.geometry(screens.format_geometry(w, h, x, y))
            self.set_status("Moved the console back onto the screen.")
            current = self.root.geometry()
        self._normal_geometry = current

    def bring_console_back(self):
        """Emergency: put the console in the middle of the main screen."""
        self.root.update_idletasks()      # apply any pending move first
        monitors = winapi.list_monitors(self.root)
        self.overlay._monitors = monitors
        self.overlay.refresh()
        parsed = screens.parse_geometry(self.root.geometry())
        size = parsed[:2] if parsed else (900, 820)
        w, h, x, y = screens.centered(size[0], size[1], monitors[0])
        self.root.deiconify()
        self.root.state("normal")
        self.root.geometry(screens.format_geometry(w, h, x, y))
        self.root.update_idletasks()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(300, lambda: self.root.attributes("-topmost", False))
        try:
            self.root.focus_force()
        except tk.TclError:
            pass
        self._normal_geometry = self.root.geometry()
        self.set_status("Console moved to the main screen.")

    def _end_status(self, snap):
        """(seconds until the end time, seconds the agenda still needs) or None."""
        if not self.config.end_time:
            return None
        return seconds_until(self.config.end_time), snap.agenda_left

    def _info_line(self, snap):
        """Small extra line on the overlay: time to the end clock, time bank."""
        d = self.config.display
        parts, alert = [], False
        end = self._end_status(snap)
        if d.show_end_time and end:
            left, needed = end
            if left >= 0:
                parts.append("until %s: %s" % (self.config.end_time,
                                               format_mmss(int(left))))
            else:
                parts.append("%s +%s" % (self.config.end_time, format_mmss(int(-left))))
            alert = alert or left < needed - 0.5
        if d.show_bank and abs(snap.bank) >= 1:
            parts.append("bank %s" % signed(snap.bank))
            alert = alert or snap.bank < 0
        return "  \u00B7  ".join(parts), alert

    def _update_buttons(self, force=False):
        running = self.engine.running
        started = self.engine.elapsed > 0
        b = self.buttons["toggle"]
        b.configure(text="\u23F8 Pause" if running else ("\u25B6 Resume" if started else "\u25B6 Start"))
        self.buttons["stop"].configure(state="normal" if self.engine.active else "disabled")
        d = self.config.display
        self.buttons["show"].configure(text="Hide overlay" if d.visible else "Show overlay")
        self.buttons["lock"].configure(text="Unlock overlay" if d.click_through else "Lock overlay")

    def _update_info(self, snap):
        ui_key = (snap.index, snap.running, snap.count, snap.started, snap.active)
        if ui_key != self._last_ui:
            self._last_ui = ui_key
            self._update_buttons()
            self._update_tree_marks()
        now = time.time()
        if now - self._last_info < 0.25:
            return
        self._last_info = now
        if snap.index < 0:
            self.lbl_line.configure(text="No lines yet: add one in the agenda below")
            for lbl in (self.lbl_state, self.lbl_next, self.lbl_agenda, self.lbl_end,
                        self.lbl_bank):
                lbl.configure(text="")
            return
        self.lbl_line.configure(text="%d / %d   %s" % (snap.index + 1, snap.count, snap.label))
        if not snap.active:
            state = "Stopped (overlay hidden)" if not self.config.display.show_when_stopped \
                else "Stopped"
        elif snap.running:
            state = "Running"
        elif snap.started:
            state = "Paused"
        else:
            state = "Ready"
        if snap.phase in PHASE_NAMES and (snap.running or snap.started):
            state += " \u2013 " + PHASE_NAMES[snap.phase]
        text = "%s   %s" % (state, snap.text)
        if snap.has_end and snap.length != snap.planned:
            text += "   (length %s \u2192 %s)" % (format_mmss(snap.planned),
                                                format_mmss(snap.length))
        self.lbl_state.configure(text=text)
        lines = self.config.lines
        if snap.index + 1 < len(lines):
            nxt = lines[snap.index + 1]
            how = "starts automatically" if nxt.auto else "start manually"
            if nxt.slide:
                how += " or at slide %d" % nxt.slide
            if nxt.use_bank and nxt.has_end:
                how += ", uses the bank"
            self.lbl_next.configure(text="Next: %s (%s, %s)" % (
                nxt.label, format_mmss(nxt.duration) if nxt.has_end else "open", how))
        else:
            self.lbl_next.configure(text="Next: \u2013 (last line)")
        total = sum(l.duration for l in lines)
        end = time.localtime(now + snap.agenda_left)
        self.lbl_agenda.configure(text="Agenda %s total, %s left, plan ends \u2248 %s" % (
            format_mmss(total), format_mmss(int(round(snap.agenda_left))),
            time.strftime("%H:%M", end)))
        status = self._end_status(snap)
        if status:
            left, needed = status
            if left < 0:
                msg = "End time %s passed %s ago" % (self.config.end_time,
                                                      format_mmss(int(-left)))
                color = "#C0392B"
            else:
                diff = left - needed
                msg = "Until %s: %s left, the agenda needs %s" % (
                    self.config.end_time, format_mmss(int(left)), format_mmss(int(needed)))
                if diff < -0.5:
                    msg += " (%s too much)" % format_mmss(int(round(-diff)))
                    color = "#C0392B"
                else:
                    msg += " (%s to spare)" % format_mmss(int(diff))
                    color = "#1E8449"
            self.lbl_end.configure(text=msg, foreground=color)
        else:
            self.lbl_end.configure(text="No end time set (Agenda \u2192 Ends at)",
                                   foreground="#888")
        bank = snap.bank
        if abs(bank) < 1:
            self.lbl_bank.configure(text="Time bank: on plan", foreground="#444")
        else:
            mode = self.config.bank.mode
            hint = {BANK_SHOW: "\u201cUse bank\u201d gives it to the current line",
                    BANK_SHORTEN: "deficits shorten the upcoming countdowns",
                    BANK_NEXT: "deficits are taken from the next countdown"}[mode]
            if bank > 0 and mode != BANK_SHOW:
                hint = "\u201cUse bank\u201d gives it to the current line"
            self.lbl_bank.configure(text="Time bank: %s  (%s)" % (signed(bank), hint),
                                    foreground="#C0392B" if bank < 0 else "#1E8449")

    # ============================================================ triggers
    def _apply_triggers(self):
        if self.config.triggers.powerpoint and powerpoint.AVAILABLE:
            self.ppt.start()
        elif self.ppt.running:
            self.ppt.stop()
        self.router.reset()
        self._update_ppt_status()

    def _update_ppt_status(self):
        if not hasattr(self, "lbl_ppt"):
            return
        if not powerpoint.AVAILABLE:
            text = powerpoint.UNAVAILABLE_REASON
        elif not self.config.triggers.powerpoint:
            text = "Slide triggers are off."
        else:
            text = self.ppt.status
        self.lbl_ppt.configure(text=text)

    def _poll_powerpoint(self):
        while True:
            try:
                event = self.ppt.events.get_nowait()
            except Exception:
                break
            if not self.config.triggers.powerpoint:
                continue
            if event[0] == "status":
                self._update_ppt_status()
            elif event[0] == "slide":
                _, number, notes, name = event
                done = self.router.on_slide(number, notes)
                if done:
                    self.set_status("Slide %d: %s" % (number, ", ".join(done)))
            elif event[0] == "end":
                done = self.router.on_show_end(self.config.triggers.on_show_end)
                self.set_status("Slideshow ended" + (": " + ", ".join(done) if done else "."))

    # ============================================================== files
    def mark_dirty(self, autosave_only=False):
        if not autosave_only and not self.dirty:
            self.dirty = True
            self._update_title()
        if self._autosave_job:
            self.root.after_cancel(self._autosave_job)
        self._autosave_job = self.root.after(800, self._autosave)

    def _autosave(self):
        self._autosave_job = None
        try:
            data = self.config.to_json()
            if self.root.state() == "normal":
                self._normal_geometry = self.root.geometry()
            # never store the position of a minimised window (-32000, -32000)
            data["console"] = {"file": self.path, "dirty": self.dirty,
                               "geometry": self._normal_geometry}
            tmp = self.session_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)
            os.replace(tmp, self.session_path)
        except Exception as exc:
            self.set_status("Could not save session: %s" % exc)

    def _update_title(self):
        name = os.path.basename(self.path) if self.path else "unsaved agenda"
        self.root.title("%s%s \u2013 %s" % ("*" if self.dirty else "", name, APP_NAME))

    def set_status(self, text):
        self.status.configure(text=text)

    def _confirm_discard(self):
        if not self.dirty or not self.path:
            return True
        answer = messagebox.askyesnocancel(
            APP_NAME, "Save changes to %s?" % os.path.basename(self.path), parent=self.root)
        if answer is None:
            return False
        if answer:
            return self.save_file()
        return True

    def _set_config(self, cfg, path):
        self.config = cfg
        self.path = path
        self.dirty = False
        self.engine.set_config(cfg)
        self._load_into_ui()
        self._register_hotkeys(show_errors=False)
        self._apply_triggers()
        self._autosave()

    def new_file(self):
        if not self._confirm_discard():
            return
        cfg = Config(display=self.config.display, hotkeys=self.config.hotkeys,
                     bank=self.config.bank, triggers=self.config.triggers)
        cfg.lines = [Line("Item 1", COUNTDOWN, 300)]
        self._set_config(cfg, None)
        self.set_status("New agenda.")

    def open_file(self):
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(parent=self.root, title="Open agenda",
                                          filetypes=[("Slidewatch JSON", "*.json"),
                                                     ("All files", "*.*")])
        if path:
            self.open_path(path)

    def open_path(self, path):
        try:
            cfg = load_config(path)
        except Exception as exc:
            messagebox.showerror(APP_NAME, "Could not open %s:\n%s" % (path, exc),
                                 parent=self.root)
            return
        self._set_config(cfg, os.path.abspath(path))
        self.set_status("Opened %s (%d lines)." % (os.path.basename(path), len(cfg.lines)))

    def append_file(self):
        path = filedialog.askopenfilename(parent=self.root, title="Append lines from",
                                          filetypes=[("Slidewatch JSON", "*.json"),
                                                     ("All files", "*.*")])
        if not path:
            return
        try:
            cfg = load_config(path)
        except Exception as exc:
            messagebox.showerror(APP_NAME, "Could not read %s:\n%s" % (path, exc),
                                 parent=self.root)
            return
        start = len(self.config.lines)
        self.config.lines.extend(cfg.lines)
        self._after_structure_change(start)
        self.set_status("Appended %d lines." % len(cfg.lines))

    def save_file(self):
        if not self.path:
            return self.save_file_as()
        try:
            save_config(self.config, self.path)
        except Exception as exc:
            messagebox.showerror(APP_NAME, "Could not save:\n%s" % exc, parent=self.root)
            return False
        self.dirty = False
        self._update_title()
        self._autosave()
        self.set_status("Saved %s." % os.path.basename(self.path))
        return True

    def save_file_as(self):
        initial = "".join(c if c.isalnum() or c in " -_" else "_"
                          for c in self.config.title).strip() or "agenda"
        path = filedialog.asksaveasfilename(parent=self.root, title="Save agenda as",
                                            defaultextension=".json",
                                            initialfile=initial + ".json",
                                            filetypes=[("Slidewatch JSON", "*.json")])
        if not path:
            return False
        self.path = path
        return self.save_file()

    # ============================================================== misc
    def _on_overlay_moved(self):
        d = self.config.display
        self._loading = True
        try:
            for attr in ("anchor", "margin_x", "margin_y", "font_size"):
                var, to_ui = self.dvars[attr][:2]
                value = getattr(d, attr)
                var.set(to_ui(value) if to_ui else value)
            self._fill_monitors()
        finally:
            self._loading = False
        self.preview._key = None
        self.mark_dirty()

    def reset_overlay_position(self):
        d = self.config.display
        d.anchor, d.margin_x, d.margin_y, d.visible = "top-right", 40, 40, True
        self._on_overlay_moved()
        self.overlay.refresh()

    def reset_display(self):
        from .model import Display
        keep = self.config.display
        fresh = Display()
        fresh.monitor = keep.monitor
        self.config.display = fresh
        self._load_into_ui()
        self.mark_dirty()

    def show_help(self):
        keys = "\n".join("  %-22s %s" % (HOTKEY_LABELS[a], self.config.hotkeys.get(a) or "(off)")
                         for a in DEFAULT_HOTKEYS)
        messagebox.showinfo(APP_NAME, (
            "1. Build the agenda: one line per item, countdown or timer.\n"
            "   'Start automatically' chains a line to the one before it.\n"
            "2. Start the first line. The overlay floats above PowerPoint.\n"
            "   Stop resets the line and hides the overlay until you start again.\n"
            "3. When a countdown nears its end it turns amber, then pulses red,\n"
            "   then flashes and counts the overtime (+0:45) until you go on.\n\n"
            "Hotkeys (work while PowerPoint has focus):\n%s\n\n"
            "Drag the overlay to move it, Ctrl + mouse wheel to resize it.\n"
            "Lock it to let clicks pass through to the slides.\n"
            "Time & triggers: time bank, end time and PowerPoint slide triggers.\n"
            "File > Save writes the agenda and all settings as JSON.") % keys,
            parent=self.root)

    def quit(self):
        if not self._confirm_discard():
            return
        self._autosave()
        self.hotkeys.stop()
        self.ppt.stop()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
        self.overlay.destroy()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    path = argv[0] if argv else None
    app = App(path)
    app.run()
