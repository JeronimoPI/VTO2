"""Magnifier while setting reference points / moving the recording frame; foldable Overlay menu."""
import os
import sys
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from vto.config import Config  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402
from vto.ui.video_view import MODE_SET_REF, VideoView  # noqa: E402


def _spin(ms=400):
    t0 = time.time()
    while time.time() - t0 < ms / 1000:
        app.processEvents()
        time.sleep(0.01)


def _view():
    v = VideoView()
    v.resize(800, 600)
    v.set_frame(np.full((600, 800, 3), 40, np.uint8))
    v.grab()
    return v


class TestMagnifierPlacing(unittest.TestCase):
    def test_label_names_next_reference_point(self):
        v = _view()
        v.begin_set_reference()
        self.assertEqual(v._mode, MODE_SET_REF)
        self.assertEqual(v._mag_label(4), "4\u00d7  \u00b7  punt 1")
        v._reference.set_point(1, (100, 100))
        self.assertEqual(v._mag_label(4), "4\u00d7  \u00b7  punt 2")
        v._mag_pos = QPointF(300, 300)
        self.assertIsNotNone(v._mag_centre())                           # lens shown while placing

    def test_lens_follows_frame_edge_moved_with_keys(self):
        v = _view()
        v.set_roi((100, 100, 400, 300))
        v.set_roi_edit(True)
        v.select_roi_edge("right")
        v._mag_pos = QPointF(10, 10)
        self.assertTrue(v.nudge_roi(True, 1))
        self.assertEqual(v._roi, (100, 100, 401, 300))
        self.assertEqual(v._mag_src, (501, 250.0))                       # middle of the moved edge
        self.assertEqual(v._mag_centre(), v._src_to_widget((501, 250.0)))
        self.assertIn("kader", v._mag_label(4))
        v.select_roi_edge("top")
        v.nudge_roi(False, -10)
        self.assertEqual(v._mag_src, (300.5, 90))
        v.mouseMoveEvent(type("E", (), {"position": lambda self: QPointF(50, 50),
                                         "buttons": lambda self: 0, "modifiers": lambda self: 0})())
        self.assertEqual(v._mag_centre(), QPointF(50, 50))               # mouse moves: back to the cursor

    def test_frame_drawn_in_lens(self):
        v = _view()
        v.set_roi((300, 0, 200, 600))
        v.set_roi_edit(True)
        v.show()
        v.grab()
        v._mag_pos = v._src_to_widget((300, 300))                        # on the left frame edge
        with_frame = v.grab().toImage()
        v.set_roi(None)
        without = v.grab().toImage()
        lens = v._mag_lens(v._mag_centre())
        c = lens.center()
        diff = sum(with_frame.pixelColor(int(c.x()) + dx, int(c.y())) != without.pixelColor(int(c.x()) + dx, int(c.y()))
                   for dx in range(-60, 60))
        self.assertGreater(diff, 0)


class TestOverlayTab(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "s.json")
        cfg = Config(self.path)
        cfg.set("updates", {"check_on_start": False})
        self.cfg = cfg
        self.wins = [self._win(cfg)]

    def _win(self, cfg):
        w = MainWindow(cfg)
        w._ndi_started = True
        w.resize(1500, 950)
        w.show()
        w._on_live_frame(np.zeros((720, 1280, 3), np.uint8))
        w._clip_frames = [np.zeros((720, 1280, 3), np.uint8)] * 5
        w._clip_fps = 100.0
        w.mode_btn.setEnabled(True)
        return w

    def tearDown(self):
        for w in self.wins:
            w.results.close()
            w.close()
        self.tmp.cleanup()

    def test_fold_and_unfold(self):
        w = self.wins[0]
        w.mode_btn.setChecked(True)
        _spin(100)
        self.assertTrue(w.overlay_menu.isVisible())
        self.assertFalse(w.overlay_tab.isVisible())
        w.ov_fold_btn.click()
        self.assertFalse(w.overlay_menu.isVisible())
        self.assertTrue(w.overlay_tab.isVisible())
        self.assertLessEqual(w.overlay_tab.width(), 24)
        self.assertEqual(w.video._mag_keepout.width(), w.overlay_tab.width())   # lens only avoids the tab
        self.assertTrue(self.cfg.get("overlay_menu_folded"))
        w.mode_btn.setChecked(False)                                     # Live: neither
        _spin(100)
        self.assertFalse(w.overlay_menu.isVisible() or w.overlay_tab.isVisible())
        w.mode_btn.setChecked(True)                                      # stays folded
        _spin(100)
        self.assertTrue(w.overlay_tab.isVisible())
        w.overlay_tab.click()
        self.assertTrue(w.overlay_menu.isVisible())
        self.assertFalse(w.overlay_tab.isVisible())
        self.assertFalse(self.cfg.get("overlay_menu_folded"))

    def test_folded_remembered_after_restart(self):
        w = self.wins[0]
        w.mode_btn.setChecked(True)
        w._fold_overlay_menu(True)
        w2 = self._win(Config(self.path))
        self.wins.append(w2)
        w2.mode_btn.setChecked(True)
        _spin(100)
        self.assertTrue(w2.overlay_tab.isVisible())
        self.assertFalse(w2.overlay_menu.isVisible())


if __name__ == "__main__":
    unittest.main()
