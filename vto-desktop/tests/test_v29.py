"""v0.5: sequential 10-point calibration, shared plumb-line lens model, global correction,
coordinate engine, per-clip calibration versions, viewing modes, startlist refresh."""
import os
import sys
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from vto.config import Config  # noqa: E402
from vto.core import calib, coords  # noqa: E402
from vto.core import roi as roi_core  # noqa: E402
from vto.core.autodetect import find_shoe_tip  # noqa: E402
from vto.core.coords import CoordEngine  # noqa: E402
from vto.core.reference import Reference  # noqa: E402
from vto.ui.calib_panel import CalibPanel  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402
from vto.ui.startlist_refresh import StartlistDiffDialog, apply_refresh, diff_athletes, keep_cursor  # noqa: E402
from vto.ui.video_view import VideoView  # noqa: E402
from vto.video.capture import CaptureThread, CorrectedFrames  # noqa: E402

W, H = 1280, 720
ZERO_C = [(140 + i * 250, 600 - i * 6) for i in range(5)]     # straight lines in the corrected image
REF_C = [(170 + i * 235, 330 - i * 5) for i in range(5)]


def _lines(k1, k2=0.0, noise=0.15, rot=0.0):
    e = CoordEngine(W, H, k1, k2, rot)
    rng = np.random.default_rng(5)
    z = e.corr_to_orig(ZERO_C) + rng.normal(0, noise, (5, 2))
    r = e.corr_to_orig(REF_C) + rng.normal(0, noise, (5, 2))
    return {i + 1: tuple(p) for i, p in enumerate(z)}, {i + 1: tuple(p) for i, p in enumerate(r)}


def _straightness(pts):
    return float(np.abs(calib._line_residuals(np.asarray(pts, float))).max())


class TestSequentialPlacement(unittest.TestCase):
    def setUp(self):
        self.v = VideoView()
        self.v.resize(W, H)
        self.v.set_frame(np.zeros((H, W, 3), np.uint8))
        self.v.grab()

    def test_zero_then_reference_order_and_generation(self):
        v = self.v
        v.begin_calibration()
        self.assertEqual(v.calib_active(), ("zero", 1))
        v.calib_place((100, 500))
        self.assertEqual(v.calib_active(), ("zero", 5))               # next point selected automatically
        v.calib_place((1100, 480))
        pts = v.calib_lines()["zero"].points
        self.assertEqual(pts[3], (600.0, 490.0))                      # midpoint on the straight line
        self.assertEqual(v.calib_active(), ("zero", 3))
        v.calib_move(3, (600, 470))                                   # operator drags N3 to the real line
        v.calib_confirm_centre()
        pts = dict(v.calib_lines()["zero"].points)
        for i, t in ((2, 0.25), (4, 0.75)):                          # N2 / N4 on the guide parabola
            chord = np.array([100 + t * 1000, 500 - t * 20])
            self.assertAlmostEqual(np.hypot(*(np.array(pts[i]) - chord)), 20 * 4 * t * (1 - t) * (1000 / np.hypot(1000, 20)), delta=0.6)
        v.calib_select("zero", 4)
        v.calib_nudge(0.25, -1)
        self.assertAlmostEqual(v.calib_lines()["zero"].points[4][0] - pts[4][0], 0.25)
        self.assertTrue(v.calib_lines()["zero"].complete())
        v.calib_select("ref", 1)
        v.calib_place((140, 250))
        v.calib_place((1060, 240))
        self.assertEqual(v.calib_lines()["ref"].points[3], (600.0, 245.0))
        self.assertEqual(v.calib_lines()["ref"].next_index(), 2)
        v.grab()                                                      # red / blue drawing works

    def test_undo_redo_and_resets(self):
        v = self.v
        v.begin_calibration()
        v.calib_place((100, 500))
        v.calib_place((1100, 480))
        v.calib_move(3, (600, 470))
        self.assertTrue(v.calib_undo())
        self.assertEqual(v.calib_lines()["zero"].points[3], (600.0, 490.0))
        self.assertTrue(v.calib_redo())
        self.assertEqual(v.calib_lines()["zero"].points[3], (600.0, 470.0))
        v.calib_reset_point()                                         # N3 back to the middle of N1-N5
        self.assertEqual(v.calib_lines()["zero"].points[3], (600.0, 490.0))
        v.calib_reset_line()
        self.assertEqual(v.calib_lines()["zero"].points, {})
        v.calib_place((1, 1))
        v.calib_reset_all()
        self.assertEqual(v.calib_lines()["zero"].points, {})

    def test_panel_steps_prev_next_and_apply(self):
        v = self.v
        z, r = _lines(-0.12)
        p = CalibPanel(v, lambda: (W, H))
        got = []
        p.applied.connect(got.append)
        p.start()
        self.assertFalse(p.buttons["next"].isEnabled())               # N1 and N5 first
        v.calib_place(z[1])
        v.calib_place(z[5])
        self.assertTrue(p.buttons["next"].isEnabled())
        p._on_next()
        v.calib_move(3, z[3])
        p._on_next()                                                   # N3 confirmed -> N2 / N4 generated
        self.assertEqual(p.step, 2)
        v.calib_move(2, z[2])
        v.calib_move(4, z[4])
        p._on_prev()
        self.assertEqual(p.step, 1)
        self.assertEqual(v.calib_lines()["zero"].points[2], tuple(map(float, z[2])))   # kept, re-editable
        p._on_next()
        p._on_next()                                                   # zero line confirmed
        self.assertEqual(v.calib_active()[0], "ref")
        v.calib_place(r[1])
        v.calib_place(r[5])
        p._on_next()
        v.calib_move(3, r[3])
        p._on_next()
        v.calib_move(2, r[2])
        v.calib_move(4, r[4])
        p._on_next()
        self.assertEqual(p.step, 6)
        self.assertTrue(p.buttons["apply"].isEnabled())
        self.assertIn("Nullijn afwijking", p.quality.text())
        p._on_apply()
        self.assertAlmostEqual(got[0]["k1"], -0.12, delta=0.01)
        self.assertFalse(v.calibrating())


class TestSolver(unittest.TestCase):
    def test_barrel_pincushion_zero(self):
        for k1, kind in ((-0.15, "barrel"), (0.1, "pincushion"), (0.0, "geen")):
            z, r = _lines(k1)
            s = calib.solve(z, r, W, H)
            self.assertAlmostEqual(s["k1"], k1, delta=0.008)
            self.assertEqual(s["k2"], 0.0)                            # no K2 for a pure K1 lens (no overfit)
            self.assertIn(kind, s["kind"])
            self.assertEqual(s["status"], "ok")
            self.assertLess(s["rms_after"], 0.4)
            if k1:
                self.assertGreater(s["rms_before"], 3 * s["rms_after"])

    def test_underdetermined_and_prior(self):
        e = CoordEngine(W, H, -0.1)
        z = {i + 1: tuple(p) for i, p in enumerate(e.corr_to_orig([(600 + i * 20, 360 + i) for i in range(5)]))}
        r = {i + 1: tuple(p) for i, p in enumerate(e.corr_to_orig([(600 + i * 20, 330 + i) for i in range(5)]))}
        s = calib.solve(z, r, W, H)
        self.assertEqual(s["status"], "onbetrouwbaar")
        self.assertFalse(calib.usable(s))
        self.assertTrue(s["reasons"])
        s2 = calib.solve(z, r, W, H, prior={"status": "ok", "k1": -0.09, "k2": 0.0})
        self.assertEqual(s2["status"], "bestaand profiel")
        self.assertEqual(s2["k1"], -0.09)

    def test_implausible_rejected(self):
        self.assertTrue(calib._plausible(W, H, -0.2, 0.0)[0])
        ok, why = calib._plausible(W, H, -1.5, 0.0)          # would fold the image
        self.assertFalse(ok)
        self.assertTrue(why)


class TestCoordEngine(unittest.TestCase):
    def test_forward_inverse_and_maps_agree(self):
        e = CoordEngine(W, H, -0.14, 0.03, 1.5)
        p = np.array([[5.0, 7.0], [640.0, 360.0], [1270.0, 700.0], [300.5, 80.25]])
        self.assertLess(np.abs(e.orig_to_corr(e.corr_to_orig(p)) - p).max(), 1e-6)
        img = np.zeros((H, W), np.uint8)
        src = (1100.0, 150.0)
        cv2.circle(img, (int(src[0]), int(src[1])), 3, 255, -1)
        out = e.correct(img)
        ys, xs = np.nonzero(out > 128)
        self.assertLess(np.hypot(xs.mean() - e.point_o2c(src)[0], ys.mean() - e.point_o2c(src)[1]), 0.8)

    def test_polyline_and_roi(self):
        e = CoordEngine(W, H, -0.2)
        line = e.polyline_c2o([(0, 100), (W - 1, 100)], 8.0)
        self.assertGreater(len(line), 100)                            # the whole curve, not two endpoints
        self.assertGreater(_straightness(line), 5.0)                   # straight corrected = curved original
        roi = (200, 100, 400, 300)
        same = CoordEngine(W, H, -0.2).remap_roi(roi, CoordEngine(W, H, -0.2))
        self.assertLessEqual(max(abs(a - b) for a, b in zip(same, roi)), 1)
        new = CoordEngine(W, H, 0.0).remap_roi(roi, e)
        self.assertNotEqual(new, roi)
        self.assertEqual(list(e.from_roi(e.to_roi([(250, 150)], roi), roi)[0]), [250.0, 150.0])


class TestGlobalCorrection(unittest.TestCase):
    def test_whole_image_straight_not_only_the_two_lines(self):
        k1 = -0.16
        e = CoordEngine(W, H, k1)
        straight = np.zeros((H, W), np.uint8)
        for y in (40, 200, 520, 690):                                  # lines far from the calibration lines
            cv2.line(straight, (0, y), (W - 1, y), 255, 3)
        camera = cv2.remap(straight, *[m.astype(np.float32) for m in e.inverse_maps()], cv2.INTER_LINEAR)
        z, r = _lines(k1, noise=0.1)
        s = calib.solve(z, r, W, H)
        fixed = CoordEngine(W, H, s["k1"], s["k2"]).correct(camera)
        for y in (40, 200, 690):
            cols = [x for x in range(60, W - 60, 40)]
            rows = [np.argmax(fixed[max(0, y - 15):y + 15, x]) + max(0, y - 15) for x in cols]
            self.assertLessEqual(max(rows) - min(rows), 2, y)
            raw = [np.argmax(camera[max(0, y - 40):y + 40, x]) for x in cols]
            if y != 200:
                self.assertGreater(max(raw) - min(raw), 4)

    def test_live_performance(self):
        cap = CaptureThread({"type": "device", "index": 0})
        for (w, h), limit in (((1920, 1080), 40.0), ((3840, 2160), 160.0)):
            cap.lens = CoordEngine(w, h, -0.1).lens_values()
            f = np.random.default_rng(0).integers(0, 255, (h, w, 3), np.uint8)
            cap.corrected(f)                                           # table built once
            t0 = time.perf_counter()
            for _ in range(10):
                cap.corrected(f)
            ms = (time.perf_counter() - t0) * 100
            print(f"\n[perf] correction {w}x{h}: {ms:.1f} ms per shown frame")
            self.assertLess(ms, limit)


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
        self.w.results.close()
        self.w.close()
        self.tmp.cleanup()

    def calibrate(self, k1):
        z, r = _lines(k1)
        res = calib.solve(z, r, W, H)
        res.update(zero={str(k): list(v) for k, v in z.items()}, ref={str(k): list(v) for k, v in r.items()})
        self.w._on_calibration_done(res)
        return res


class TestWindowCalibration(_Win):
    def test_apply_reference_versions_and_alignment(self):
        res = self.calibrate(-0.12)
        cal = self.w._current_calibration()
        self.assertEqual(cal["version"], 1)
        e = self.w._live_engine()
        self.assertAlmostEqual(e.k1, res["k1"])
        ref = self.w.video.reference()
        self.assertLess(np.hypot(*np.subtract(ref.points[1], ZERO_C[0])), 1.0)     # N1 in corrected pixels
        self.assertLess(np.hypot(*np.subtract(ref.points[3], REF_C[0])), 1.0)      # R end on N1's side
        mid = e.point_o2c(res["zero"]["3"] if "3" in res["zero"] else _lines(-0.12)[0][3])
        self.assertLess(abs(ref.signed_cm(mid)), 0.15)                # take-off line through the real N3
        self.calibrate(-0.12)
        self.assertEqual(self.w._current_calibration()["version"], 2)

    def test_reference_order_swapped_when_r_clicked_reversed(self):
        z, r = _lines(-0.1)
        cal = {"zero": z, "ref": {1: r[5], 2: r[4], 3: r[3], 4: r[2], 5: r[1]}}
        pts = coords.reference_points(cal, CoordEngine(W, H, -0.1))
        self.assertLess(np.hypot(*np.subtract(pts[3], REF_C[0])), 1.0)

    def test_roi_follows_calibration_change(self):
        self.w._set_roi((300, 200, 500, 300))
        self.calibrate(-0.15)
        self.assertNotEqual(tuple(self.w._live_roi), (300, 200, 500, 300))

    def test_atomic_version_commit(self):
        class Cap:
            lens, lens_ms = None, 0.0

            def __init__(s):
                s.set = []

            def isRunning(s):
                return True

            def set_calibration(s, e):
                s.set.append(e)

            def stop(s):
                pass

            def wait(s, _t=0):
                return True
        self.w.capture = Cap()
        before = self.w.video.reference().to_dict()
        self.calibrate(-0.1)
        self.assertEqual(self.w.video.reference().to_dict(), before)   # overlays wait for the frame ...
        self.w._on_calibration_applied(99)                             # ... of THIS version only
        self.assertEqual(self.w.video.reference().to_dict(), before)
        self.w._pending_engine = (1, Reference.from_dict({"points": {"1": [1, 1]}}), None) if False else self.w._pending_engine
        self.calibrate(-0.1)
        v = self.w._pending_engine[0]
        self.w._on_calibration_applied(v)
        self.assertNotEqual(self.w.video.reference().to_dict(), before)
        self.w.capture = None

    def test_overlay_layer_on_original_no_double_correction(self):
        self.calibrate(-0.15)
        v = self.w.video
        v.resize(W, H)
        corr = np.zeros((H, W, 3), np.uint8)
        v.set_frame(corr)
        e = self.w._live_engine()
        cam = np.full((H, W, 3), 60, np.uint8)
        v.set_original(cam, e, None)
        layer = v.overlay_layer()
        ys, xs = np.nonzero(layer[..., 3] > 200)
        self.assertTrue(len(xs))
        warped = e.to_original_layer(layer)
        ys2, xs2 = np.nonzero(warped[..., 3] > 120)
        # a pixel of the null line in the corrected layer lies, in the original, at corr_to_orig of it
        i = len(xs) // 2
        o = e.point_c2o((xs[i], ys[i]))
        d = np.hypot(xs2 - o[0], ys2 - o[1]).min()
        self.assertLess(d, 1.5)
        for mode in ("orig_ov", "orig", "side", "slider", "corr", "corr_ov"):
            v.set_view_mode(mode)
            v.grab()
        a, b = (v.set_view_mode("orig_ov"), v.composite_images())[1]
        self.assertFalse(np.array_equal(a, cam))                       # overlay drawn on the original
        v.set_view_mode("orig")
        self.assertTrue(np.array_equal(v.composite_images()[0], cam))  # original untouched without overlay

    def test_backward_compatible_without_calibration(self):
        e = self.w._live_engine()
        self.assertTrue(e.identity_lens())
        self.assertIsNone(self.w._current_calibration())


class TestRecordingAndReplay(_Win):
    def test_both_clips_meta_historical_and_reanalysis(self):
        self.calibrate(-0.12)
        e = self.w._live_engine()
        cap = CaptureThread({"type": "device", "index": 0})
        cap._engine = e
        cap.lens = e.lens_values()
        cam = [np.random.default_rng(i).integers(0, 255, (H, W, 3), np.uint8) for i in range(6)]
        path = os.path.join(self.tmp.name, "jump.mp4")
        saved = []
        cap.recording_saved.connect(saved.append)
        cap.start_recording(path, meta=self.w._recording_calibration_meta())
        cap._record_frames = [(i * 8_000_000, f) for i, f in enumerate(cam)]
        cap._record_roi = (100, 80, 640, 360)
        with cap._lock:
            cap._finish_recording()
        t0 = time.time()
        while not saved and time.time() - t0 < 20:
            app.processEvents()
            time.sleep(0.05)
        clip = saved[0]
        meta = roi_core.read_meta(clip)
        self.assertEqual(meta["calibration"]["version"], 1)
        cam_path = os.path.join(os.path.dirname(clip), meta["camera_original"])
        self.assertTrue(os.path.isfile(cam_path))
        live_ref = self.w.video.reference().points
        stored = meta["calibration"]["reference"]["points"]
        self.assertAlmostEqual(stored["1"][0], live_ref[1][0] - 100, places=6)  # in clip pixels
        self.assertEqual(len(CorrectedFrames(cam, e, 0.0, (100, 80, 640, 360))), 6)
        one = CorrectedFrames(cam, e, 0.0, (100, 80, 640, 360))[0]
        self.assertTrue(np.array_equal(one, e.correct(cam[0])[80:440, 100:740]))   # one remap only
        self.calibrate(-0.05)                                          # later calibration ...
        self.assertEqual(self.w._clip_reference(clip).points[1], tuple(stored["1"]))   # ... history unchanged
        self.w._clip_path = clip
        self.w._review_mode = True
        self.w._clip_index = 0
        from unittest import mock
        from PySide6.QtWidgets import QMessageBox
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
                mock.patch.object(self.w, "_load_clip", lambda p: None):
            self.w._reanalyse_clip()
        meta2 = roi_core.read_meta(clip)
        self.assertEqual(meta2["calibration"]["version"], 2)
        self.assertEqual(meta2["calibration"]["reanalysis"]["from_version"], 1)
        self.w._review_mode = False


class TestDetectionOnCorrectedImage(unittest.TestCase):
    def test_shoe_tip_found_at_mapped_position(self):
        e = CoordEngine(W, H, -0.12)
        ref = Reference()
        for i, p in {1: ZERO_C[0], 2: ZERO_C[4], 3: REF_C[0], 4: REF_C[4]}.items():
            ref.set_point(i, p)
        bg_c = np.full((H, W, 3), 150, np.uint8)
        shoe_c = bg_c.copy()
        cv2.rectangle(shoe_c, (560, 470), (620, 588), (10, 10, 10), -1)
        inv = [m.astype(np.float32) for m in e.inverse_maps()]
        bg_o, shoe_o = (cv2.remap(x, *inv, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) for x in (bg_c, shoe_c))
        tip = find_shoe_tip(e.correct(shoe_o), e.correct(bg_o), ref)
        self.assertIsNotNone(tip)
        self.assertLess(abs(ref.signed_cm(tip) - ref.signed_cm((590, 588))), 1.5)


class TestStartlistRefresh(unittest.TestCase):
    OLD = [{"id": "1", "name": "An", "bib": "11"}, {"id": "2", "name": "Bo", "bib": "12"}, {"id": "3", "name": "Cas", "bib": "13"}]
    NEW = [{"id": "1", "name": "An", "bib": "11"}, {"id": "3", "name": "Cas", "bib": "31"}, {"id": "4", "name": "Dirk", "bib": "14"}]

    def test_diff_and_cursor(self):
        d = diff_athletes(self.OLD, self.NEW)
        self.assertEqual([a["name"] for a in d["added"]], ["Dirk"])
        self.assertEqual([a["name"] for a in d["removed"]], ["Bo"])
        self.assertEqual([(o["bib"], n["bib"]) for o, n in d["changed"]], [("13", "31")])
        self.assertEqual(d["same"], 1)
        self.assertEqual(keep_cursor(self.OLD, self.NEW, 2), 1)       # Cas stays selected
        self.assertEqual(keep_cursor(self.OLD, self.NEW, 1), 1)       # Bo withdrew: same position
        sec = apply_refresh({"athletes": self.OLD, "cursor": {"index": 2, "round": 3}}, self.NEW)
        self.assertEqual(sec["cursor"], {"index": 1, "round": 3})

    def test_dialog_only_applies_on_confirm(self):
        d = diff_athletes(self.OLD, self.NEW)
        dlg = StartlistDiffDialog(d, self.NEW)
        got = []
        dlg.apply_requested.connect(got.append)
        self.assertEqual(set(dlg.lists), {"added", "removed", "changed"})
        dlg.reject()
        self.assertEqual(got, [])
        dlg.apply_btn.click()
        self.assertEqual(got, [self.NEW])
        same = StartlistDiffDialog(diff_athletes(self.OLD, self.OLD), self.OLD)
        self.assertFalse(same.apply_btn.isEnabled())

    def test_window_refresh_flow(self):
        tmp = tempfile.TemporaryDirectory()
        cfg = Config(os.path.join(tmp.name, "s.json"))
        cfg.set("updates", {"check_on_start": False})
        cfg.set("atletieknu", {"enabled": True, "competition": {"id": "9", "name": "M"},
                               "discipline": {"id": "5", "name": "Ver"}, "group": {"id": "7", "name": "A"},
                               "event": {"startlist_id": "7", "time": "10:00"}, "athletes": self.OLD,
                               "cursor": {"index": 2, "round": 1}})
        w = MainWindow(cfg)
        from unittest import mock
        with mock.patch.object(w, "_show_dialog", lambda d: None):
            w._on_startlist_refreshed(self.NEW, "")
        self.assertEqual(len(cfg.get("atletieknu")["athletes"]), 3)
        self.assertEqual(cfg.get("atletieknu")["athletes"], self.OLD)  # nothing applied yet
        w._startlist_dialog.apply_btn.click()
        self.assertEqual(cfg.get("atletieknu")["athletes"], self.NEW)
        self.assertEqual(w.athlete_combo.currentIndex(), 1)
        w._on_startlist_refreshed(None, "netwerkfout")
        w.results.close()
        w.close()
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
