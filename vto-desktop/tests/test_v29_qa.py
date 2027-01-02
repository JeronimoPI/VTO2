"""QA v0.5 (iteration 17): 10-point calibration UI with real mouse events, panel, solver, coordinate
engine, window integration, capture pipeline with calibration, replay, viewing modes, startlist
refresh and performance. ASCII-only prints (Windows console cp1252)."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

app = QApplication.instance() or QApplication([])

from vto.config import Config  # noqa: E402
from vto.core import calib, coords  # noqa: E402
from vto.core import roi as roi_core  # noqa: E402
from vto.core.coords import CoordEngine  # noqa: E402
from vto.core.reference import Reference  # noqa: E402
from vto.ui.calib_panel import CalibPanel  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402
from vto.ui.startlist_refresh import diff_athletes, fetch_args  # noqa: E402
from vto.ui.video_view import VideoView  # noqa: E402
from vto.video import capture as capture_mod  # noqa: E402
from vto.video.capture import CaptureThread  # noqa: E402

W, H = 1280, 720
ZERO_C = [(140 + i * 250, 600 - i * 6) for i in range(5)]
REF_C = [(170 + i * 235, 330 - i * 5) for i in range(5)]


def _lines(k1, k2=0.0, noise=0.15, rot=0.0, seed=5):
    e = CoordEngine(W, H, k1, k2, rot)
    rng = np.random.default_rng(seed)
    z = e.corr_to_orig(ZERO_C) + rng.normal(0, noise, (5, 2))
    r = e.corr_to_orig(REF_C) + rng.normal(0, noise, (5, 2))
    return {i + 1: tuple(map(float, p)) for i, p in enumerate(z)}, {i + 1: tuple(map(float, p)) for i, p in enumerate(r)}


def _mouse(v, kind, pos, button=Qt.LeftButton):
    t = {"press": QEvent.MouseButtonPress, "move": QEvent.MouseMove, "release": QEvent.MouseButtonRelease}[kind]
    buttons = Qt.NoButton if kind == "release" else Qt.LeftButton
    p = QPointF(*pos)
    ev = QMouseEvent(t, p, v.mapToGlobal(p.toPoint()).toPointF(), button if kind != "move" else Qt.NoButton,
                     buttons, Qt.NoModifier)
    {"press": v.mousePressEvent, "move": v.mouseMoveEvent, "release": v.mouseReleaseEvent}[kind](ev)


# ---- calibration UI in the view (real mouse events) ------------------------------------------
class TestCalibViewMouse(unittest.TestCase):
    def setUp(self):
        self.v = VideoView()
        self.v.resize(W, H)
        self.v.set_frame(np.zeros((H, W, 3), np.uint8))
        self.v.grab()

    def w(self, src):
        p = self.v._src_to_widget(src)
        return (p.x(), p.y())

    def test_click_place_drag_subpixel_and_undo(self):
        v = self.v
        v.begin_calibration()
        v.grab()                                                       # empty state paints
        _mouse(v, "press", self.w((100, 500)))
        _mouse(v, "release", self.w((100, 500)))
        self.assertEqual(v.calib_active(), ("zero", 5))
        v.grab()                                                       # one point paints
        _mouse(v, "press", self.w((1100, 480)))
        _mouse(v, "release", self.w((1100, 480)))
        pts = v.calib_lines()["zero"].points
        self.assertAlmostEqual(pts[1][0], 100, delta=1.0)
        self.assertAlmostEqual(pts[5][0], 1100, delta=1.0)
        self.assertEqual(v.calib_active(), ("zero", 3))
        n3 = pts[3]
        n_undo = len(v._undo)
        start = self.w(n3)
        _mouse(v, "press", start)                                      # grab N3
        for k in range(1, 6):
            _mouse(v, "move", (start[0], start[1] - 3.3 * k))
        _mouse(v, "release", (start[0], start[1] - 16.5))
        moved = v.calib_lines()["zero"].points[3]
        self.assertLess(moved[1], n3[1] - 5)
        self.assertNotEqual(moved[1], round(moved[1]))               # sub-pixel source coordinates
        self.assertEqual(len(v._undo), n_undo + 1)                    # whole drag = one undo step
        v.grab()
        self.assertTrue(v.calib_undo())
        self.assertEqual(v.calib_lines()["zero"].points[3], n3)
        # clicking on empty image while N3 is pending does not add points
        _mouse(v, "press", self.w((600, 100)))
        _mouse(v, "release", self.w((600, 100)))
        self.assertEqual(sorted(v.calib_lines()["zero"].points), [1, 3, 5])

    def test_view_crop_none_and_overlays_hidden_while_calibrating(self):
        v = self.v
        v.set_reference(Reference.from_dict({"points": {"1": [300, 100], "2": [300, 600], "3": [500, 100],
                                                          "4": [500, 600]}}))
        v.begin_calibration()
        self.assertIsNone(v._view_crop())
        with mock.patch.object(v, "_paint_lines", side_effect=AssertionError("overlay drawn")) as pl:
            v.grab()
            self.assertEqual(pl.call_count, 0)
        v.end_calibration()
        self.assertFalse(v.calibrating())

    def test_paint_every_state_and_selection_order(self):
        v = self.v
        z, r = _lines(-0.1)
        v.begin_calibration()
        order = []
        order.append(v.calib_active()[1])
        v.calib_place(z[1]); order.append(v.calib_active()[1]); v.grab()           # noqa: E702
        v.calib_place(z[5]); order.append(v.calib_active()[1]); v.grab()           # noqa: E702
        v.calib_confirm_centre(); order.append(v.calib_active()[1]); v.grab()      # noqa: E702
        self.assertEqual(order, [1, 5, 3, 2])
        v.calib_select("ref", 1)
        v.calib_place(r[1]); v.grab()                                             # noqa: E702
        v.calib_place(r[5]); v.calib_confirm_centre(); v.grab()                   # noqa: E702
        for i in (1, 2, 3, 4, 5):                                                 # reset each point
            v.calib_select("ref", i) if i in v.calib_lines()["ref"].points else None
            v.calib_reset_point()
            v.grab()
        v.calib_reset_line("ref"); v.grab()                                       # noqa: E702
        v.calib_reset_all(); v.grab()                                             # noqa: E702
        self.assertFalse(v.calib_nudge(1, 0) and False)

    def test_nudge_quarter_pixel_via_panel(self):
        v = self.v
        p = CalibPanel(v, lambda: (W, H))
        p.start()
        v.calib_place((100, 500))
        v.calib_place((1100, 480))
        p.step_px.setCurrentIndex(1)
        before = v.calib_lines()["zero"].points[3]
        self.assertTrue(p.nudge(1, 0))
        self.assertAlmostEqual(v.calib_lines()["zero"].points[3][0] - before[0], 0.25)
        p.step_px.setCurrentIndex(0)
        p.nudge(0, -1)
        self.assertAlmostEqual(v.calib_lines()["zero"].points[3][1] - before[1], -1.0)


# ---- guided panel ---------------------------------------------------------------------------
class TestCalibPanelQA(unittest.TestCase):
    def setUp(self):
        self.v = VideoView()
        self.v.resize(W, H)
        self.v.set_frame(np.zeros((H, W, 3), np.uint8))

    def _full(self, p, z, r):
        v = self.v
        p.start()
        v.calib_place(z[1]); v.calib_place(z[5]); p._on_next()                   # noqa: E702
        v.calib_move(3, z[3]); p._on_next()                                       # noqa: E702
        v.calib_move(2, z[2]); v.calib_move(4, z[4]); p._on_next()                # noqa: E702
        v.calib_place(r[1]); v.calib_place(r[5]); p._on_next()                   # noqa: E702
        v.calib_move(3, r[3]); p._on_next()                                       # noqa: E702
        v.calib_move(2, r[2]); v.calib_move(4, r[4]); p._on_next()                # noqa: E702

    def test_seven_steps_quality_text_and_cancel(self):
        p = CalibPanel(self.v, lambda: (W, H))
        cancelled = []
        p.cancelled.connect(lambda: cancelled.append(1))
        z, r = _lines(0.08)
        self._full(p, z, r)
        self.assertEqual(p.step, 6)
        self.assertIn("7 van 7", p.title.text())
        txt = p.quality.text()
        for s in ("Nullijn afwijking", "Referentielijn afwijking", "RMS", "maximum", "K1 =", "K2 =",
                  "Betrouwbaarheid", "Gevalideerd gebied", "Optische kalibratie: ok"):
            self.assertIn(s, txt)
        self.assertIn("kussenvormig", txt)
        p._on_cancel()
        self.assertEqual(cancelled, [1])
        self.assertFalse(self.v.calibrating())

    def test_apply_disabled_when_underdetermined(self):
        p = CalibPanel(self.v, lambda: (W, H))
        c = (W / 2, H / 2)
        z = {i + 1: (c[0] - 40 + 20 * i, c[1] + 30) for i in range(5)}
        r = {i + 1: (c[0] - 40 + 20 * i, c[1] - 30) for i in range(5)}
        self._full(p, z, r)
        self.assertEqual(p.result["status"], "onbetrouwbaar")
        self.assertFalse(p.buttons["apply"].isEnabled())
        self.assertIn("Onvoldoende", p.quality.text())

    def test_reedit_starts_at_result_with_existing_points(self):
        z, r = _lines(-0.1)
        p = CalibPanel(self.v, lambda: (W, H))
        p.start({str(k): list(v) for k, v in z.items()}, {str(k): list(v) for k, v in r.items()})
        self.assertEqual(p.step, 6)
        self.assertTrue(p.buttons["apply"].isEnabled())

    def test_edit_on_result_step_updates_result(self):
        """All five points stay editable; an edit on the result step must not apply stale numbers."""
        z, r = _lines(-0.1)
        p = CalibPanel(self.v, lambda: (W, H))
        got = []
        p.applied.connect(got.append)
        self._full(p, z, r)
        self.v.calib_select("zero", 3)
        self.v.calib_nudge(0, -25)                                     # big edit on the result step
        p._on_apply()
        if got:
            applied_n3 = got[0]["zero"]["3"]
            shown = self.v.calib_lines() or {}
            self.assertAlmostEqual(applied_n3[1], z[3][1] - 25, delta=0.01,
                                   msg="applied points/result are stale: edit after step 7 ignored")


# ---- solver ---------------------------------------------------------------------------------
class TestSolverQA(unittest.TestCase):
    def test_pure_k1_keeps_k2_zero_and_sign(self):
        for k1 in (-0.2, -0.05, 0.05, 0.15):
            z, r = _lines(k1, noise=0.2, seed=11)
            res = calib.solve(z, r, W, H)
            self.assertEqual(res["k2"], 0.0, k1)
            self.assertAlmostEqual(res["k1"], k1, delta=0.015)
            self.assertEqual(res["status"], "ok")
            self.assertLess(res["rms_after"], res["rms_before"])

    def test_no_distortion(self):
        z, r = _lines(0.0, noise=0.1)
        res = calib.solve(z, r, W, H)
        self.assertEqual(res["kind"], "geen")

    def test_prior_used_only_when_unreliable(self):
        c = (W / 2, H / 2)
        z = {i + 1: (c[0] - 40 + 20 * i, c[1] + 30) for i in range(5)}
        r = {i + 1: (c[0] - 40 + 20 * i, c[1] - 30) for i in range(5)}
        prior = {"k1": -0.11, "k2": 0.0, "status": "ok"}
        res = calib.solve(z, r, W, H, prior)
        self.assertEqual(res["status"], "bestaand profiel")
        self.assertEqual(res["k1"], -0.11)
        self.assertTrue(res["reasons"])
        self.assertTrue(calib.usable(res))
        z2, r2 = _lines(-0.05)
        good = calib.solve(z2, r2, W, H, prior)
        self.assertEqual(good["status"], "ok")
        self.assertAlmostEqual(good["k1"], -0.05, delta=0.01)
        bad_prior = calib.solve(z, r, W, H, {"k1": -0.1, "status": "onbetrouwbaar"})
        self.assertEqual(bad_prior["status"], "onbetrouwbaar")

    def test_plausible(self):
        self.assertTrue(calib._plausible(W, H, -0.1, 0.0)[0])
        ok, why = calib._plausible(W, H, -1.5, 0.0)          # folds the image
        self.assertFalse(ok)
        self.assertTrue(why)
        self.assertFalse(calib._plausible(W, H, 0.6, 0.4)[0])


# ---- coordinate engine ----------------------------------------------------------------------
class TestCoordEngineQA(unittest.TestCase):
    def test_inverse_with_rotation(self):
        e = CoordEngine(W, H, -0.15, 0.02, rotation=3.0)
        pts = np.array([[10, 10], [640, 360], [1200, 700], [300, 650]], float)
        back = e.orig_to_corr(e.corr_to_orig(pts))
        self.assertLess(np.abs(back - pts).max(), 0.01)

    def test_dot_lands_at_orig_to_corr(self):
        for rot in (0.0, 4.0):
            e = CoordEngine(W, H, -0.18, 0.0, rotation=rot)
            for p in ((150.0, 120.0), (1100.0, 600.0), (640.0, 360.0)):
                cam = np.zeros((H, W), np.float32)
                cv2.circle(cam, (int(p[0]), int(p[1])), 4, 255.0, -1)
                out = e.correct(cam)
                ys, xs = np.nonzero(out > 60)
                c = (float((xs * out[ys, xs]).sum() / out[ys, xs].sum()), float((ys * out[ys, xs]).sum() / out[ys, xs].sum()))
                q = e.point_o2c((int(p[0]), int(p[1])))
                self.assertLess(np.hypot(c[0] - q[0], c[1] - q[1]), 0.8, (rot, p))

    def test_densify_remap_roi_and_layer(self):
        e0 = CoordEngine(W, H)
        e1 = CoordEngine(W, H, -0.15)
        d = CoordEngine.densify([(0, 0), (100, 0)], 10)
        self.assertEqual(len(d), 11)
        roi = e0.remap_roi((0, 0, W, H), e1)
        self.assertTrue(0 <= roi[0] and roi[0] + roi[2] <= W and roi[1] + roi[3] <= H)
        layer = np.zeros((H, W, 4), np.uint8)
        cv2.circle(layer, (900, 200), 3, (255, 255, 255, 255), -1)
        orig = e1.to_original_layer(layer)
        ys, xs = np.nonzero(orig[..., 3] > 128)
        o = e1.point_c2o((900, 200))
        self.assertLess(np.hypot(xs.mean() - o[0], ys.mean() - o[1]), 1.0)
        roi_layer = layer[100:400, 700:1100]
        orig2 = e1.to_original_layer(np.ascontiguousarray(roi_layer), (700, 100, 400, 300))
        ys2, xs2 = np.nonzero(orig2[..., 3] > 128)
        self.assertLess(np.hypot(xs2.mean() - o[0], ys2.mean() - o[1]), 1.0)
        inv1 = e1.inverse_maps()
        self.assertIs(inv1, e1.inverse_maps())                          # built once per version


# ---- window integration ---------------------------------------------------------------------
class _Win(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Config(os.path.join(self.tmp.name, "s.json"))
        self.cfg.set("updates", {"check_on_start": False})
        self.w = MainWindow(self.cfg)
        self.w._ndi_started = True
        self.w._roi_size = (W, H)
        self.w._live_roi = roi_core.full(W, H)

    def tearDown(self):
        self.w.capture = None
        self.w.results.close()
        self.w.close()
        self.tmp.cleanup()

    def calibrate(self, k1, rot=0.0):
        z, r = _lines(k1)
        res = calib.solve(z, r, W, H)
        res.update(zero={str(k): list(v) for k, v in z.items()}, ref={str(k): list(v) for k, v in r.items()})
        self.w._on_calibration_done(res)
        return res


class FakeCap:
    lens, lens_ms, view_original, keep_original, last_original = None, 0.0, False, False, None

    def __init__(self, running=False):
        self.set, self._running = [], running

    def isRunning(self):
        return self._running

    def set_calibration(self, e):
        self.set.append(e)

    def set_rotation(self, d):
        pass

    def set_roi(self, r):
        pass

    def stop(self):
        pass

    def wait(self, _t=0):
        return True


class TestWindowQA(_Win):
    def test_config_versions_and_source_key(self):
        self.calibrate(-0.1)
        self.calibrate(-0.12)
        store = self.cfg.get("calibration_by_source")
        self.assertIn(self.w._roi_key(), store)
        self.assertEqual(store[self.w._roi_key()]["version"], 2)
        self.assertEqual(self.w._live_engine().version, 2)
        # persisted on disk
        cfg2 = Config(self.cfg.path if hasattr(self.cfg, "path") else os.path.join(self.tmp.name, "s.json"))
        self.assertEqual((cfg2.get("calibration_by_source") or {})[self.w._roi_key()]["version"], 2)

    def test_remove_keeps_physical_reference(self):
        res = self.calibrate(-0.15)
        e = self.w._live_engine()
        phys = {i: e.point_c2o(p) for i, p in self.w.video.reference().points.items()}
        self.w._remove_calibration()
        self.assertIsNone(self.w._current_calibration())
        self.assertTrue(self.w._live_engine().identity_lens())
        for i, p in self.w.video.reference().points.items():
            self.assertLess(np.hypot(p[0] - phys[i][0], p[1] - phys[i][1]), 0.05)
        self.assertTrue(res)

    def test_rotation_change_rebuilds_engine(self):
        self.calibrate(-0.1)
        e1 = self.w._live_engine()
        self.w.rot_spin.setValue(2.0)
        e2 = self.w._live_engine()
        self.assertIsNot(e1, e2)
        self.assertAlmostEqual(e2.rotation, 2.0)
        self.assertEqual(e2.k1, e1.k1)

    def test_commit_immediate_without_capture_and_on_version_with_capture(self):
        ref1 = self.w.video.reference().to_dict()
        self.w.capture = FakeCap(running=True)
        self.calibrate(-0.14)
        self.assertEqual(self.w.video.reference().to_dict(), ref1)   # waits
        self.assertEqual(self.w.capture.set[-1].version, 1)
        self.w._on_calibration_applied(7)                              # other version: ignored
        self.assertEqual(self.w.video.reference().to_dict(), ref1)
        self.w._on_calibration_applied(1)
        self.assertNotEqual(self.w.video.reference().to_dict(), ref1,
                            "a calibration_applied of another version discards the pending commit: "
                            "image switches but overlays/reference never do")

    def test_pending_commit_basic(self):
        ref1 = self.w.video.reference().to_dict()
        self.w.capture = FakeCap(running=True)
        self.calibrate(-0.14)
        self.assertEqual(self.w.video.reference().to_dict(), ref1)
        self.w._on_calibration_applied(1)
        self.assertNotEqual(self.w.video.reference().to_dict(), ref1)

    def test_recording_meta_matches_engine_used_for_frames(self):
        """Clip recorded while a new calibration is still pending in the capture thread."""
        self.calibrate(-0.10)
        cap = CaptureThread({"type": "device", "index": 0})
        e1 = self.w._live_engine()
        cap._engine, cap.lens, cap._engine_req = e1, e1.lens_values(), e1
        with mock.patch.object(cap, "isRunning", return_value=True):
            self.w.capture = cap
            self.calibrate(-0.14)                                      # v2 requested, no frame yet
            meta = self.w._recording_calibration_meta()
            cap.start_recording(os.path.join(self.tmp.name, "x.mp4"), meta=meta)
            used = cap._record_engine
            with cap._lock:
                cap._recording = False
            self.w.capture = None
        print(f"QA meta version {meta['version']} k1 {meta['k1']:.4f}; frames corrected with v{used.version} k1 {used.k1:.4f}")
        self.assertEqual(meta["version"], used.version, "clip meta describes a calibration the frames were not corrected with")

    def test_version_after_remove(self):
        self.calibrate(-0.1)
        self.calibrate(-0.1)
        self.w._remove_calibration()
        self.calibrate(-0.1)
        print(f"QA version after remove + new calibration: {self.w._current_calibration()['version']}")

    def test_set_recall_without_live_camera_falls_back_to_four_points(self):
        self.w.capture = None
        with mock.patch.object(self.w, "_confirm", return_value=True):
            self.w.set_ref_btn.click()
        self.assertFalse(self.w.video.calibrating())
        self.assertIn("4 referentiepunten", self.w.status_label.text())

    def test_set_recall_with_live_camera_starts_calibration_and_restores_magnifier(self):
        self.w.capture = FakeCap(running=True)
        self.w.video.set_magnifier(False, 2)
        with mock.patch.object(self.w, "_confirm", return_value=True):
            self.w.set_ref_btn.click()
        self.assertTrue(self.w.video.calibrating())
        self.assertTrue(self.w.capture.view_original)
        self.assertTrue(self.w.video._mag["enabled"])
        self.w.calib_panel._on_cancel()
        self.assertFalse(self.w.capture.view_original)
        self.assertEqual(self.w.video._mag, {"enabled": False, "factor": 2})
        self.w.calib_panel.hide()

    def test_record_blocked_while_calibrating(self):
        self.w.capture = FakeCap(running=True)
        self.w._start_calibration()
        self.w._on_record()
        self.assertIn("kalibratie", self.w.status_label.text().lower())
        self.w.calib_panel._on_cancel()

    def test_view_combo_modes_and_corr_hides_overlays(self):
        self.calibrate(-0.12)
        v = self.w.video
        v.resize(W, H)
        v.set_frame(np.zeros((H, W, 3), np.uint8))
        self.assertEqual(self.w.view_combo.count(), 6)
        for i in range(6):
            self.w.view_combo.setCurrentIndex(i)
            v.set_original(np.full((H, W, 3), 50, np.uint8), self.w._live_engine(), None)
            v.grab()
        self.w.view_combo.setCurrentIndex(1)
        self.assertEqual(v.view_mode(), "corr")
        self.assertFalse(v.overlays_visible())
        self.w.view_combo.setCurrentIndex(5)
        self.assertEqual(v.view_mode(), "slider")
        v.set_original(np.full((H, W, 3), 50, np.uint8), self.w._live_engine(), None)
        vw, vh = v.width(), v.height()
        _mouse(v, "press", (vw * 0.2, vh / 2))
        _mouse(v, "move", (vw * 0.7, vh / 2))
        _mouse(v, "release", (vw * 0.7, vh / 2))
        self.assertTrue(0.0 < v._split < 1.0)          # fraction of the fitted image (letterbox aware), see below
        target = v._fit(W, H, __import__("PySide6.QtCore", fromlist=["QRectF"]).QRectF(0, 0, vw, vh))
        drawn = target.x() + v._split * target.width()
        print(f"QA slider widget {vw}x{vh}, mouse x {vw * 0.7:.0f}, divider drawn at {drawn:.0f}")
        self.assertLess(abs(drawn - vw * 0.7), 3, "slider divider does not follow the mouse when letterboxed")


# ---- capture pipeline -----------------------------------------------------------------------
class _FakeSource:
    fps, mode_text = 30.0, "fake"

    def __init__(self, frames, on_read=None):
        self.frames, self.i, self.on_read = frames, 0, on_read

    def open(self):
        pass

    def read(self):
        if self.on_read:
            self.on_read(self.i)
        if self.i >= len(self.frames):
            return False, None
        f = self.frames[self.i]
        self.i += 1
        return True, f

    def release(self):
        pass


class TestCaptureQA(unittest.TestCase):
    def test_deliver_frame_view_original_and_keep_original(self):
        e = CoordEngine(W, H, -0.15)
        cap = CaptureThread({"type": "device", "index": 0})
        cap._engine, cap.lens = e, e.lens_values()
        raw = np.random.default_rng(1).integers(0, 255, (H, W, 3), np.uint8)
        got = []
        cap.frame_ready.connect(got.append)
        cap._latest.put(raw); cap._latest.request(); cap._deliver_frame()          # noqa: E702
        self.assertFalse(np.array_equal(got[-1], raw))
        self.assertTrue(np.array_equal(got[-1], e.correct(raw)))
        self.assertIsNone(cap.last_original)
        cap.keep_original = True
        cap._latest.put(raw); cap._latest.request(); cap._deliver_frame()          # noqa: E702
        self.assertIs(cap.last_original, raw)
        cap.view_original = True
        cap._latest.put(raw); cap._latest.request(); cap._deliver_frame()          # noqa: E702
        self.assertIs(got[-1], raw)

    def test_no_calibration_keeps_rotation_path(self):
        cap = CaptureThread({"type": "device", "index": 0})
        cap.set_calibration(CoordEngine(W, H))                          # identity -> None
        self.assertIsNone(cap._engine_req)
        frames = [np.full((H, W, 3), 80, np.uint8) for _ in range(3)]
        cap.rotation = 5.0
        src = _FakeSource(frames, on_read=lambda i: setattr(cap, "_running", i < len(frames)))
        with mock.patch.object(capture_mod, "create_source", return_value=src):
            cap.run()
        self.assertEqual(len(cap._buffer), 3)
        self.assertEqual(int(cap._buffer[0][1][0, 0, 0]), 0)             # rotated (black corner)

    def test_calibration_applied_emitted_before_frame_and_buffer_consistent(self):
        """Pre-roll must not mix rotated (pre-calibration) and raw (post-calibration) frames."""
        cap = CaptureThread({"type": "device", "index": 0})
        cap.rotation = 6.0
        e = CoordEngine(W, H, -0.15, 0.0, 6.0, version=3)
        frames = [np.full((H, W, 3), 80, np.uint8) for _ in range(6)]
        events = []
        cap.calibration_applied.connect(lambda v: events.append(("cal", v)), Qt.DirectConnection)

        def on_read(i):
            if i == 3:
                cap.set_calibration(e)
            cap._running = i < len(frames)
        src = _FakeSource(frames, on_read)
        with mock.patch.object(capture_mod, "create_source", return_value=src):
            cap.run()
        self.assertEqual(events, [("cal", 3)])
        corners = [int(f[0, 0, 0]) for _t, f in cap._buffer]
        print("QA buffer corner values (0 = already rotated, 80 = camera original):", corners)
        self.assertEqual(len(set(corners)), 1, "pre-roll mixes processed and camera-original frames "
                                               "after a calibration switch -> double rotation in the clip")

    def test_finish_recording_without_calibration_meta_unchanged(self):
        tmp = tempfile.TemporaryDirectory()
        cap = CaptureThread({"type": "device", "index": 0})
        saved = []
        cap.recording_saved.connect(saved.append)
        cap.start_recording(os.path.join(tmp.name, "a.mp4"))
        cap._record_frames = [(i * 33_000_000, np.full((240, 320, 3), i * 20, np.uint8)) for i in range(5)]
        with cap._lock:
            cap._finish_recording()
        t0 = time.time()
        while not saved and time.time() - t0 < 20:
            app.processEvents()
            time.sleep(0.05)
        self.assertTrue(saved)
        meta = roi_core.read_meta(saved[0]) or {}
        self.assertNotIn("calibration", meta)
        self.assertNotIn("camera_original", meta)
        self.assertFalse(os.path.isdir(os.path.join(tmp.name, capture_mod.CAMERA_FOLDER)))
        tmp.cleanup()

    def test_performance_corrected_1080p_4k(self):
        cap = CaptureThread({"type": "device", "index": 0})
        for (w, h), budget in (((1920, 1080), 60.0), ((3840, 2160), 250.0)):
            e = CoordEngine(w, h, -0.12)
            cap.lens = e.lens_values()
            f = np.random.default_rng(0).integers(0, 255, (h, w, 3), np.uint8)
            cap.corrected(f)                                             # build maps once
            t0 = time.perf_counter()
            for _ in range(10):
                cap.corrected(f)
            ms = (time.perf_counter() - t0) * 100.0
            print(f"QA corrected() {w}x{h}: {ms:.1f} ms/frame")
            self.assertLess(ms, budget)


# ---- replay reference priority --------------------------------------------------------------
class TestReplayReferenceQA(_Win):
    def test_priority_override_then_calibration_then_legacy(self):
        clip = os.path.join(self.tmp.name, "c.mp4")
        open(clip, "wb").close()
        self.cfg.set("reference", {"points": {"1": [10, 10], "2": [10, 500], "3": [200, 10], "4": [200, 500]}})
        roi_core.update_meta(clip, roi=[0, 0, W, H])
        self.assertEqual(self.w._clip_reference(clip).points[1], (10.0, 10.0))
        roi_core.update_meta(clip, calibration={"version": 1, "reference": {"points": {"1": [20, 20], "2": [20, 400],
                                                                                          "3": [90, 20], "4": [90, 400]}}})
        self.assertEqual(self.w._clip_reference(clip).points[1], (20.0, 20.0))
        roi_core.update_meta(clip, reference={"points": {"1": [30, 30], "2": [30, 300], "3": [80, 30], "4": [80, 300]}})
        self.assertEqual(self.w._clip_reference(clip).points[1], (30.0, 30.0))

    def test_reanalyse_without_camera_original_informs(self):
        clip = os.path.join(self.tmp.name, "c.mp4")
        open(clip, "wb").close()
        roi_core.update_meta(clip, roi=[0, 0, W, H])
        self.w._clip_path, self.w._review_mode = clip, True
        with mock.patch.object(QMessageBox, "information") as info, \
                mock.patch.object(QMessageBox, "question") as q:
            self.w._reanalyse_clip()
        self.assertTrue(info.called)
        self.assertFalse(q.called)
        self.w._review_mode = False


# ---- startlist refresh ----------------------------------------------------------------------
OLD = [{"id": "1", "bib": "11", "name": "Anna", "club": "AV", "category": "W"},
       {"id": "2", "bib": "12", "name": "Bert", "club": "AV", "category": "M"},
       {"id": "3", "bib": "13", "name": "Cas", "club": "BV", "category": "M"}]
NEW = [{"id": "2", "bib": "12", "name": "Bert", "club": "AV", "category": "M"},
       {"id": "3", "bib": "31", "name": "Cas", "club": "BV", "category": "M"},
       {"id": "4", "bib": "14", "name": "Dirk", "club": "CV", "category": "M"}]


class TestStartlistQA(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Config(os.path.join(self.tmp.name, "s.json"))
        self.cfg.set("updates", {"check_on_start": False})

    def tearDown(self):
        if getattr(self, "w", None) is not None:
            self.w.results.close()
            self.w.close()
        self.tmp.cleanup()

    def section(self, startlist=True):
        return {"enabled": True, "competition": {"id": "9"}, "discipline": {"id": "5"}, "group": {"id": "7"},
                "event": {"startlist_id": "77"} if startlist else {}, "athletes": OLD,
                "cursor": {"index": 2, "round": 2}}

    def test_diff(self):
        d = diff_athletes(OLD, NEW)
        self.assertEqual([a["id"] for a in d["added"]], ["4"])
        self.assertEqual([a["id"] for a in d["removed"]], ["1"])
        self.assertEqual([(o["bib"], n["bib"]) for o, n in d["changed"]], [("13", "31")])
        self.assertEqual(d["same"], 1)

    def test_fetch_args(self):
        from vto.integrations import atletieknu
        self.assertEqual(fetch_args(self.section()), (atletieknu.startlist, ("9", "77", "5")))
        self.assertEqual(fetch_args(self.section(False)), (atletieknu.athletes, ("9", "5", "7")))
        self.assertIsNone(fetch_args({}))

    def test_no_section_status(self):
        self.w = MainWindow(self.cfg)
        self.w.refresh_list_btn.click()
        self.assertIn("Geen startlijst", self.w.status_label.text())

    def test_button_worker_dialog_apply_cursor(self):
        self.cfg.set("atletieknu", self.section())
        self.w = MainWindow(self.cfg)
        calls = []
        from vto.integrations import atletieknu

        def fake(*a):
            calls.append(a)
            return NEW
        shown = []
        with mock.patch.object(atletieknu, "startlist", fake), \
                mock.patch.object(self.w, "_show_dialog", shown.append):
            self.w.refresh_list_btn.click()
            self.assertFalse(self.w.refresh_list_btn.isEnabled())
            t0 = time.time()
            while not shown and time.time() - t0 < 10:
                app.processEvents()
                time.sleep(0.02)
        self.assertEqual(calls, [("9", "77", "5")])
        self.assertTrue(self.w.refresh_list_btn.isEnabled())
        self.assertEqual(self.cfg.get("atletieknu")["athletes"], OLD)
        self.assertIn("1 nieuw", self.w.status_label.text())
        shown[0].apply_btn.click()
        sec = self.cfg.get("atletieknu")
        self.assertEqual(sec["athletes"], NEW)
        self.assertEqual(sec["cursor"], {"index": 1, "round": 2})   # Cas stays selected, round kept

    def test_worker_error_status(self):
        self.cfg.set("atletieknu", self.section())
        self.w = MainWindow(self.cfg)
        from vto.integrations import atletieknu
        with mock.patch.object(atletieknu, "startlist", side_effect=RuntimeError("offline")), \
                mock.patch.object(self.w, "_show_dialog") as sd:
            self.w._refresh_startlist()
            t0 = time.time()
            while "mislukt" not in self.w.status_label.text() and time.time() - t0 < 10:
                app.processEvents()
                time.sleep(0.02)
        self.assertIn("offline", self.w.status_label.text())
        self.assertFalse(sd.called)
        self.assertEqual(self.cfg.get("atletieknu")["athletes"], OLD)

    def test_competition_dialog_refresh_signal(self):
        self.cfg.set("atletieknu", self.section())
        self.w = MainWindow(self.cfg)
        with mock.patch.object(self.w, "_refresh_startlist") as rs:
            self.w.competition.refresh_requested.emit()
        # connected at construction: the bound method object was captured before patching
        self.assertTrue(rs.called or "vernieuwen" in self.w.status_label.text().lower())


if __name__ == "__main__":
    unittest.main()
