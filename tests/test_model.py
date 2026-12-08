import json
import os
import tempfile
import unittest

from timekeeper.model import (Config, Line, Display, default_config, load_config,
                              save_config, TIMER, START_AUTO)
from timekeeper.timefmt import parse_duration, format_mmss


class TimeFormatTests(unittest.TestCase):
    def test_parse(self):
        cases = {"5:00": 300, "05:30": 330, "90:00": 5400, "1:02:03": 3723,
                 "5": 300, "1.5": 90, "90s": 90, "1m30s": 90, "2 min": 120,
                 "1h": 3600, 45: 45, 12.6: 13}
        for text, expected in cases.items():
            self.assertEqual(parse_duration(text), expected, text)

    def test_parse_errors(self):
        for bad in ("", "abc", "1:75", "-5", None, "5x", True):
            with self.assertRaises(ValueError, msg=bad):
                parse_duration(bad)

    def test_format(self):
        self.assertEqual(format_mmss(0), "0:00")
        self.assertEqual(format_mmss(65), "1:05")
        self.assertEqual(format_mmss(600), "10:00")
        self.assertEqual(format_mmss(6000), "100:00")


class ModelTests(unittest.TestCase):
    def test_roundtrip(self):
        cfg = default_config()
        cfg.lines[0].color = "#00FF00"
        cfg.lines[1].warn = 90
        cfg.lines[3].use_bank = True
        cfg.display.style = "ring+digits"
        cfg.display.warn_at = 150
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a.json")
            save_config(cfg, path)
            loaded = load_config(path)
        self.assertEqual(loaded.to_json(), cfg.to_json())
        self.assertEqual(loaded.lines[0].color, "#00FF00")
        self.assertEqual(loaded.display.warn_at, 150)
        self.assertTrue(loaded.lines[3].use_bank)
        self.assertFalse(loaded.lines[2].use_bank)

    def test_lenient_import(self):
        cfg = Config.from_json([
            {"label": "Intro", "duration": 90},
            {"label": "Talk", "type": "stopwatch", "auto": True},
            {"label": "Break", "duration": "10", "start": True, "color": "#f80"},
        ])
        self.assertEqual(cfg.lines[0].duration, 90)
        self.assertEqual((cfg.lines[1].kind, cfg.lines[1].duration), (TIMER, 0))
        self.assertEqual(cfg.lines[1].start, START_AUTO)
        self.assertEqual(cfg.lines[2].duration, 600)
        self.assertEqual(cfg.lines[2].color, "#FF8800")

    def test_bad_import(self):
        for bad in ({"lines": [{"type": "nope"}]}, {"lines": "x"}, 42,
                    {"lines": [{"color": "red"}]}):
            with self.assertRaises(ValueError):
                Config.from_json(bad)

    def test_display_clamps_and_ignores_unknown(self):
        d = Display.from_json({"font_size": 5, "anchor": "nowhere",
                               "opacity": 7, "whatever": 1})
        self.assertEqual((d.font_size, d.anchor, d.opacity), (12, "top-right", 1.0))

    def test_examples_load(self):
        folder = os.path.join(os.path.dirname(__file__), "..", "examples")
        for name in os.listdir(folder):
            if name.endswith(".json"):
                cfg = load_config(os.path.join(folder, name))
                self.assertTrue(cfg.lines, name)
                json.dumps(cfg.to_json())


if __name__ == "__main__":
    unittest.main()
