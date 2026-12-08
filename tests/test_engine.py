import unittest

from slidewatch.engine import Engine, NORMAL, WARN, CRITICAL, OVERTIME
from slidewatch.model import (Config, Line, COUNTDOWN, TIMER, START_AUTO, START_MANUAL,
                              BANK_SHOW, BANK_NEXT, BANK_SHORTEN)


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
    eng.add_listener(lambda name, e: events.append(name)
                     if name not in ("changed", "agenda_start") else None)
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
        eng.config.bank.mode = BANK_SHOW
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


class StopTests(unittest.TestCase):
    def test_stop_makes_inactive(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 60)])
        self.assertFalse(eng.tick().active)          # nothing shown at launch
        eng.command("start")
        clock.advance(10)
        self.assertTrue(eng.tick().active)
        eng.command("pause")
        self.assertTrue(eng.tick().active)           # paused stays visible
        eng.command("stop")
        s = eng.tick()
        self.assertEqual((s.active, s.running, s.text), (False, False, "1:00"))
        eng.command("toggle")
        self.assertTrue(eng.tick().active)


class BankTests(unittest.TestCase):
    def run_line(self, eng, clock, seconds):
        eng.command("start")
        clock.advance(seconds)
        eng.tick()
        eng.command("next")

    def test_show_mode_is_default_and_only_reports(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 60), Line("B", COUNTDOWN, 120)])
        self.assertEqual(eng.config.bank.mode, BANK_SHOW)
        eng.command("start")
        clock.advance(75)
        self.assertAlmostEqual(eng.tick().bank, -15)  # live overtime counts at once
        eng.command("next")
        s = eng.tick()
        self.assertEqual((s.length, s.text), (120, "2:00"))
        self.assertAlmostEqual(s.bank, -15)

    def test_shorten_spreads_deficit(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 60), Line("B", COUNTDOWN, 120),
                              Line("C", COUNTDOWN, 240), Line("T", TIMER, 0)])
        eng.config.bank.mode = BANK_SHORTEN
        self.run_line(eng, clock, 90)                # 30 s over
        s = eng.tick()
        self.assertEqual((s.index, s.length), (1, 110))   # 30 * 120/360
        self.assertAlmostEqual(s.bank, -20)
        clock.advance(110)                           # B exactly on its new time
        eng.tick()
        eng.command("next")
        s = eng.tick()
        self.assertEqual((s.index, s.length), (2, 220))
        self.assertAlmostEqual(s.bank, 0)            # meeting is back on plan

    def test_shorten_respects_minimum_share(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 60), Line("B", COUNTDOWN, 100)])
        eng.config.bank.mode = BANK_SHORTEN
        self.run_line(eng, clock, 600)
        s = eng.tick()
        self.assertEqual(s.length, 50)

    def test_next_mode_takes_from_next_line(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 60), Line("B", COUNTDOWN, 120),
                              Line("C", COUNTDOWN, 240)])
        eng.config.bank.mode = BANK_NEXT
        self.run_line(eng, clock, 90)
        self.assertEqual(eng.tick().length, 90)

    def test_savings_are_kept_and_can_be_given(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 60), Line("B", COUNTDOWN, 120)])
        self.run_line(eng, clock, 40)
        s = eng.tick()
        self.assertEqual(s.length, 120)              # savings never extend by themselves
        self.assertAlmostEqual(s.bank, 20)
        eng.command("use_bank")
        s = eng.tick()
        self.assertEqual((s.length, s.text), (140, "2:20"))
        self.assertAlmostEqual(s.bank, 0)

    def test_auto_advance_records_planned_length(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 10), Line("B", COUNTDOWN, 10, START_AUTO)])
        eng.command("start")
        clock.advance(13)
        s = eng.tick()
        self.assertEqual((s.index, s.length), (1, 10))
        self.assertAlmostEqual(s.bank, 0)

    def test_late_start_makes_bank_negative(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 60), Line("B", COUNTDOWN, 120)])
        starts = []

        def on_event(name, e):
            if name == "agenda_start":
                starts.append(e.index)
                e.start_offset = -240          # the console: started 4 min late
        eng.add_listener(on_event)
        eng.command("start")
        self.assertAlmostEqual(eng.tick().bank, -240)
        eng.command("pause")
        eng.command("start")
        self.assertEqual(starts, [0])           # only the first start counts
        eng.config.bank.mode = BANK_SHORTEN
        self.run_line(eng, clock, 60)
        s = eng.tick()
        self.assertEqual(s.length, 60)          # late start is absorbed too (min 50%)
        eng.command("reset_all")
        self.assertAlmostEqual(eng.tick().bank, 0)

    def test_use_bank_line_takes_savings(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 600), Line("B", COUNTDOWN, 300),
                              Line("Discussion", COUNTDOWN, 600, use_bank=True)])
        self.run_line(eng, clock, 480)               # 2:00 saved
        self.assertEqual(eng.tick().length, 300)     # normal lines stay as planned
        self.run_line(eng, clock, 270)               # another 0:30 saved
        s = eng.tick()
        self.assertEqual((s.index, s.length, s.text), (2, 750, "12:30"))
        self.assertAlmostEqual(s.bank, 0)            # the bank went into the line

    def test_use_bank_line_absorbs_deficit_down_to_minimum(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 300),
                              Line("Discussion", COUNTDOWN, 600, use_bank=True)])
        self.run_line(eng, clock, 422)               # 2:02 over -> cut 2:00 (5 s steps)
        self.assertEqual(eng.tick().length, 480)
        eng.command("reset_all")
        self.run_line(eng, clock, 1200)              # 15 min over -> at most 50 %
        self.assertEqual(eng.tick().length, 300)

    def test_reset_all_clears_bank(self):
        eng, clock, _ = make([Line("A", COUNTDOWN, 60), Line("B", COUNTDOWN, 120)])
        self.run_line(eng, clock, 90)
        eng.command("reset_all")
        s = eng.tick()
        self.assertEqual((s.index, s.bank, s.active), (0, 0, False))


if __name__ == "__main__":
    unittest.main()
