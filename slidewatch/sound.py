"""Short, unobtrusive beeps. Uses winsound on Windows, the Tk bell elsewhere."""

import threading

try:
    import winsound
except ImportError:  # not Windows
    winsound = None

PATTERNS = {
    "warn": [(880, 140)],
    "critical": [(988, 120), (0, 80), (988, 120)],
    "end": [(1319, 180), (0, 90), (1319, 180), (0, 90), (1319, 380)],
    "advance": [(660, 120)],
    "test": [(880, 140), (0, 80), (1319, 200)],
}


def play(name, tk_root=None):
    pattern = PATTERNS.get(name)
    if not pattern:
        return
    if winsound is None:
        if tk_root is not None:
            try:
                tk_root.bell()
            except Exception:
                pass
        return

    def run():
        import time
        for freq, ms in pattern:
            try:
                if freq:
                    winsound.Beep(freq, ms)
                else:
                    time.sleep(ms / 1000.0)
            except Exception:
                return

    threading.Thread(target=run, name="beep", daemon=True).start()
