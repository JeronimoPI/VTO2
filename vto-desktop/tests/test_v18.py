"""Measuring line (1 px, parallel to the null line), next athlete -> live, live = zoom reset."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from vto.config import Config  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402
from vto.ui.video_view import VideoView  # noqa: E402

GREEN = (0x00, 0xE0, 0xA4)
PTS = {1: (300, 50), 2: (300, 550), 3: (400, 50), 4: (400, 550)}   # vertical null line at x=300


def _rgb(img, x, y):
    c = img.pixelColor(x, y)
    return c.red(), c.green(), c.blue()


def _green(px):
    return px[1] > 150 and px[0] < 90


class TestMeasureLine(unittest.TestCase):
    def test_one_pixel_line_parallel_to_null_line(self):
        v = VideoView()
        v.set_line_styles({}, {"antialias": False})          # exact pixels: hard 1 px line
        v.resize(800, 600)
        v.set_frame(np.full((600, 800, 3), 40, np.uint8))
        ref = v.reference()
        for i, p in PTS.items():
            ref.set_point(i, p)
        v.set_reference(ref)
        v.set_measure_point((500, 300))
        img = v.snapshot_full()
        self.assertIsNotNone(v._measure_cm)
        for y in (10, 150, 450, 590):                       # whole height, same x: parallel to null line
            self.assertTrue(any(_green(_rgb(img, x, y)) for x in (499, 500, 501)), y)
        for y in (150, 450):                                # exactly 1 px wide
            self.assertEqual(sum(_green(_rgb(img, x, y)) for x in range(494, 507)), 1, y)
        self.assertFalse(_green(_rgb(img, 497, 297)))       # no dot around the point any more


class TestBackToLive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        cfg = Config(os.path.join(self.tmp.name, "s.json"))
        cfg.set("updates", {"check_on_start": False})
        cfg.set("atletieknu", {"enabled": True, "competition": {"name": "M"}, "discipline": {"name": "Ver"},
                               "group": {"name": "G"},
                               "athletes": [{"name": "An", "bib": "1"}, {"name": "Bo", "bib": "2"}]})
        self.win = MainWindow(cfg)
        self.win._ndi_started = True
        self.win._on_live_frame(np.zeros((720, 1280, 3), np.uint8))

    def tearDown(self):
        self.win.results.close()
        self.win.close()
        self.tmp.cleanup()

    def _review_zoomed(self):
        self.win.mode_btn.setChecked(True)
        self.win.video._zoom = 3.0
        self.win.video._view_cx = 100.0
        self.assertTrue(self.win._review_mode)

    def _assert_live_full(self):
        self.assertFalse(self.win._review_mode)
        self.assertEqual(self.win.video._zoom, 1.0)
        self.assertIsNone(self.win.video._view_cx)

    def test_next_athlete_goes_live_with_full_picture(self):
        self._review_zoomed()
        self.win._next_athlete()
        self._assert_live_full()
        self.assertEqual(self.win._cursor()[0], 1)

    def test_back_to_live_button_resets_zoom(self):
        self._review_zoomed()
        self.win.mode_btn.setChecked(False)          # 'Back to Live'
        self._assert_live_full()


if __name__ == "__main__":
    unittest.main()
