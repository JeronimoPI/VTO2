"""QA 0.3.6: edge cases for compare mode, speed-test advice and slow-motion export."""
import os
import time
import unittest
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from vto.video import interp, slowmo  # noqa: E402
from vto.video.interp import Timeline  # noqa: E402
from tests.test_v12 import TestWindow as _Base, app as _app, scene  # noqa: E402


# ---- recommend() logic ----------------------------------------------------------------
class TestRecommendQA(unittest.TestCase):
    def test_rife_preferred_over_faster_flow_when_it_fits(self):
        # 120 fps, 0.5 s -> 120 originals; rife 0.03 s: 8x=25.2 s fits
        r = interp.recommend({"flow": 0.001, "rife": 0.03}, 120.0, 0.5)
        self.assertEqual((r["method"], r["factor"]), ("rife", 8))

    def test_rife_largest_factor_that_fits(self):
        # rife 0.1 s: 2x=12 s, 4x=36 s -> 2x
        r = interp.recommend({"flow": 0.5, "rife": 0.1}, 120.0, 0.5)
        self.assertEqual((r["method"], r["factor"]), ("rife", 2))

    def test_rife_too_slow_flow_fits(self):
        r = interp.recommend({"flow": 0.05, "rife": 1.0}, 120.0, 0.5)   # flow 4x = 18 s
        self.assertEqual((r["method"], r["factor"]), ("flow", 4))

    def test_nothing_fits_fastest_at_2x_with_hint(self):
        r = interp.recommend({"flow": 0.9, "rife": 0.5}, 120.0, 0.5)
        self.assertEqual((r["method"], r["factor"]), ("rife", 2))
        self.assertIn("Fragment voorbereiden", r["text"])

    def test_exact_limit_fits(self):
        t = interp.PREP_LIMIT_S / (120 * 7)
        r = interp.recommend({"flow": t, "rife": None}, 120.0, 0.5)
        self.assertEqual(r["factor"], 8)

    def test_bad_fps_defaults(self):
        r = interp.recommend({"flow": 0.01, "rife": None}, 0, 0.5)
        self.assertIsNotNone(r["method"])

    def test_rows_both_methods(self):
        r = interp.recommend({"flow": 0.01, "rife": None}, 120.0, 0.5)
        self.assertEqual(len(r["rows"]), 2)
        self.assertIn("AI (RIFE): niet beschikbaar", r["rows"][0])

    def test_benchmark_rife_mocked(self):
        with mock.patch.object(interp, "rife_executable", return_value="/x/rife"), \
                mock.patch.object(interp, "rife_interpolate", side_effect=lambda a, b, t, e, g: a):
            r = interp.benchmark(size=(160, 90), runs=1)
        self.assertIsNotNone(r["rife"])
        with mock.patch.object(interp, "rife_executable", return_value="/x/rife"), \
                mock.patch.object(interp, "rife_interpolate", side_effect=RuntimeError("gpu")):
            r = interp.benchmark(size=(160, 90), runs=1)
        self.assertIsNone(r["rife"])


# ---- export --------------------------------------------------------------------------
class TestSlowmoQA(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_sources_unchanged_and_tiny_frames(self):
        frames = [scene(40 + 8 * i)[:60, :100].copy() for i in range(4)]
        before = [f.copy() for f in frames]
        tl = Timeline(4, 60.0, 4)
        it = interp.Interpolator(frames, tl, radius=1)
        try:
            out = slowmo.export_slowmo(it.compute, tl, os.path.join(self.tmp.name, "t.mp4"), 0, tl.count - 1)
        finally:
            it.close()
        self.assertTrue(os.path.exists(out))
        for a, b in zip(frames, before):
            self.assertTrue(np.array_equal(a, b))

    def test_label_off_writes_raw(self):
        frames = [scene(40 + 8 * i) for i in range(3)]
        tl = Timeline(3, 60.0, 2)
        out = slowmo.export_slowmo(lambda v: frames[tl.split(v)[0]], tl, os.path.join(self.tmp.name, "r.mp4"),
                                   0, tl.count - 1, label=False)
        self.assertTrue(os.path.exists(out))

    def test_slowdown(self):
        self.assertAlmostEqual(slowmo.slowdown(Timeline(5, 120.0, 4), 30), 16.0)


class TestCompareUIQA(unittest.TestCase):
    setUp, tearDown, load, wait_frame = _Base.setUp, _Base.tearDown, _Base.load, _Base.wait_frame

    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def test_compare_cleared_when_back_to_live(self):
        w = self.win
        self.load()
        w.review.compare_combo.setCurrentIndex(w.review.compare_combo.findData("side"))
        w._step_clip(1)
        self.wait_frame(1)
        self.assertEqual(w.video.compare_mode(), "side")
        w._on_mode_toggle(False)                       # Back to Live
        self.assertFalse(w._review_mode)
        self.assertIsNone(w.video.compare_mode(), "compare still drawn over the live view")

    def test_compare_off_at_factor_1(self):
        w = self.win
        self.load()
        w.review.compare_combo.setCurrentIndex(w.review.compare_combo.findData("slider"))
        w._step_clip(1)
        self.wait_frame(1)
        self.assertEqual(w.video.compare_mode(), "slider")
        w.review.set_factor(1)
        self.app.processEvents()
        self.assertIsNone(w.video.compare_mode())

    def test_side_left_half_measures_same_coords(self):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from vto.ui.video_view import VideoView

        v = VideoView()
        v.resize(800, 300)
        a = np.zeros((180, 320, 3), np.uint8)
        v.set_frame(a)
        v.set_compare("side", a.copy())
        v.grab()
        v.set_mode("measure")
        ev = QMouseEvent(QMouseEvent.MouseButtonPress, QPointF(200, v.height() / 2), Qt.LeftButton, Qt.LeftButton,
                         Qt.NoModifier)
        with mock.patch.object(v, "_do_measure") as m:
            v.mousePressEvent(ev)
        m.assert_called_once()
        x, y = m.call_args[0][0]
        self.assertAlmostEqual(x, 160, delta=1)        # centre of the left half = centre of image
        self.assertAlmostEqual(y, 90, delta=1)
        v.deleteLater()

    def test_export_cannot_overwrite_original_clip(self):
        from vto.ui.slowmo_dialog import SlowmoDialog

        self.load(n=6, fps=60.0)
        w = self.win
        clip = os.path.join(self.tmp.name, "clip.mp4")
        with open(clip, "wb") as fh:
            fh.write(b"ORIGINAL")
        dlg = SlowmoDialog(w, w._clip_frames, 60.0, clip, 2, 2, "flow", w.settings.interp())
        dlg.start(clip)                                   # user picked the clip itself in the file dialog
        dlg._thread.join(30)
        self.app.processEvents()
        with open(clip, "rb") as fh:
            self.assertEqual(fh.read(), b"ORIGINAL", "original clip was overwritten by the export")

    def test_other_extension_does_not_overwrite_existing_mp4(self):
        from vto.ui.slowmo_dialog import SlowmoDialog

        self.load(n=6, fps=60.0)
        w = self.win
        clip = os.path.join(self.tmp.name, "clip.mp4")
        with open(clip, "wb") as fh:
            fh.write(b"ORIGINAL")
        dlg = SlowmoDialog(w, w._clip_frames, 60.0, clip, 2, 2, "flow", w.settings.interp())
        dlg.start(os.path.join(self.tmp.name, "clip.avi"))   # user typed .avi; writer swaps to .mp4
        dlg._thread.join(30)
        self.app.processEvents()
        with open(clip, "rb") as fh:
            self.assertEqual(fh.read(), b"ORIGINAL", "export to clip.avi silently overwrote clip.mp4")

    def test_escape_during_export_cancels(self):
        from vto.ui.slowmo_dialog import SlowmoDialog

        self.load(n=40, fps=60.0)
        w = self.win
        dlg = SlowmoDialog(w, w._clip_frames, 60.0, os.path.join(self.tmp.name, "c.mp4"), 2, 8, "flow",
                           w.settings.interp())
        dlg.part.setCurrentIndex(1)
        dlg.start(os.path.join(self.tmp.name, "e.mp4"))
        dlg.reject()                                      # Esc / window close button
        cancelled = dlg._cancel
        dlg._cancel = True                                # (stop the worker before teardown either way)
        dlg._thread.join(60)
        self.app.processEvents()
        self.assertTrue(cancelled, "closing the dialog during export does not cancel it")


del _Base


def tearDownModule():
    try:
        from tests.qtclean import dispose_all
    except ImportError:
        from qtclean import dispose_all
    dispose_all()


if __name__ == "__main__":
    unittest.main()
