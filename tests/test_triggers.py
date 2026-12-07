import unittest

from timekeeper.engine import Engine
from timekeeper.model import Config, Line, COUNTDOWN, BANK_SHOW
from timekeeper.triggers import SlideRouter, parse_notes
from tests.test_engine import FakeClock


def setup(*lines):
    cfg = Config(lines=list(lines))
    cfg.bank.mode = BANK_SHOW
    clock = FakeClock()
    eng = Engine(cfg, clock=clock)
    return eng, clock, SlideRouter(eng)


class NotesTests(unittest.TestCase):
    def test_parse(self):
        text = "Intro words\n[timer: next] more [Timer:Q&A]\n[timer]\n[ timer : line 3 ]"
        self.assertEqual(parse_notes(text), ["next", "Q&A", "line 3"])
        self.assertEqual(parse_notes(""), [])
        self.assertEqual(parse_notes(None), [])


class RouterTests(unittest.TestCase):
    def test_slide_numbers_start_lines_forward_only(self):
        eng, clock, r = setup(Line("Intro", slide=1), Line("Talk", slide=4),
                              Line("Q&A", slide=9))
        r.on_slide(1)
        self.assertEqual((eng.index, eng.running, eng.active), (0, True, True))
        r.on_slide(2)
        r.on_slide(3)
        self.assertEqual(eng.index, 0)
        clock.advance(30)
        r.on_slide(4)
        self.assertEqual((eng.index, eng.running), (1, True))
        r.on_slide(1)                       # going back does not restart Intro
        self.assertEqual(eng.index, 1)
        clock.advance(10)
        r.on_slide(4)                       # back on the line's own slide: keeps running
        self.assertAlmostEqual(eng.elapsed, 10)

    def test_same_slide_reported_twice_is_ignored(self):
        eng, clock, r = setup(Line("A", slide=2), Line("B"))
        r.on_slide(2)
        eng.command("pause")
        self.assertEqual(r.on_slide(2), [])
        self.assertFalse(eng.running)

    def test_stopped_agenda_may_jump_back(self):
        eng, clock, r = setup(Line("A", slide=1), Line("B", slide=5))
        eng.select(1)
        r.on_slide(1)                       # nothing active yet: allowed
        self.assertEqual((eng.index, eng.running), (0, True))

    def test_notes_tags(self):
        eng, clock, r = setup(Line("Intro"), Line("Demo"), Line("Q&A"))
        r.on_slide(1, "[timer: start]")
        self.assertTrue(eng.running)
        r.on_slide(2, "[timer: next]")
        self.assertEqual(eng.index, 1)
        r.on_slide(3, "[timer: q&a]")
        self.assertEqual(eng.index, 2)
        r.on_slide(4, "[timer: pause]")
        self.assertFalse(eng.running)
        r.on_slide(5, "[timer: line 1]")    # backwards while active: ignored
        self.assertEqual(eng.index, 2)
        r.on_slide(6, "[timer: stop]")
        self.assertFalse(eng.active)

    def test_show_end(self):
        eng, clock, r = setup(Line("A", slide=1))
        r.on_slide(1)
        r.on_show_end("keep")
        self.assertTrue(eng.running)
        r.on_show_end("pause")
        self.assertFalse(eng.running)
        r.on_show_end("stop")
        self.assertFalse(eng.active)
        self.assertEqual(r.on_slide(1), ["start 1"])   # a new show triggers again


if __name__ == "__main__":
    unittest.main()
