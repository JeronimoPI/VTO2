"""QA (iteration 15): snapshot_full with live ROI crop; _auto_stepped reset on new start list."""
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
from vto.core.reference import Reference  # noqa: E402
from vto.core.results import VALID  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402
from vto.ui.video_view import VideoView  # noqa: E402

A1 = [{"name": "An", "bib": "1"}, {"name": "Bo", "bib": "2"}, {"name": "Cas", "bib": "3"}]
A2 = [{"name": "Dirk", "bib": "4"}, {"name": "Eva", "bib": "5"}, {"name": "Fien", "bib": "6"}]
ROI = (300, 100, 200, 300)


def _frame():
    f = np.zeros((600, 800, 3), np.uint8)
    f[:, :, 2] = (np.arange(800) * 255 // 800).astype(np.uint8)[None, :]   # red ramp
    f[:, :, 1] = (np.arange(600) * 255 // 600).astype(np.uint8)[:, None]   # green ramp
    return f


def _view(roi=ROI):
    v = VideoView()
    v.resize(800, 600)
    v.set_frame(_frame())
    v.grab()
    if roi:
        v.set_roi(roi)
        v.grab()
    return v


# ---- (a) snapshot_full with live ROI -------------------------------------------------------
class TestSnapshotFullQA(unittest.TestCase):
    def test_full_frame_pixels_equal_source(self):
        v = _view()
        f = _frame()
        img = v.snapshot_full()
        self.assertEqual((img.width(), img.height()), (800, 600))
        for x, y in ((10, 10), (50, 300), (310, 150), (450, 380), (700, 550), (790, 590), (400, 50)):
            c = img.pixelColor(x, y)
            self.assertLess(abs(c.red() - int(f[y, x, 2])), 4, (x, y))
            self.assertLess(abs(c.green() - int(f[y, x, 1])), 4, (x, y))
            self.assertLess(abs(c.blue() - int(f[y, x, 0])), 4, (x, y))

    def test_no_darkened_outside_and_flags_reset(self):
        v = _view()
        img = v.snapshot_full()
        f = _frame()
        self.assertEqual(img.pixelColor(700, 50).red(), int(f[50, 700, 2]))   # outside ROI, not shaded
        self.assertFalse(v._no_crop)
        self.assertEqual(v._view_crop(), ROI)

    def test_lines_and_measurement_drawn_full_frame(self):
        v = _view()
        ref = Reference()
        ref.set_point(1, (600, 20))
        ref.set_point(2, (600, 580))
        ref.set_point(3, (640, 20))
        ref.set_point(4, (640, 580))
        v.set_reference(ref)
        v.set_measure_point((620, 300))
        v.grab()
        self.assertIsNotNone(v._measure_cm)
        img = v.snapshot_full()
        f = _frame()

        def diff(x, y):
            c = img.pixelColor(x, y)
            return abs(c.red() - int(f[y, x, 2])) + abs(c.green() - int(f[y, x, 1])) + abs(c.blue() - int(f[y, x, 0]))
        # null line at x=600 is outside the ROI (x 300..500) but must be in the full photo
        self.assertTrue(any(diff(x, 500) > 30 for x in range(597, 604)), "null line missing")
        self.assertTrue(any(diff(x, 300) > 30 for x in range(617, 624)), "measure line missing")
        self.assertLess(diff(100, 300), 4)

    def test_live_view_recropped_after_snapshot(self):
        v = _view()
        before = (v._base_scale, v._view_cx, v._view_cy)
        before_img = v.grab().toImage()
        v.snapshot_full()
        v.grab()
        after = (v._base_scale, v._view_cx, v._view_cy)
        self.assertEqual(before, after)
        self.assertEqual((v._w, v._h), (800, 600))
        self.assertEqual(v._last_crop, ROI)
        after_img = v.grab().toImage()
        for x, y in ((20, 300), (400, 300), (780, 300)):
            self.assertEqual(before_img.pixelColor(x, y), after_img.pixelColor(x, y))

    def test_snapshot_view_shows_roi(self):
        v = _view()
        img = v.snapshot_view()
        f = _frame()
        # widget centre shows ROI centre (400,250)
        c = img.pixelColor(400, 300)
        self.assertLess(abs(c.red() - int(f[250, 400, 2])), 6)
        self.assertLess(abs(c.green() - int(f[250, 400, 1])), 6)
        # far left of the widget is outside the crop: nothing (black), not the source x=10
        self.assertEqual(img.pixelColor(5, 300).red(), 0)

    def test_snapshot_restores_zoom(self):
        v = _view()
        v._zoom = 2.0
        v.grab()
        v.snapshot_full()
        v.grab()
        self.assertEqual(v._zoom, 2.0)
        self.assertEqual(v._view_crop(), ROI)

    def test_pan_kept_after_snapshot_without_roi(self):
        """No ROI, zoomed and panned: a full photo should not move the live view."""
        v = _view(roi=None)
        v._zoom = 3.0
        v._view_cx, v._view_cy = 200.0, 150.0
        v.grab()
        pan = (v._view_cx, v._view_cy)
        v.snapshot_full()
        v.grab()
        self.assertEqual((v._view_cx, v._view_cy), pan)

    def test_flag_reset_on_paint_error(self):
        v = _view()
        orig = v._paint_lines

        def boom(*a):
            raise RuntimeError("x")
        v._paint_lines = boom
        with self.assertRaises(RuntimeError):
            v.snapshot_full()
        v._paint_lines = orig
        self.assertFalse(v._no_crop)


# ---- (b) _auto_stepped reset on new start list --------------------------------------------
class TestAutoSteppedReset(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Config(os.path.join(self.tmp.name, "s.json"))
        self.cfg.set("updates", {"check_on_start": False})
        self.cfg.set("atletieknu", self.section(A1))
        self.w = MainWindow(self.cfg)
        self.w._ndi_started = True
        self.n = 0

    def tearDown(self):
        self.w.results.close()
        self.w.close()
        self.tmp.cleanup()

    def section(self, athletes, group="G"):
        return {"enabled": True, "competition": {"name": "M"}, "discipline": {"name": "Ver"},
                "group": {"name": group}, "athletes": athletes}

    def jump(self):
        w = self.w
        self.n += 1
        jid = w.results.add_jump(os.path.join(self.tmp.name, f"j{self.n}.mp4"), w._current_athlete(),
                                 w._competition_context())
        w._last_recorded_id = jid
        w._current_jump_id = jid
        w._auto_stepped = False
        return jid

    def cur(self):
        w = self.w
        return w._athlete_key(w._start_list()[w._cursor()[0]])

    def test_new_group_first_next_steps(self):
        w = self.w
        self.jump()
        w._set_verdict(VALID)
        self.assertTrue(w._auto_stepped)
        w._on_athletes_loaded(self.section(A2, "G2"))
        self.assertFalse(w._auto_stepped)
        first = self.cur()
        self.assertIn("Dirk", first)
        w._next_athlete()
        self.assertIn("Eva", self.cur())

    def test_via_signal(self):
        w = self.w
        self.jump()
        w._set_verdict(VALID)
        w.competition.athletes_loaded.emit(self.section(A2, "G2"))
        self.assertFalse(w._auto_stepped)

    def test_overrule_still_works(self):
        w = self.w
        jid = self.jump()
        w.results.set_measurement(jid, -2.0, True)
        w._set_verdict(VALID)
        self.assertIn("Bo", self.cur())
        w.next_athlete_btn.click()
        self.assertIn("Bo", self.cur())
        w.next_athlete_btn.click()
        self.assertIn("Cas", self.cur())

    def test_reload_same_list_resets(self):
        w = self.w
        self.jump()
        w._set_verdict(VALID)
        w._on_athletes_loaded(self.section(A1))
        self.assertFalse(w._auto_stepped)


if __name__ == "__main__":
    unittest.main()
