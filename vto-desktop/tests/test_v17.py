"""0.3.8: recording ROI, rotation (null line vertical), null-line style; full vs ROI comparison."""
import os
import tempfile
import unittest
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

from vto.core import burn, roi as R  # noqa: E402
from vto.core.reference import Reference  # noqa: E402


class TestRoiCore(unittest.TestCase):
    def test_each_edge_moves_only_itself(self):
        r = (100, 50, 400, 300)
        self.assertEqual(R.move_edge(r, "left", 10, 1920, 1080), (110, 50, 390, 300))
        self.assertEqual(R.move_edge(r, "right", -10, 1920, 1080), (100, 50, 390, 300))
        self.assertEqual(R.move_edge(r, "top", -60, 1920, 1080), (100, 0, 400, 350))      # clamped at 0
        self.assertEqual(R.move_edge(r, "bottom", 5000, 1920, 1080), (100, 50, 400, 1030))
        self.assertEqual(R.move_edge(r, "left", 1000, 1920, 1080)[2], R.MIN_SIZE)

    def test_move_clamp_rescale_outside(self):
        self.assertEqual(R.move((100, 50, 400, 300), 5000, -99, 1920, 1080), (1520, 0, 400, 300))
        self.assertEqual(R.clamp((-5, -5, 5000, 5000), 1280, 720), (0, 0, 1280, 720))
        self.assertEqual(R.rescale((960, 540, 480, 270), (1920, 1080), (1280, 720)), (640, 360, 320, 180))
        pts = {1: (100, 100), 2: (120, 600), 3: (300, 90), 4: (900, 650)}
        self.assertEqual(R.outside(pts, (50, 50, 600, 600)), [4])
        self.assertEqual(R.to_source(R.to_clip(pts, (50, 60, 10, 10)), (50, 60, 10, 10)), pts)

    def test_rotation_math(self):
        self.assertAlmostEqual(R.angle_for_vertical((100, 100), (200, 400)), -18.43, places=2)
        p1, p2 = R.rotate_points({1: (100, 100), 2: (200, 400)}, -18.43, 1280, 720).values()
        self.assertAlmostEqual(p1[0], p2[0], delta=0.1)                       # now vertical
        self.assertEqual(R.angle_for_vertical((5, 5), (5, 50)), 0.0)
        self.assertEqual(R.normal_angle(190), -170.0)
        self.assertEqual(R.source_key({"type": "ndi", "name": "CAM"}), "ndi:CAM")


class FakeSrc:
    def __init__(self, n, clock, w=640, h=360):
        self.fps, self.n, self.i, self.clock = 120.0, n, 0, clock
        self.w, self.h = w, h

    def open(self):
        pass

    def read(self):
        self.i += 1
        self.clock["t"] += int(1e9 / 120)
        f = np.zeros((self.h, self.w, 3), np.uint8)
        f[:, :, 0] = np.arange(self.w, dtype=np.uint16)[None, :] % 256    # x encoded in blue
        f[:, :, 1] = np.arange(self.h, dtype=np.uint16)[:, None] % 256    # y in green
        if self.i == 60:
            self.th.start_recording(os.path.join(self.folder, "c.mp4"))
            self.th.set_roi((10, 10, 50, 50))                            # change DURING the clip: ignored
        if self.i > self.n:
            self.th.stop()
        return True, f

    def release(self):
        pass


class TestCaptureCrop(unittest.TestCase):
    def test_crop_locked_meta_and_timing(self):
        from vto.video import capture

        with tempfile.TemporaryDirectory() as d:
            clock = {"t": 0}
            th = capture.CaptureThread({"type": "device", "index": 0, "fps": 120}, pre_seconds=0.25,
                                       post_seconds=0.25, clock=lambda: clock["t"])
            th.set_roi((101, 33, 301, 201))
            src = FakeSrc(200, clock)
            src.th, src.folder = th, d
            saved = []
            th.recording_saved.connect(saved.append)
            with mock.patch.object(capture, "create_source", return_value=src):
                th.run()
            end = __import__("time").monotonic() + 30
            while not saved and __import__("time").monotonic() < end:
                APP.processEvents()
            self.assertEqual(th.last_clip["roi"], (101, 33, 301, 201))
            meta = R.read_meta(saved[0])
            self.assertEqual((meta["source_size"], meta["roi"], meta["clip_size"]), ([640, 360], [101, 33, 301, 201],
                                                                                    [300, 200]))
            from vto.video.recorder import load_clip_frames

            frames, fps = load_clip_frames(saved[0])
            self.assertEqual(frames[0].shape[:2], (200, 300))                 # real size, no upscaling
            self.assertAlmostEqual(fps, 120.0, delta=0.5)                     # original timing kept
            self.assertEqual(len(frames), th.last_clip["expected"])
            self.assertAlmostEqual(int(frames[5][0, 0, 0]), 101, delta=6)     # first column = source x 101
            self.assertAlmostEqual(int(frames[5][0, 0, 1]), 33, delta=6)

    def test_rotation_applied_to_frames(self):
        from vto.video import capture

        th = capture.CaptureThread({"type": "device", "index": 0})
        th.set_rotation(90)
        f = np.zeros((100, 100, 3), np.uint8)
        f[10, 50] = 255                                       # top centre
        out = th._rotate(f)
        self.assertGreater(int(out[49, 10].max()), 100)       # +90 = counter-clockwise: to the left


class TestNullLineStyle(unittest.TestCase):
    def test_one_pixel_colour_opacity_and_off(self):
        f = np.full((100, 100, 3), 100, np.uint8)
        pts = {1: (50, 0), 2: (50, 99)}
        sharp = {"antialias": False}
        out = burn.burn_reference(f, pts, {"color": "#00ff00", "opacity": 0.5}, opts=sharp)
        self.assertEqual(tuple(out[30, 50]), (50, 177, 50))                    # 50 % green
        self.assertEqual(tuple(out[30, 49]), (100, 100, 100))                  # exactly 1 px wide
        self.assertEqual(tuple(out[30, 51]), (100, 100, 100))
        smooth = burn.burn_reference(f, pts, {"color": "#00ff00"})              # default: anti-aliased
        self.assertGreater(int(smooth[30, 50][1]), 200)
        self.assertTrue(np.array_equal(smooth[30, 40], f[30, 40]))              # still a thin line
        off = burn.burn_reference(f, pts, {"visible": False})
        self.assertEqual(tuple(off[30, 50]), (100, 100, 100))


class TestWindow(unittest.TestCase):
    def setUp(self):
        from vto.config import Config
        from vto.ui.main_window import MainWindow

        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Config(os.path.join(self.tmp.name, "s.json"))
        self.cfg.set("updates", {"check_on_start": False})
        self.win = MainWindow(self.cfg)
        self.win._ndi_started = True
        self.win.resize(1400, 900)

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()
        self.tmp.cleanup()

    def live(self, w=1280, h=720):
        self.win._on_live_frame(np.zeros((h, w, 3), np.uint8))
        self.win.video.grab()

    def test_per_source_resolution_full_button_and_warning(self):
        w = self.win
        self.live()
        w._set_roi((100, 100, 500, 400))
        self.assertEqual(self.cfg.get("roi_by_source")[w._roi_key()]["roi"], [100, 100, 500, 400])
        self.assertIn("x 100  y 100", w.roi_label.text())
        ref = w.video.reference()
        for i, p in {1: (150, 150), 2: (160, 450), 3: (300, 150), 4: (700, 450)}.items():
            ref.set_point(i, p)
        w._persist_reference()
        self.assertIn("referentiepunt 4 valt buiten", w.roi_label.text())
        self.live(1920, 1080)                                               # resolution change
        self.assertEqual(w._live_roi, (150, 150, 750, 600))
        w._roi_full()
        self.assertEqual(w._live_roi, (0, 0, 1920, 1080))

    def test_handles_drag_inside_and_arrow_keys(self):
        w, v = self.win, self.win.video
        self.live()
        w.roi_edit_btn.setChecked(True)
        w._set_roi((200, 100, 400, 300))
        v.grab()

        def drag(a, b):
            for typ, p in ((QMouseEvent.MouseButtonPress, a), (QMouseEvent.MouseMove, b),
                           (QMouseEvent.MouseButtonRelease, b)):
                ev = QMouseEvent(typ, p, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
                {QMouseEvent.MouseButtonPress: v.mousePressEvent, QMouseEvent.MouseMove: v.mouseMoveEvent,
                 QMouseEvent.MouseButtonRelease: v.mouseReleaseEvent}[typ](ev)

        hp = v._roi_handles()["right"]
        drag(hp, QPointF(hp.x() + 50, hp.y() + 80))                         # vertical motion ignored
        x, y, rw, rh = w._live_roi
        self.assertEqual((x, y, rh), (200, 100, 300))
        self.assertGreater(rw, 400)
        c = v._roi_widget_rect().center()
        drag(c, QPointF(c.x() - 40, c.y()))
        self.assertLess(w._live_roi[0], 200)
        self.assertEqual(w._live_roi[2], rw)                                 # moved, same size
        before = w._live_roi
        self.assertTrue(w._roi_arrow(True, 1))                               # right edge +1 px
        self.assertEqual(w._live_roi[2], before[2] + 1)
        self.assertTrue(w._roi_arrow(True, -10))
        self.assertEqual(w._live_roi[2], before[2] - 9)

    def test_clip_reference_same_physical_points(self):
        w = self.win
        ref = w.video.reference()
        for i, p in {1: (930, 215), 2: (950, 600), 3: (1050, 212), 4: (1262, 598)}.items():
            ref.set_point(i, p)
        w._persist_reference()
        live = Reference.from_dict(self.cfg.get("reference"))
        clip = os.path.join(self.tmp.name, "x.mp4")
        R.write_meta(clip, (1280, 720), (800, 150, 480, 500), 0.0, 120.0, (480, 500))
        cref = w._clip_reference(clip)
        self.assertAlmostEqual(cref.signed_cm((1100 - 800, 400 - 150)), live.signed_cm((1100, 400)), places=6)

    def test_rotate_null_vertical_turns_points(self):
        w = self.win
        self.live()
        ref = w.video.reference()
        ref.set_point(1, (600, 100))
        ref.set_point(2, (700, 600))
        w._rotate_null_vertical()
        p = w.video.reference().points
        self.assertAlmostEqual(p[1][0], p[2][0], delta=0.5)
        self.assertNotEqual(w.rot_spin.value(), 0.0)
        self.assertEqual(self.cfg.get("roi_by_source")[w._roi_key()]["rotation"], w.rot_spin.value())

    def test_rotation_suggestion_after_points_1_and_2(self):
        w = self.win
        self.live()
        ref = w.video.reference()
        ref.set_point(1, (600, 100))
        w.video.reference_point_added.emit(1)
        self.assertTrue(w.rot_hint.isHidden())                               # only one point: no suggestion
        ref.set_point(2, (700, 600))
        w.video.reference_point_added.emit(2)
        self.assertFalse(w.rot_hint.isHidden())
        self.assertIn("11.3\u00b0 scheef", w.rot_hint.text())
        self.assertIn("-11.3\u00b0 (rechtsom)", w.rot_hint.text())
        self.assertTrue(w.rot_hint.property("warn"))
        self.assertIn("-11.3", w.rot_auto_btn.text())
        self.assertIn("voorstel: draai -11.3", w.status_label.text())
        w._rotate_null_vertical()                                            # apply the suggestion
        self.assertEqual(w.rot_hint.text(), "Nullijn staat verticaal")
        self.assertFalse(w.rot_hint.property("warn"))
        self.assertEqual(w.rot_auto_btn.text(), "Nullijn verticaal")
        w.mode_btn.setChecked(True)                                          # review: rotation is set live
        self.assertTrue(w.rot_hint.isHidden())
        w.mode_btn.setChecked(False)
        self.assertFalse(w.rot_hint.isHidden())


    def test_null_line_setting_saved(self):
        s = self.win.settings
        s.nl_opacity.setValue(40)
        self.assertEqual(self.cfg.get("null_line")["opacity"], 0.4)
        s.nl_visible.setChecked(False)
        self.assertFalse(self.win.video.line_style("null")["visible"])


class TestFullVsRoi(unittest.TestCase):
    def test_same_measurement_no_dropped_frames(self):
        import sys

        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
        import roi_compare

        res = roi_compare.run_compare(640, 360, 60, 1.0)
        f, r = res["full"], res["roi_clip"]
        self.assertEqual((f["dropped"], r["dropped"]), (0, 0))
        self.assertEqual(f["frames"], r["frames"])
        self.assertEqual(round(f["cm"], 1), round(r["cm"], 1))              # same reading (0.1 cm)
        self.assertLess(abs(f["cm"] - r["cm"]), 0.05)                         # lossy video: marker centre
        self.assertAlmostEqual(f["cm"], res["true_cm"], delta=0.3)
        self.assertNotEqual(f["resolution"], r["resolution"])


if __name__ == "__main__":
    unittest.main()
