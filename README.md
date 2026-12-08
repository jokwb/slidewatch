# <img src="slidewatch/assets/slidewatch.png" width="40" align="top" alt=""> Slidewatch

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
- **Start, pause, stop:** Slidewatch starts *stopped*, so nothing is drawn until
  you start a line. **Stop** resets the current line and hides the overlay again.
  A paused timer stays visible but dimmed.
- **End time:** set the meeting's real end time (for example `15:30`). The console
  and, optionally, the overlay show the time left until then ("until 15:30:
  23:10"). It turns red as soon as the rest of the agenda no longer fits.
- **Time bank:** each finished line is compared with its plan. Time saved goes
  in (+) and overruns go out (−). Overtime of the running line counts
  immediately, and so does starting the meeting late. By default the bank is
  only shown in the console, not on the overlay. **Use bank** gives it to the
  current line: savings make the line longer, and a deficit makes it shorter.
  A line with **Use the time bank** ticked, such as a closing discussion, takes
  the bank automatically when it starts. Optionally, deficits can shorten the
  upcoming countdowns automatically.
- **PowerPoint slide triggers:** when a line is tied to a slide number, or a
  slide's speaker notes contain a tag such as `[timer: next]`, the timer follows
  the slideshow.
- **Global hotkeys** that work while PowerPoint has the focus. Every hotkey also
  has a button in the console.
- **Optional beeps** at the warning, "almost over" and zero.
- **JSON import/export** of the whole setup (agenda, look and hotkeys), plus
  *Append lines from file* to merge agendas.
- **Remembers your session:** the last agenda and settings are restored on start.
  It also shows the planned end time of the meeting ("ends ≈ 15:42") as you go.
- No dependencies beyond the Python standard library (tkinter + ctypes). The only
  exception is the optional `pywin32` for the PowerPoint triggers, which is bundled
  in the exe.

## Getting the app

### Option A: download the exe (no Python needed)

Every push builds `Slidewatch.exe` on GitHub Actions:
**Actions → "Test and build Windows exe" → latest run → Artifacts →
`Slidewatch-windows`**. Unzip it and run `Slidewatch.exe`. It's a single portable
file that needs no installation.

Releases: publish a release on GitHub (Releases → *Draft a new release* →
new tag such as `v1.2.0` → *Publish*), or push a `v*` tag. Either way, CI builds
`Slidewatch.exe` and attaches it to that release. On a public repository,
GitHub-hosted Actions runners cost no minutes.

### Option B: build the exe yourself with uv (recommended)

[uv](https://docs.astral.sh/uv/) installs the right Python version, which
includes tkinter, and all dependencies from `uv.lock` in one step.

1. Install uv once, in PowerShell:

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

   or with `winget install --id=astral-sh.uv -e`.
2. In the project folder, double-click `build.bat` (it uses uv when it finds it),
   or run:

   ```bat
   uv sync --group build
   uv run pyinstaller --noconfirm --clean slidewatch.spec
   ```

3. Your app is at `dist\Slidewatch.exe`. Copy it anywhere, for example onto a USB stick.

Without uv, `build.bat` falls back to pip. That needs Python 3.9 or newer from
[python.org](https://www.python.org/downloads/), and does
`pip install pyinstaller pywin32` followed by the same PyInstaller command.

### Option C: run from source

With uv:

```bat
uv sync
uv run slidewatch
uv run slidewatch examples\weekly-meeting.json
```

`uv sync` creates `.venv` with Python 3.12 (from `.python-version`) and installs
`pywin32` on Windows. The dependency groups are:

| Command | Installs |
|---------|----------|
| `uv sync` | the app and `pywin32` (Windows only) |
| `uv sync --group build` | + PyInstaller, for building the exe |
| `uv sync --group dev` | + Pillow, for screenshots in the GUI smoke test |
| `uv sync --all-groups` | everything |

Without uv: `pip install pywin32` (optional, for the slide triggers), then
`python run.py [agenda.json]`.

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
| Stop (hide overlay)    | `Ctrl+Alt+S`      |
| Next line              | `Ctrl+Alt+→`      |
| Previous line          | `Ctrl+Alt+←`      |
| Reset line             | `Ctrl+Alt+R`      |
| +1 minute              | `Ctrl+Alt+↑`      |
| −1 minute              | `Ctrl+Alt+↓`      |
| Show / hide overlay    | `Ctrl+Alt+H`      |
| Lock / unlock overlay  | `Ctrl+Alt+L`      |
| Give time bank to line | (none, can be set) |
| Bring console back     | `Ctrl+Alt+C`      |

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

### Changing screens (office monitor, projector, meeting room)

- When it starts, Slidewatch only reuses the saved console position if that
  position is on one of the screens that are connected now. Otherwise the
  console opens in the middle of the main screen.
- While it runs, Slidewatch checks the screens every two seconds. If a screen
  is plugged in or removed, the overlay moves to the right screen, and a
  console that was on a removed screen comes back.
- The overlay is always kept inside its screen. If its screen is gone, it goes
  to the last connected screen.
- Emergency: `Ctrl+Alt+C` (or *Overlay → Move console to the main screen*)
  puts the console in the middle of the main screen and brings it to the front.

## Time bank and end time

Set **Starts at** and **Ends at** in the Agenda tab (both optional, as `HH:MM`).

- *Time left until the end time* counts down to the real clock time. Next to it,
  the console shows how long the remaining agenda needs and whether it still
  fits.
- The *time bank* is the difference between the plan and reality. A line that
  ends early adds its unused time, and a line that overruns subtracts its
  overtime. If the meeting starts late, the bank starts negative. Without a
  start time, the planned start is the end time minus the agenda length.
- Tick **Use the time bank** on a line, such as a closing discussion, and that
  line takes the whole bank when it starts. Saved time makes it longer, and a
  deficit makes it shorter, but never below the minimum share. In the agenda
  list such lines are marked with `±` after their length.
- The audience sees no bank information unless you turn on *Show the bank on
  the overlay*. They only see the time, which already includes any adjustment.
- In **Time & triggers → Time bank**, choose what happens to a deficit:
  - **Only show it** (default): nothing changes by itself. *Use bank* (button,
    menu or a hotkey you assign) adds the bank to the current line, or takes the
    deficit from it.
  - **Shorten upcoming countdowns:** the deficit is spread over all remaining
    countdowns in proportion to their length.
  - **Take it from the next countdown:** the next line absorbs as much as it can,
    and the rest carries over.
  - In both automatic modes, a line is never cut below a minimum share of its
    plan (50% by default), and cuts are made in 5-second steps. The console shows
    "length 10:00 → 8:20".

## PowerPoint slide triggers

Slidewatch watches a running PowerPoint slideshow and can drive the timer from
it. It needs Windows and the `pywin32` package, which is bundled in
`Slidewatch.exe` and installed by `uv sync`. Without uv, install it with `pip install pywin32`.

- **Slide numbers:** in the line editor, set *or at PowerPoint slide*. When the
  slideshow reaches that slide, the line starts.
- **Tags in the speaker notes:** write any of these into a slide's notes:

  | Tag | Effect |
  |-----|--------|
  | `[timer: next]` | next line |
  | `[timer: Q&A]` | the line with that label |
  | `[timer: line 3]` or `[timer: 3]` | line 3 |
  | `[timer: start]` / `[timer: pause]` / `[timer: stop]` | as the buttons |

- Triggers only move **forward**. Going back a slide to show something again
  never restarts an earlier item. While the timer is stopped, any trigger may
  start any line.
- **Time & triggers → When the slideshow ends** decides what happens then: keep
  running, pause, or stop.
- Slidewatch checks PowerPoint a few times per second, so it doesn't matter
  whether PowerPoint is started before or after Slidewatch.

## JSON format

Durations can be written as `"M:SS"`, `"H:MM:SS"`, a plain number of minutes (`"5"`),
units (`"1m30s"`) or an integer number of seconds. Everything except `lines`
is optional. Missing keys use the defaults.

```json
{
  "app": "slidewatch",
  "version": 1,
  "title": "Weekly team meeting",
  "start_time": "14:00",
  "end_time": "14:45",
  "lines": [
    { "label": "Welcome",    "type": "countdown", "duration": "2:00",  "start": "manual" },
    { "label": "Updates",    "type": "countdown", "duration": "10:00", "start": "auto" },
    { "label": "Main topic", "type": "countdown", "duration": "20:00", "start": "manual",
      "warn": "5:00", "critical": "1:00", "color": "#7FD1FF" },
    { "label": "Discussion", "type": "countdown", "duration": "10:00", "start": "manual",
      "use_bank": true, "slide": 14 }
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
    "show_when_stopped": false,
    "show_end_time": true,
    "show_bank": false
  },
  "bank": { "mode": "show", "min_share": 0.5 },
  "triggers": { "powerpoint": true, "on_show_end": "keep" },
  "hotkeys": {
    "toggle": "ctrl+alt+space",
    "stop": "ctrl+alt+s",
    "next": "ctrl+alt+right",
    "previous": "ctrl+alt+left",
    "reset": "ctrl+alt+r",
    "plus_minute": "ctrl+alt+up",
    "minus_minute": "ctrl+alt+down",
    "show_hide": "ctrl+alt+h",
    "click_through": "ctrl+alt+l",
    "use_bank": ""
  }
}
```

| Key | Meaning |
|-----|---------|
| `type` | `countdown` or `timer` (counts up; `stopwatch` is accepted too) |
| `duration` | countdown length, or the timer's target (`0:00` = open end) |
| `start` | `manual`, or `auto` = starts when the previous line ends |
| `color` | optional normal color of this line |
| `slide` | optional PowerPoint slide number that starts this line |
| `use_bank` | `true`: the line takes the whole time bank when it starts |
| `start_time`, `end_time` | optional planned start and end of the meeting, `HH:MM` |
| `bank.mode` | `show`, `shorten` or `next` (see Time bank) |
| `bank.min_share` | the smallest share of a line's plan the automatic modes may leave (0–1) |
| `triggers.on_show_end` | `keep`, `pause` or `stop` |
| `warn`, `critical` | optional per-line "time left" thresholds |
| `style` | `digits`, `ring` or `ring+digits` |
| `monitor` | `-1` = last screen (projector), `0` = primary, `1` = second, … |
| `anchor` | `top-left`, `top`, `top-right`, `left`, `center`, `right`, `bottom-left`, `bottom`, `bottom-right` |
| `margin_x`, `margin_y` | distance in pixels from that corner |
| `flash_seconds` | how long to flash after reaching zero (`0` = off) |
| `show_when_stopped` | keep showing the overlay while stopped |
| `show_end_time`, `show_bank` | info line on the overlay |

A bare JSON list of lines is accepted too. Examples are in [`examples/`](examples).

The last session is saved to `%APPDATA%\Slidewatch\session.json`. Slidewatch
used to be called Timekeeper, and its last session is carried over
automatically.

## Project layout

```
pyproject.toml, uv.lock project metadata and locked dependencies for uv
run.py                  entry point (also used by PyInstaller)
slidewatch/
  engine.py             timer logic (no GUI): commands, phases, auto-chaining, bank
  triggers.py           slide numbers / notes tags -> timer commands
  powerpoint.py         watches a running slideshow via COM (pywin32)
  model.py              agenda/display/hotkey data + JSON import/export
  overlay.py            transparent always-on-top overlay + shared renderer
  console.py            the control window
  winapi.py             Win32 via ctypes: hotkeys, click-through, monitors, DPI
  sound.py              beeps
  timefmt.py            (M)M:SS parsing and formatting
  screens.py            keeps windows on the screens that are connected
  assets/               app icon (.ico with 16-256 px, .png)
tools/make_icon.py      draws the icon (uv run --group dev python tools/make_icon.py)
tests/                  unit tests + a GUI smoke test (run on Windows in CI)
slidewatch.spec         PyInstaller recipe for the single-file exe
build.bat               one-click build
```

Run the tests with `uv run python -m unittest discover -s tests -t .`, and the
GUI smoke test with `uv run --group dev python tests/smoke_gui.py`.

### Adding other triggers

Everything that changes the timer goes through one method,
`Engine.command(name, *args)`, where `name` is one of `start`, `pause`, `toggle`,
`stop`, `next`, `previous`, `select` (with a line index), `reset`, `reset_all`,
`plus_minute`, `minus_minute`, `add_time` (with seconds) or `use_bank`.
Buttons, hotkeys and the PowerPoint triggers all use it, so another trigger
source only needs to call `app.do(...)` from the Tk thread.
