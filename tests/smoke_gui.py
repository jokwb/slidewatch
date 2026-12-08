"""End-to-end smoke test: starts the real app, drives it through its
commands and exits non-zero on any error. Used by CI on a Windows runner.

    python tests/smoke_gui.py [screenshot-folder]

If Pillow is installed and a folder is given, screenshots are saved there.
"""

import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

# keep the user's real session untouched
_home = tempfile.mkdtemp(prefix="slidewatch-smoke-")
os.environ["APPDATA"] = _home
os.environ["HOME"] = _home

from slidewatch import winapi  # noqa: E402
from slidewatch.console import App  # noqa: E402
from slidewatch.overlay import TRANSPARENT_KEY  # noqa: E402

errors = []
shots_dir = sys.argv[1] if len(sys.argv) > 1 else None


def shot(app, name):
    """Save a screenshot and check the overlay really is see-through."""
    if not shots_dir:
        return
    try:
        from PIL import ImageGrab
    except ImportError:
        return
    app.root.update()
    os.makedirs(shots_dir, exist_ok=True)
    img = ImageGrab.grab(all_screens=True)
    img.save(os.path.join(shots_dir, name + ".png"))
    if not app.overlay.shown:
        return
    win = app.overlay.win
    box = (win.winfo_rootx(), win.winfo_rooty(),
           win.winfo_rootx() + win.winfo_width(), win.winfo_rooty() + win.winfo_height())
    crop = img.crop(box).convert("RGB")
    total = crop.width * crop.height
    key = tuple(int(TRANSPARENT_KEY[i:i + 2], 16) for i in (1, 3, 5))
    colors = crop.getcolors(maxcolors=total) or []
    leaked = sum(n for n, c in colors if c == key) / float(total or 1)
    print("%s: overlay %s, key-colored pixels %.1f%%, intended %s, tk %s" % (
        name, box, leaked * 100, app.overlay.placed, win.geometry()))
    mon = app.overlay.monitor()
    d = app.config.display
    if d.anchor == "top-right" and abs(box[2] - (mon.x + mon.width - d.margin_x)) > 2:
        errors.append("%s: overlay is not in its corner: %s on %s" % (name, box, mon))
    if app.overlay.transparent and leaked > 0.02:
        errors.append("%s: overlay background is not transparent" % name)
    if os.environ.get("SMOKE_PRINT_SHOTS"):
        import base64
        import io
        margin = 60
        region = img.crop((max(0, box[0] - margin), max(0, box[1] - margin),
                           min(img.width, box[2] + margin), min(img.height, box[3] + margin)))
        for label, picture in (("overlay", region), ("screen", img.resize(
                (img.width // 2, img.height // 2)))):
            buf = io.BytesIO()
            picture.convert("RGB").save(buf, "PNG", optimize=True)
            print("SHOT %s-%s %s" % (name, label, base64.b64encode(buf.getvalue()).decode()))


def write_offscreen_session():
    """A session saved on a screen that is gone: the console must still show."""
    import json
    from slidewatch.console import app_data_dir
    from slidewatch.model import default_config
    data = default_config().to_json()
    data["console"] = {"file": None, "dirty": False, "geometry": "900x820+-6000+4000"}
    with open(os.path.join(app_data_dir(), "session.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh)


def check_console_visible(app, when):
    root = app.root
    root.update()
    mons = winapi.list_monitors(root)
    x, y = root.winfo_x(), root.winfo_y()
    on_screen = any(m.contains(x + 50, y + 10) for m in mons)
    print("%s: console at %s, on screen: %s" % (when, root.geometry(), on_screen))
    if not on_screen:
        errors.append("%s: console window is off-screen at %s" % (when, root.geometry()))


def main():
    write_offscreen_session()
    probe = App()
    check_console_visible(probe, "start with off-screen session")
    probe.root.geometry("+9000+9000")         # a screen was unplugged while running
    probe.root.update()
    probe._check_screens()
    check_console_visible(probe, "after screen change")
    probe.root.geometry("+9000+9000")
    probe.do("show_console")
    check_console_visible(probe, "after emergency hotkey")
    probe.dirty = False
    probe.quit()

    example = os.path.join(os.path.dirname(HERE), "examples", "weekly-meeting.json")
    app = App(example)
    app.root.report_callback_exception = (
        lambda *exc: errors.append("".join(traceback.format_exception(*exc))))
    root = app.root
    print("monitors:", winapi.list_monitors(root))
    print("hotkey errors:", app.hotkey_errors)
    print("overlay transparent:", app.overlay.transparent)

    def step1():
        app.do("start")
        app.engine.add_time(-(app.engine.current.duration - 25))  # into the red zone

    def step2():
        shot(app, "1-critical")
        app.do("next")
        app.do("plus_minute")
        app._set_display("style", "ring+digits")
        app._set_display("click_through", True)

    def step3():
        shot(app, "2-ring")
        app.engine.add_time(-(app.engine.current.duration + 120) + 2)  # just before zero

    def step4():
        shot(app, "3-overtime")
        from slidewatch import powerpoint
        print("powerpoint available:", powerpoint.AVAILABLE, "status:", app.ppt.status)
        if sys.platform == "win32" and os.environ.get("EXPECT_PYWIN32"):
            if not powerpoint.AVAILABLE:
                errors.append("pywin32 missing: slide triggers unavailable")
            elif not app.ppt.running:
                errors.append("PowerPoint watcher thread is not running")
        # a fake slide change goes through the same path as the real watcher
        app.do("stop")
        app.config.triggers.powerpoint = True
        app.ppt.events.put(("slide", 1, "[timer: line 2]", "deck.pptx"))
        app._poll_powerpoint()
        if not (app.engine.index == 1 and app.engine.running and app.engine.active):
            errors.append("slide trigger did not start line 2")
        app.ppt.events.put(("end",))
        app._poll_powerpoint()
        for cmd in ("toggle", "toggle", "previous", "reset", "minus_minute", "next",
                    "show_hide", "show_hide", "click_through", "reset_all"):
            app.do(cmd)
        app.dirty = False
        app.quit()

    root.after(300, step1)
    root.after(1500, step2)
    root.after(2500, step3)
    root.after(5000, step4)
    root.after(20000, lambda: (errors.append("timeout"), root.destroy()))
    app.run()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        errors.append(traceback.format_exc())
    if errors:
        print("\n".join(errors))
        sys.exit(1)
    print("smoke test passed")
