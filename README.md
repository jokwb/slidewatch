# Timekeeper

A deliberately small meeting timer for Windows. It draws **only the time**, with no
window or frame around it, on top of whatever is on screen, such as a
PowerPoint slideshow. A console window next to it holds the agenda and all the
controls.

![states: normal, warning, almost over, time is up](docs/states.png)

## Features

- **Floating overlay:** only the digits (plus an optional ring, progress line and
  label) are drawn, always on top of the slideshow. You can drag it with the
  mouse, resize it with Ctrl + mouse wheel and pick a screen and corner for it.
- **Lock (click-through):** once locked, mouse clicks pass through the overlay to
  the slides underneath. Clicking the overlay never takes the keyboard focus
  away from PowerPoint.
- **Agenda lines:** each line has a label, a type, a length, a start mode and an
  optional color:
  - *Countdown* runs from the length down to 0:00.
  - *Timer* counts up from 0:00. Its optional target triggers the same warnings
    as a countdown.
  - *Start automatically when the previous line ends* chains lines together. A
    manual line waits for you, and the previous line keeps counting overtime
    (`+0:45`) until you press **Next**.
- **Urgency:** the display turns amber at the warning threshold and red
  at "almost over". In the red zone it pulses faster and faster as the end
  approaches, then flashes when time is up. All thresholds can be set globally
  and per line. For short lines the global thresholds are capped at half and a
  quarter of the length, so a 2-minute item doesn't start out amber.
- **(M)M:SS** format, for example `4:59` and `90:00`. A countdown never shows
  `0:00` early.
- **Styles:** digits, ring, or ring + digits. The ring is a disc whose transparent
  wedge grows clockwise as the time runs out. There's also an optional thin
  progress line and the line's label.
- **Global hotkeys** that work while PowerPoint has the focus. Every hotkey also
  has a button in the console.
- **Optional beeps** at the warning, "almost over" and zero.
- **JSON import/export** of the whole setup (agenda, look and hotkeys), plus
  *Append lines from file* to merge agendas.
- **Remembers your session:** the last agenda and settings are restored on start.
  It also shows the planned end time of the meeting ("ends ≈ 15:42") as you go.
- No dependencies beyond the Python standard library (tkinter + ctypes).

## Getting the app

### Option A: download the exe (no Python needed)

Every push builds `Timekeeper.exe` on GitHub Actions:
**Actions → "Test and build Windows exe" → latest run → Artifacts →
`Timekeeper-windows`**. Unzip it and run `Timekeeper.exe`. It's a single portable
file that needs no installation.

If you push a tag such as `v1.0.0`, the exe is also attached to a GitHub release.

### Option B: build the exe yourself

1. Install Python 3.9 or newer from [python.org](https://www.python.org/downloads/)
   (tkinter is included).
2. Double-click `build.bat`, or run:

   ```bat
   python -m pip install pyinstaller
   python -m PyInstaller --noconfirm --clean timekeeper.spec
   ```

3. Your app is at `dist\Timekeeper.exe`. Copy it anywhere, for example onto a USB stick.

### Option C: run from source

```bat
python run.py
python run.py examples\weekly-meeting.json
```

The app also runs on macOS and Linux for development, but there the overlay
has a black background, and global hotkeys and click-through are only
available on Windows.

## Using it

1. Build the agenda in the **Agenda** tab with *Add line*, edit the selected line
   at the bottom and reorder lines with *Move up/down*. Double-click a line to make it
   the current one.
2. Start the presentation in PowerPoint. The overlay goes to the last screen
   (the projector) by default. You can change that in **Display → Position**.
3. Press **Start** or `Ctrl+Alt+Space`. Use `Ctrl+Alt+→` to move on to the next
   item.

### Default hotkeys

| Action                 | Hotkey            |
|------------------------|-------------------|
| Start / pause          | `Ctrl+Alt+Space`  |
| Next line              | `Ctrl+Alt+→`      |
| Previous line          | `Ctrl+Alt+←`      |
| Reset line             | `Ctrl+Alt+R`      |
| +1 minute              | `Ctrl+Alt+↑`      |
| −1 minute              | `Ctrl+Alt+↓`      |
| Show / hide overlay    | `Ctrl+Alt+H`      |
| Lock / unlock overlay  | `Ctrl+Alt+L`      |

You can change them in the **Hotkeys** tab. The format is `ctrl`/`alt`/`shift`/`win`
plus a key: `a`–`z`, `0`–`9`, `f1`–`f24`, `space`, `left`, `right`, `up`, `down`,
`pageup`, `pagedown`, `home`, `end`, `numpad0`–`numpad9`. If a combination is
taken by another program, the tab says so.

Notes:

- **Next** keeps the running state: if the timer was running, the next line
  starts right away; if it was paused, the next line is only selected.
- **+1 / −1 minute** changes the length of the current countdown (or a timer's
  target). For an open-ended timer it shifts the clock instead.
- A paused timer is shown dimmed on the overlay, so you can see it isn't
  running.

## JSON format

Durations can be written as `"M:SS"`, `"H:MM:SS"`, a plain number of minutes (`"5"`),
units (`"1m30s"`) or an integer number of seconds. Everything except `lines`
is optional. Missing keys use the defaults.

```json
{
  "app": "timekeeper",
  "version": 1,
  "title": "Weekly team meeting",
  "lines": [
    { "label": "Welcome",    "type": "countdown", "duration": "2:00",  "start": "manual" },
    { "label": "Updates",    "type": "countdown", "duration": "10:00", "start": "auto" },
    { "label": "Main topic", "type": "countdown", "duration": "20:00", "start": "manual",
      "warn": "5:00", "critical": "1:00", "color": "#7FD1FF" },
    { "label": "Open end",   "type": "timer",     "duration": "0:00",  "start": "manual" }
  ],
  "display": {
    "style": "ring+digits",
    "show_label": true,
    "show_bar": true,
    "font_family": "Segoe UI",
    "font_size": 72,
    "bold": true,
    "color_normal": "#FFFFFF",
    "color_warn": "#FFB000",
    "color_critical": "#FF3B30",
    "color_overtime": "#FF3B30",
    "outline_color": "#000000",
    "outline_width": 2,
    "opacity": 1.0,
    "warn_at": "2:00",
    "critical_at": "0:30",
    "pulse": true,
    "flash_seconds": 10,
    "monitor": -1,
    "anchor": "top-right",
    "margin_x": 40,
    "margin_y": 40,
    "click_through": false,
    "visible": true,
    "sound": false,
    "hide_when_idle": false
  },
  "hotkeys": {
    "toggle": "ctrl+alt+space",
    "next": "ctrl+alt+right",
    "previous": "ctrl+alt+left",
    "reset": "ctrl+alt+r",
    "plus_minute": "ctrl+alt+up",
    "minus_minute": "ctrl+alt+down",
    "show_hide": "ctrl+alt+h",
    "click_through": "ctrl+alt+l"
  }
}
```

| Key | Meaning |
|-----|---------|
| `type` | `countdown` or `timer` (counts up; `stopwatch` is accepted too) |
| `duration` | countdown length, or the timer's target (`0:00` = open end) |
| `start` | `manual`, or `auto` = starts when the previous line ends |
| `color` | optional normal color of this line |
| `warn`, `critical` | optional per-line "time left" thresholds |
| `style` | `digits`, `ring` or `ring+digits` |
| `monitor` | `-1` = last screen (projector), `0` = primary, `1` = second, … |
| `anchor` | `top-left`, `top`, `top-right`, `left`, `center`, `right`, `bottom-left`, `bottom`, `bottom-right` |
| `margin_x`, `margin_y` | distance in pixels from that corner |
| `flash_seconds` | how long to flash after reaching zero (`0` = off) |
| `hide_when_idle` | hide the overlay until the first line is started |

A bare JSON list of lines is accepted too. Examples are in [`examples/`](examples).

The last session is saved to `%APPDATA%\Timekeeper\session.json`.

## Project layout

```
run.py                  entry point (also used by PyInstaller)
timekeeper/
  engine.py             timer logic (no GUI): commands, phases, auto-chaining
  model.py              agenda/display/hotkey data + JSON import/export
  overlay.py            transparent always-on-top overlay + shared renderer
  console.py            the control window
  winapi.py             Win32 via ctypes: hotkeys, click-through, monitors, DPI
  sound.py              beeps
  timefmt.py            (M)M:SS parsing and formatting
tests/                  unit tests + a GUI smoke test (run on Windows in CI)
timekeeper.spec         PyInstaller recipe for the single-file exe
build.bat               one-click build
```

Run the tests with `python -m unittest discover -s tests -t .`.

### Adding other triggers

Everything that changes the timer goes through one method,
`Engine.command(name, *args)`, where `name` is one of `start`, `pause`, `toggle`,
`next`, `previous`, `select` (with a line index), `reset`, `reset_all`,
`plus_minute`, `minus_minute` or `add_time` (with seconds). Buttons and hotkeys
already use it. Another trigger source, such as PowerPoint slide-change events
via COM, only needs to call `app.do(...)` from the Tk thread.
