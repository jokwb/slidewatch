import unittest

from timekeeper.winapi import parse_hotkey, MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN
from timekeeper.overlay import anchor_position, anchor_from_position
from timekeeper.model import Display
from timekeeper.winapi import Monitor


class HotkeyParseTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_hotkey("ctrl+alt+space"), (MOD_CONTROL | MOD_ALT, 0x20))
        self.assertEqual(parse_hotkey("Ctrl + Shift + F5"), (MOD_CONTROL | MOD_SHIFT, 0x74))
        self.assertEqual(parse_hotkey("win+right"), (MOD_WIN, 0x27))
        self.assertEqual(parse_hotkey("alt+n"), (MOD_ALT, ord("N")))
        self.assertEqual(parse_hotkey("ctrl+alt+numpad5"), (MOD_CONTROL | MOD_ALT, 0x65))
        self.assertEqual(parse_hotkey("pagedown"), (0, 0x22))

    def test_errors(self):
        for bad in ("", "ctrl+alt", "ctrl+banana", "a+b"):
            with self.assertRaises(ValueError, msg=bad):
                parse_hotkey(bad)


class AnchorTests(unittest.TestCase):
    def test_roundtrip_all_anchors(self):
        mon = Monitor(1920, 0, 1280, 720)
        for anchor in ("top-left", "top", "top-right", "left", "center", "right",
                       "bottom-left", "bottom", "bottom-right"):
            d = Display(anchor=anchor, margin_x=30, margin_y=20)
            x, y = anchor_position(d, mon, 300, 120)
            self.assertTrue(mon.contains(x, y), anchor)
            a, mx, my = anchor_from_position(mon, x, y, 300, 120)
            self.assertEqual((a, mx, my), (anchor, 30, 20))


if __name__ == "__main__":
    unittest.main()
