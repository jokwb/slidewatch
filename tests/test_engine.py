import unittest

from timekeeper.engine import Engine, NORMAL, WARN, CRITICAL, OVERTIME
from timekeeper.model import Config, Line, COUNTDOWN, TIMER, START_AUTO, START_MANUAL


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


def make(lines, **display):
    cfg = Config(lines=lines)
    for k, v in display.items():
        setattr(cfg.display, k, v)
    clock = FakeClock()
    eng = Engine(cfg, clock=clock)
    events = []
    eng.add_listener(lambda name, e: events.append(name) if name != "changed" else None)
    return eng, clock, events


class EngineTests(unittest.TestCase):
    def test_countdown_text_and_phases(self):
        eng, clock, events = make([Line("A", COUNTDOWN, 300)], warn_at=120, critical_at=30)
        s = eng.tick()
        self.assertEqual(s.text, "5:00")
        self.assertFalse(s.running)
        eng.command("start")
        clock.advance(0.4)
        self.assertEqual(eng.tick().text, "5:00")   # ceil: never shows early
        clock.advance(179.6)
        s = eng.tick()
        self.assertEqual((s.text, s.phase), ("2:00", WARN))
        clock.advance(90)
        s = eng.tick()
        self.assertEqual((s.text, s.phase), ("0:30", CRITICAL))
        clock.advance(30)
        s = eng.tick()
        self.assertEqual((s.text, s.phase), ("+0:00", OVERTIME))
        clock.advance(45.7)
        s = eng.tick()
        self.assertEqual(s.text, "+0:45")
        self.assertTrue(s.running)
        self.assertEqual(events, ["warn", "critical", "end"])

    def test_long_minutes_not_wrapped(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 90 * 60)])
        self.assertEqual(eng.tick().text, "90:00")

    def test_pause_resume(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 60)])
        eng.command("toggle")
        clock.advance(10)
        eng.command("toggle")
        clock.advance(100)
        self.assertEqual(eng.tick().text, "0:50")
        eng.command("toggle")
        clock.advance(5)
        self.assertEqual(eng.tick().text, "0:45")

    def test_auto_chain_carries_time(self):
        eng, clock, events = make([
            Line("A", COUNTDOWN, 60),
            Line("B", COUNTDOWN, 120, START_AUTO),
            Line("C", COUNTDOWN, 60, START_MANUAL),
        ])
        eng.command("start")
        clock.advance(65)
        s = eng.tick()
        self.assertEqual((s.index, s.text), (1, "1:55"))
        self.assertIn("advance", events)
        clock.advance(200)
        s = eng.tick()
        # C is manual: B goes into overtime
        self.assertEqual((s.index, s.text, s.phase), (1, "+1:25", OVERTIME))

    def test_auto_chain_skips_through_multiple(self):
        eng, clock, _ = make([
            Line("A", COUNTDOWN, 10),
            Line("B", COUNTDOWN, 10, START_AUTO),
            Line("C", COUNTDOWN, 10, START_AUTO),
        ])
        eng.command("start")
        clock.advance(25)
        s = eng.tick()
        self.assertEqual((s.index, s.text), (2, "0:05"))

    def test_next_keeps_running_state(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 60), Line("B", COUNTDOWN, 60)])
        eng.command("next")
        self.assertEqual((eng.index, eng.running), (1, False))
        eng.command("previous")
        eng.command("start")
        clock.advance(70)
        eng.command("next")
        s = eng.tick()
        self.assertEqual((s.index, s.running, s.text), (1, True, "1:00"))
        eng.command("next")  # last line: stays, keeps running
        self.assertEqual(eng.index, 1)

    def test_plus_minus_minute(self):
        eng, clock, events = make([Line("A", COUNTDOWN, 120)], warn_at=60, critical_at=10)
        eng.command("start")
        clock.advance(70)
        self.assertEqual(eng.tick().phase, WARN)
        eng.command("plus_minute")
        s = eng.tick()
        self.assertEqual((s.text, s.phase), ("1:50", NORMAL))
        clock.advance(55)
        self.assertEqual(eng.tick().phase, WARN)
        self.assertEqual(events.count("warn"), 2)   # warning fires again
        eng.command("minus_minute")
        eng.command("minus_minute")
        eng.command("minus_minute")
        self.assertEqual(eng.tick().phase, OVERTIME)

    def test_timer_without_target(self):
        eng, clock, events = make([Line("T", TIMER, 0)])
        eng.command("start")
        clock.advance(125.9)
        s = eng.tick()
        self.assertEqual((s.text, s.phase), ("2:05", NORMAL))
        self.assertFalse(s.has_end)
        eng.command("plus_minute")
        self.assertEqual(eng.tick().text, "3:05")
        self.assertEqual(events, [])

    def test_timer_with_target(self):
        eng, clock, events = make([Line("T", TIMER, 60)], warn_at=20, critical_at=5)
        eng.command("start")
        clock.advance(45)
        s = eng.tick()
        self.assertEqual((s.text, s.phase), ("0:45", WARN))
        clock.advance(11)
        self.assertEqual(eng.tick().phase, CRITICAL)
        clock.advance(9)
        s = eng.tick()
        self.assertEqual((s.text, s.phase), ("1:05", OVERTIME))
        self.assertEqual(events, ["warn", "critical", "end"])

    def test_global_thresholds_capped_for_short_lines(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 120)], warn_at=120, critical_at=30)
        eng.command("start")
        self.assertEqual(eng.tick().phase, NORMAL)
        clock.advance(59)
        self.assertEqual(eng.tick().phase, NORMAL)
        clock.advance(2)
        self.assertEqual(eng.tick().phase, WARN)      # at half time
        clock.advance(30)
        self.assertEqual(eng.tick().phase, CRITICAL)  # last quarter

    def test_per_line_thresholds(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 600, warn=300, critical=60)])
        eng.command("start")
        clock.advance(301)
        self.assertEqual(eng.tick().phase, WARN)

    def test_lines_changed_tracks_current_line(self):
        a, b, c = Line("A"), Line("B"), Line("C")
        eng, clock, _ = make([a, b, c])
        eng.select(1, run=True)
        clock.advance(10)
        eng.lines.insert(0, Line("New"))
        eng.lines_changed()
        self.assertEqual(eng.index, 2)
        self.assertTrue(eng.running)
        eng.lines.remove(b)
        eng.lines_changed()
        self.assertFalse(eng.running)

    def test_agenda_left(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 60), Line("B", COUNTDOWN, 120),
                              Line("T", TIMER, 0)])
        eng.command("start")
        clock.advance(20)
        self.assertAlmostEqual(eng.tick().agenda_left, 160)

    def test_empty_agenda(self):
        eng, clock, _ = make([])
        for cmd in ("start", "toggle", "next", "previous", "reset", "plus_minute"):
            eng.command(cmd)
        self.assertEqual(eng.tick().text, "--:--")

    def test_unknown_command(self):
        eng, _, _ = make([])
        with self.assertRaises(ValueError):
            eng.command("explode")


if __name__ == "__main__":
    unittest.main()
