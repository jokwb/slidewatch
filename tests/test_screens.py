import unittest

from slidewatch.screens import (parse_geometry, fit_window, title_bar_visible,
                                monitors_signature)
from slidewatch.winapi import Monitor
from slidewatch.overlay import anchor_position
from slidewatch.model import Display

LAPTOP = Monitor(0, 0, 1920, 1080, True, work=(0, 0, 1920, 1040))
OFFICE_LEFT = Monitor(-2560, 0, 2560, 1440, False, work=(-2560, 0, 2560, 1400))
BEAMER = Monitor(1920, 0, 1280, 720, False)
SMALL = Monitor(0, 0, 1366, 768, True, work=(0, 0, 1366, 728))


class GeometryTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_geometry("900x820+100+50"), (900, 820, 100, 50))
        self.assertEqual(parse_geometry("900x820+-1910+10"), (900, 820, -1910, 10))
        for bad in (None, "", "garbage", "900x820-10+0", "1x1+0+0"):
            self.assertIsNone(parse_geometry(bad), bad)

    def test_window_on_unplugged_monitor_comes_back(self):
        # saved while the office monitor left of the laptop was connected
        geo = "900x820+-1800+200"
        self.assertEqual(fit_window(geo, [LAPTOP, OFFICE_LEFT]), (900, 820, -1800, 200))
        w, h, x, y = fit_window(geo, [LAPTOP])
        self.assertTrue(LAPTOP.contains(x, y) and LAPTOP.contains(x + w - 1, y + h - 1))
        self.assertEqual((x, y), ((1920 - 900) // 2, (1040 - 820) // 2))

    def test_minimised_position_is_rejected(self):
        w, h, x, y = fit_window("160x28+-32000+-32000", [LAPTOP])
        self.assertTrue(LAPTOP.contains(x, y))
        self.assertGreaterEqual(w, 160)

    def test_shrinks_to_small_screen(self):
        self.assertEqual(fit_window("900x820+10+10", [SMALL]), (900, 728, 10, 0))

    def test_runtime_check_leaves_reachable_windows_alone(self):
        geo = "900x820+1500+300"          # hangs over the right edge, title reachable
        self.assertEqual(fit_window(geo, [LAPTOP], strict=False), (900, 820, 1500, 300))
        self.assertNotEqual(fit_window("900x820+5000+300", [LAPTOP], strict=False)[2:],
                            (5000, 300))

    def test_title_bar_must_be_reachable(self):
        self.assertFalse(title_bar_visible(100, -500, 900, [LAPTOP]))   # above the screen
        self.assertFalse(title_bar_visible(1900, 100, 900, [LAPTOP]))   # only 20 px visible
        self.assertTrue(title_bar_visible(1900, 100, 900, [LAPTOP, BEAMER]))

    def test_signature_changes_with_setup(self):
        self.assertNotEqual(monitors_signature([LAPTOP]), monitors_signature([LAPTOP, BEAMER]))


class OverlayClampTests(unittest.TestCase):
    def test_overlay_stays_on_a_smaller_screen(self):
        d = Display(anchor="center", margin_x=900, margin_y=500)  # saved on a 4K screen
        x, y = anchor_position(d, BEAMER, 300, 120)
        self.assertTrue(BEAMER.contains(x, y))
        self.assertTrue(BEAMER.contains(x + 299, y + 119))


if __name__ == "__main__":
    unittest.main()
