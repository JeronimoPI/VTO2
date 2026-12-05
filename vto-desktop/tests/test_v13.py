"""0.3.6: compare original/in-between, speed test + advice, slow-motion export."""
import os
import tempfile
import time
import unittest
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from vto.video import interp, slowmo  # noqa: E402
from vto.video.interp import Timeline  # noqa: E402
from tests.test_v12 import TestWindow as _Base, app, scene  # noqa: E402


def frame_count(path):
    import cv2

    cap = cv2.VideoCapture(path)
    n = 0
    while cap.read()[0]:
        n += 1
    fps = cap.get(cv2.CAP_PROP_FPS)
    cap.release()
    return n, fps


class TestAdvice(unittest.TestCase):
    def test_fast_rife_gets_highest_factor(self):
        a = interp.recommend({"flow": 0.2, "rife": 0.01}, 120, 0.5)
        self.assertEqual((a["method"], a["factor"]), ("rife", 8))     # 120*7*0.01 = 8.4 s
        self.assertIn("AI (RIFE)", a["text"])

    def test_slow_flow_falls_back_to_2x_with_preparation(self):
        a = interp.recommend({"flow": 0.3, "rife": None}, 120, 0.5)
        self.assertEqual((a["method"], a["factor"]), ("flow", 2))
        self.assertIn("Fragment voorbereiden", a["text"])
        self.assertIn("AI (RIFE): niet beschikbaar", a["rows"])

    def test_fps_matters(self):
        self.assertEqual(interp.recommend({"flow": 0.05}, 30, 0.5)["factor"], 8)    # 30*7*.05 = 10.5 s
        self.assertEqual(interp.recommend({"flow": 0.05}, 120, 0.5)["factor"], 4)   # 120*3*.05 = 18 s

    def test_nothing_available(self):
        a = interp.recommend({"flow": None, "rife": None}, 120)
        self.assertIsNone(a["method"])

    def test_benchmark_measures_flow(self):
        r = interp.benchmark(size=(320, 180), runs=1)
        self.assertGreater(r["flow"], 0)
        self.assertIn("rife", r)


class TestSlowmoExport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.frames = [scene(40 + 10 * i) for i in range(6)]
        self.tl = Timeline(6, 120.0, 4)

    def tearDown(self):
        self.tmp.cleanup()

    def fn(self, v):
        i, sub = self.tl.split(v)
        return self.frames[i] if sub == 0 else interp.flow_interpolate(self.frames[i], self.frames[i + 1],
                                                                       sub / 4)

    def test_writes_all_virtual_frames_with_label(self):
        seen = []
        out = slowmo.export_slowmo(self.fn, self.tl, os.path.join(self.tmp.name, "s.mp4"), 0, self.tl.count - 1,
                                   30.0, progress=lambda n, t: seen.append((n, t)))
        n, fps = frame_count(out)
        self.assertEqual(n, 21)
        self.assertAlmostEqual(fps, 30.0, delta=0.5)
        self.assertEqual(seen[-1], (21, 21))
        self.assertEqual(slowmo.slowdown(self.tl, 30), 16)

    def test_label_marks_estimated_orange_and_original_green(self):
        est = slowmo.label_frame(self.frames[0], self.tl, 1)
        org = slowmo.label_frame(self.frames[0], self.tl, 4)
        self.assertEqual(tuple(est[5, 5]), (0, 140, 255))
        self.assertEqual(tuple(org[5, 5]), (70, 160, 30))
        self.assertTrue(np.array_equal(self.frames[0][15, 15], np.array([90, 90, 90], np.uint8)))  # source untouched

    def test_small_frame_label_wraps_instead_of_cut(self):
        small = slowmo.label_frame(scene(40, 320, 180), self.tl, 1)
        self.assertEqual(tuple(small[4, 4]), (0, 140, 255))          # tag at the top-left
        self.assertLess(int(small[20, 4].max()), 40)                 # info bar on the second line

    def test_never_overwrites_clip_or_other_existing_file(self):
        clip = os.path.join(self.tmp.name, "clip.mp4")
        with open(clip, "wb") as fh:
            fh.write(b"ORIGINAL")
        with self.assertRaises(ValueError):
            slowmo.export_slowmo(self.fn, self.tl, clip, 0, 4, protect=(clip,))
        out = slowmo.export_slowmo(self.fn, self.tl, os.path.join(self.tmp.name, "clip.avi"), 0, 4)
        self.assertTrue(out.endswith("clip.avi"))                     # keeps the chosen extension
        with open(clip, "rb") as fh:
            self.assertEqual(fh.read(), b"ORIGINAL")

    def test_cancel_removes_file(self):
        path = os.path.join(self.tmp.name, "c.mp4")
        with self.assertRaises(slowmo.ExportCancelled):
            slowmo.export_slowmo(self.fn, self.tl, path, 0, 20, cancelled=lambda: True)
        self.assertFalse(os.path.exists(path))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "c.avi")))


class TestCompareAndExportUI(_Base):
    def test_compare_only_on_inbetween(self):
        w = self.win
        self.load()
        w.review.compare_combo.setCurrentIndex(w.review.compare_combo.findData("side"))
        self.assertIsNone(w.video.compare_mode())                   # on an original frame
        w._step_clip(1)
        self.wait_frame(1)                                          # off while still computing
        self.assertEqual(w.video.compare_mode(), "side")
        self.assertIs(w.video._compare[1], w._clip_frames[1])       # nearest original (0.5 rounds up)
        self.assertEqual(w.video._compare[3], "ORIGINEEL #2")
        w.review.compare_combo.setCurrentIndex(w.review.compare_combo.findData("slider"))
        self.assertTrue(w.review.compare_split.isVisibleTo(w.review))
        w.review.compare_split.setValue(30)
        self.assertEqual((w.video.compare_mode(), w.video._compare[2]), ("slider", 0.3))
        w._step_clip(1)
        self.assertIsNone(w.video.compare_mode())

    def test_paint_side_and_slider_snapshots_clean(self):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QMouseEvent

        from vto.ui.video_view import VideoView

        v = VideoView()
        v.resize(800, 300)
        a = np.zeros((180, 320, 3), np.uint8)
        b = np.full((180, 320, 3), 255, np.uint8)
        v.set_frame(a)
        v.set_compare("side", b, label="ORIGINEEL #1")
        img = v.grab().toImage()
        self.assertEqual(img.pixelColor(200, 150).red(), 0)          # left half: shown frame
        self.assertEqual(img.pixelColor(600, 150).red(), 255)        # right half: original
        self.assertEqual(v.snapshot_view().pixelColor(600, 150).red(), 0)   # no compare in snapshots
        self.assertEqual(v.snapshot_full().pixelColor(300, 100).red(), 0)
        v.set_mode("measure")
        ev = QMouseEvent(QMouseEvent.MouseButtonPress, QPointF(600, 150), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
        with mock.patch.object(v, "_do_measure") as m:
            v.mousePressEvent(ev)
        m.assert_not_called()                                         # right half is view only
        v.set_compare("slider", b, split=0.5)
        img = v.grab().toImage()
        self.assertEqual(img.pixelColor(300, 150).red(), 255)        # left of divider = original
        self.assertEqual(img.pixelColor(500, 150).red(), 0)
        v.deleteLater()

    def test_export_dialog_writes_fragment(self):
        from vto.ui.slowmo_dialog import SlowmoDialog

        self.load(n=10, fps=60.0)
        w = self.win
        dlg = SlowmoDialog(w, w._clip_frames, 60.0, os.path.join(self.tmp.name, "clip.mp4"), 5, 2, "flow",
                           {**w.settings.interp(), "fragment_s": 0.05})
        self.assertTrue(dlg.default_path().endswith("clip_slowmo_2x.mp4"))
        tl, a, b = dlg.frame_range()                                  # +-3 originals around #6
        self.assertEqual((a, b), (4, 16))
        self.assertIn("13 beelden waarvan 6 geschat", dlg.summary.text())
        dlg.start(dlg.default_path())
        end = time.monotonic() + 60
        while dlg.written is None and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.02)
        self.assertIsNotNone(dlg.written)
        self.assertEqual(frame_count(dlg.written)[0], 13)

    def test_close_stops_interpolation_worker(self):
        self.load()
        it = self.win._interp
        self.win.close()
        self.assertIsNone(self.win._interp)
        it._thread.join(2)
        self.assertFalse(it._thread.is_alive())

    def test_speed_test_advice_applies(self):
        s = self.win.settings
        with mock.patch("vto.video.interp.benchmark", return_value={"flow": 0.01, "rife": None}):
            s._run_bench()
            end = time.monotonic() + 10
            while s._bench_advice is None and time.monotonic() < end:
                self.app.processEvents()
                time.sleep(0.02)
        self.assertIn("Advies: Ingebouwd 8\u00d7", s.fi_bench_result.text())
        self.assertFalse(s.fi_bench_apply.isHidden())
        s.fi_enabled.setChecked(False)
        s._apply_bench()
        self.assertEqual((s.interp()["enabled"], s.interp()["factor"]), (True, 8))
        self.assertEqual(self.cfg.get("interpolation")["factor"], 8)


del _Base


def tearDownModule():
    try:
        from tests.qtclean import dispose_all
    except ImportError:
        from qtclean import dispose_all
    dispose_all()


if __name__ == "__main__":
    unittest.main()
