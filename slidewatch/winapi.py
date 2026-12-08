"""Thin ctypes wrappers around the Win32 API.

Everything here degrades to a harmless no-op on other platforms so the app
can still be developed and tested on macOS/Linux.
"""

import ctypes
import queue
import sys
import threading

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    # explicit signatures so 64-bit handles are not truncated
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    user32.SetWindowLongW.restype = ctypes.c_long
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    wintypes.UINT]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
    user32.GetMonitorInfoW.restype = wintypes.BOOL
    user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT,
                                          wintypes.WPARAM, wintypes.LPARAM]
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int,
                                      wintypes.UINT, wintypes.UINT]
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
WS_EX_APPWINDOW = 0x00040000
HWND_TOPMOST = -1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
GA_ROOT = 2
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000

_MODIFIERS = {
    "ctrl": MOD_CONTROL, "control": MOD_CONTROL, "strg": MOD_CONTROL,
    "alt": MOD_ALT, "shift": MOD_SHIFT, "win": MOD_WIN, "super": MOD_WIN,
}

_KEYS = {
    "space": 0x20, "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B,
    "escape": 0x1B, "backspace": 0x08, "pageup": 0x21, "pgup": 0x21,
    "pagedown": 0x22, "pgdn": 0x22, "end": 0x23, "home": 0x24, "left": 0x25,
    "up": 0x26, "right": 0x27, "down": 0x28, "insert": 0x2D, "ins": 0x2D,
    "delete": 0x2E, "del": 0x2E, "pause": 0x13, "scrolllock": 0x91,
    "plus": 0xBB, "minus": 0xBD, "comma": 0xBC, "period": 0xBE,
    "numpadplus": 0x6B, "add": 0x6B, "numpadminus": 0x6D, "subtract": 0x6D,
    "multiply": 0x6A, "divide": 0x6F, "decimal": 0x6E,
}
for _i in range(10):
    _KEYS[str(_i)] = 0x30 + _i
    _KEYS["numpad%d" % _i] = 0x60 + _i
    _KEYS["num%d" % _i] = 0x60 + _i
for _i in range(26):
    _KEYS[chr(ord("a") + _i)] = ord("A") + _i
for _i in range(1, 25):
    _KEYS["f%d" % _i] = 0x6F + _i


def parse_hotkey(text):
    """'ctrl+alt+space' -> (modifiers, virtual_key). Raises ValueError."""
    parts = [p.strip().lower() for p in str(text).replace("-", "+").split("+")]
    parts = [p for p in parts if p]
    if not parts:
        raise ValueError("empty hotkey")
    mods = 0
    key = None
    for part in parts:
        if part in _MODIFIERS:
            mods |= _MODIFIERS[part]
        elif key is None and part in _KEYS:
            key = _KEYS[part]
        else:
            raise ValueError("unknown key %r" % part)
    if key is None:
        raise ValueError("hotkey needs a key besides modifiers")
    return mods, key


# --------------------------------------------------------------------- DPI
def set_dpi_aware():
    """Avoid blurry, bitmap-scaled windows on high-DPI screens."""
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # system aware
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def set_app_id(app_id):
    """Group the windows under Slidewatch's own taskbar icon instead of
    python.exe's when running from source."""
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(str(app_id))
    except Exception:
        pass


# ---------------------------------------------------------------- monitors
class Monitor:
    def __init__(self, x, y, width, height, primary=False, name="", work=None):
        self.x, self.y, self.width, self.height = x, y, width, height
        self.primary = primary
        self.name = name
        # work area = screen minus the taskbar: (x, y, width, height)
        self.work = work or (x, y, width, height)

    def describe(self, index):
        return "%d: %dx%d%s" % (index + 1, self.width, self.height,
                                " (primary)" if self.primary else "")

    def contains(self, px, py):
        return (self.x <= px < self.x + self.width and
                self.y <= py < self.y + self.height)

    def __repr__(self):
        return "Monitor(%d, %d, %d, %d, primary=%s)" % (
            self.x, self.y, self.width, self.height, self.primary)


def list_monitors(tk_root=None):
    """Primary monitor first, the others ordered left to right."""
    monitors = []
    if IS_WINDOWS:
        try:
            class RECT(ctypes.Structure):
                _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                            ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

            class MONITORINFOEXW(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT),
                            ("rcWork", RECT), ("dwFlags", wintypes.DWORD),
                            ("szDevice", wintypes.WCHAR * 32)]

            proc_type = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p,
                                           ctypes.c_void_p,
                                           ctypes.POINTER(RECT), ctypes.c_ssize_t)

            def callback(hmon, hdc, rect, data):
                info = MONITORINFOEXW()
                info.cbSize = ctypes.sizeof(MONITORINFOEXW)
                if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                    r = info.rcMonitor
                    w = info.rcWork
                    monitors.append(Monitor(r.left, r.top, r.right - r.left,
                                            r.bottom - r.top,
                                            bool(info.dwFlags & 1), info.szDevice,
                                            (w.left, w.top, w.right - w.left,
                                             w.bottom - w.top)))
                return 1

            user32.EnumDisplayMonitors(None, None, proc_type(callback), 0)
        except Exception:
            monitors = []
    if not monitors and tk_root is not None:
        monitors = [Monitor(0, 0, tk_root.winfo_screenwidth(),
                            tk_root.winfo_screenheight(), True, "screen")]
    if not monitors:
        monitors = [Monitor(0, 0, 1920, 1080, True, "default")]
    monitors.sort(key=lambda m: (not m.primary, m.x, m.y))
    return monitors


def pick_monitor(monitors, index):
    """index -1 = last monitor (the projector if there is one)."""
    if index is None or index < 0 or index >= len(monitors):
        return monitors[-1]
    return monitors[index]


# ----------------------------------------------------------- window styles
def _hwnd(window):
    window.update_idletasks()
    child = window.winfo_id()
    return user32.GetAncestor(child, GA_ROOT) or user32.GetParent(child) or child


def _get_ex(hwnd):
    return user32.GetWindowLongW(hwnd, GWL_EXSTYLE)


def _set_ex(hwnd, value):
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ctypes.c_long(value & 0xFFFFFFFF).value)


def configure_overlay_window(window, click_through):
    """No taskbar entry, never steals focus from PowerPoint, optional
    click-through so mouse clicks reach the slides underneath."""
    if not IS_WINDOWS:
        return
    try:
        hwnd = _hwnd(window)
        style = _get_ex(hwnd)
        style |= WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        style &= ~WS_EX_APPWINDOW
        if click_through:
            style |= WS_EX_TRANSPARENT
        else:
            style &= ~WS_EX_TRANSPARENT
        _set_ex(hwnd, style)
        keep_on_top(window)
    except Exception:
        pass


def place_window(window, x, y, width, height):
    """Move and size the window directly. Tk on Windows does not always move
    an overrideredirect window when only its size request changed."""
    if not IS_WINDOWS:
        return
    try:
        user32.SetWindowPos(_hwnd(window), ctypes.c_void_p(HWND_TOPMOST), int(x), int(y),
                            int(width), int(height), SWP_NOACTIVATE)
    except Exception:
        pass


def keep_on_top(window):
    """Re-assert topmost without activating; slideshows like to push it back."""
    if not IS_WINDOWS:
        try:
            window.attributes("-topmost", True)
        except Exception:
            pass
        return
    try:
        user32.SetWindowPos(_hwnd(window), ctypes.c_void_p(HWND_TOPMOST), 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
    except Exception:
        pass


# ----------------------------------------------------------------- hotkeys
class HotkeyManager:
    """System-wide hotkeys via RegisterHotKey, so they work while
    PowerPoint (or anything else) has the keyboard focus.

    Hotkey presses are put on :attr:`events`; poll it from the GUI thread.
    """

    available = IS_WINDOWS

    def __init__(self):
        self.events = queue.Queue()
        self._thread = None
        self._thread_id = None

    def register(self, mapping):
        """mapping: {action: 'ctrl+alt+x'}. Returns {action: error} for the
        hotkeys that could not be registered."""
        self.stop()
        errors = {}
        parsed = {}
        for action, text in mapping.items():
            if not text:
                continue
            try:
                parsed[action] = parse_hotkey(text)
            except ValueError as exc:
                errors[action] = str(exc)
        if not IS_WINDOWS:
            for action in parsed:
                errors.setdefault(action, "global hotkeys are only available on Windows")
            return errors
        ready = threading.Event()
        result = {}

        def run():
            self._thread_id = kernel32.GetCurrentThreadId()
            ids = {}
            for n, (action, (mods, vk)) in enumerate(parsed.items(), start=1):
                if user32.RegisterHotKey(None, n, mods | MOD_NOREPEAT, vk):
                    ids[n] = action
                else:
                    result[action] = "already used by another program"
            ready.set()
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam in ids:
                    self.events.put(ids[msg.wParam])
            for n in ids:
                user32.UnregisterHotKey(None, n)

        self._thread = threading.Thread(target=run, name="hotkeys", daemon=True)
        self._thread.start()
        ready.wait(2.0)
        errors.update(result)
        return errors

    def stop(self):
        if self._thread and self._thread.is_alive() and self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(1.0)
        self._thread = None
        self._thread_id = None
