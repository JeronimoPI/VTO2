"""Overrule + Volgende atleet (no skip), live view shows the recording frame, manual lens correction."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from vto.config import Config  # noqa: E402
from vto.core import lens  # noqa: E402
from vto.core.results import VALID  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402
from vto.ui.video_view import VideoView  # noqa: E402
from vto.video.capture import CaptureThread  # noqa: E402

ATHLETES = [{"name": "An", "bib": "1"}, {"name": "Bo", "bib": "2"}, {"name": "Cas", "bib": "3"}]


class _Win(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "s.json")
        self.cfg = Config(self.path)
        self.cfg.set("updates", {"check_on_start": False})
        self.cfg.set("atletieknu", {"enabled": True, "competition": {"name": "M"}, "discipline": {"name": "Ver"},
                                    "group": {"name": "G"}, "athletes": ATHLETES})
        self.wins = []

    def win(self, cfg=None):
        w = MainWindow(cfg or self.cfg)
        w._ndi_started = True
        self.wins.append(w)
        return w

    def tearDown(self):
        for w in self.wins:
            w.results.close()
            w.close()
        self.tmp.cleanup()

    def jump(self, w):
        jid = w.results.add_jump(os.path.join(self.tmp.name, f"j{len(self.wins)}.mp4"), w._current_athlete(),
                                 w._competition_context())
        w._last_recorded_id = jid
        w._current_jump_id = jid
        w._auto_stepped = False
        return jid


class TestOverruleThenNext(_Win):
    def name(self, w):
        return w._athlete_key(w._start_list()[w._cursor()[0]])

    def test_overrule_auto_foul_then_next_goes_to_next_not_second(self):
        w = self.win()
        jid = self.jump(w)
        w.results.set_measurement(jid, -2.0, True)                   # VTO: overtreding
        w._set_verdict(VALID)                                         # operator overrules
        self.assertIn("Bo", self.name(w))
        w._next_athlete()
        self.assertIn("Bo", self.name(w))                             # was: Cas (skipped Bo)
        w._next_athlete()                                             # a second press is a normal step
        self.assertIn("Cas", self.name(w))

    def test_normal_flow_and_manual_pick(self):
        w = self.win()
        self.jump(w)
        w._next_athlete()                                             # no verdict yet: normal step
        self.assertIn("Bo", self.name(w))
        self.jump(w)
        w._set_verdict(VALID)
        self.assertIn("Cas", self.name(w))
        w._on_athlete_picked(0)                                       # operator picks An by hand
        w._next_athlete()
        self.assertIn("Bo", self.name(w))                             # normal step from the picked athlete


class TestLiveShowsRecordingFrame(unittest.TestCase):
    def view(self):
        v = VideoView()
        v.resize(800, 600)
        f = np.zeros((600, 800, 3), np.uint8)
        f[:, 400:] = 200
        v.set_frame(f)
        v.grab()
        return v

    def test_frame_fills_view_outside_hidden(self):
        v = self.view()
        v.set_roi((300, 100, 200, 300))
        img = v.grab().toImage()
        self.assertEqual(v._view_crop(), (300, 100, 200, 300))
        self.assertAlmostEqual(v._base_scale, 2.0)                    # 200x300 fitted into 800x600
        tl, br = v._src_to_widget((300, 100)), v._src_to_widget((500, 400))
        self.assertAlmostEqual(br.y() - tl.y(), 600.0)
        self.assertEqual(img.pixelColor(int(tl.x()) - 5, 300).red(), 0)   # outside the frame: not shown
        self.assertIsNone(v._widget_to_src(QPointF(tl.x() - 5, 300)))      # and not clickable
        self.assertEqual(v._widget_to_src(QPointF(400, 300)), (400.0, 250.0))

    def test_adjusting_and_full_frame_show_everything(self):
        v = self.view()
        v.set_roi((300, 100, 200, 300))
        v.set_roi_edit(True)
        self.assertIsNone(v._view_crop())
        v.set_roi_edit(False)
        v.set_roi((0, 0, 800, 600))
        self.assertIsNone(v._view_crop())
        v.set_roi(None)
        self.assertIsNone(v._view_crop())

    def test_same_measurement_cropped_or_not(self):
        v = self.view()
        ref = v.reference()
        for i, p in {1: (350, 100), 2: (360, 500), 3: (450, 100), 4: (460, 500)}.items():
            ref.set_point(i, p)
        v.set_measure_point((420, 300))
        full = v._measure_cm
        v.set_roi((300, 50, 300, 500))
        v.grab()
        v.set_measure_point((420, 300))
        self.assertEqual(v._measure_cm, full)


def _grid(w=640, h=480):
    img = np.full((h, w, 3), 30, np.uint8)
    for x in range(40, w, 80):
        img[:, x] = 255
    return img


class TestLensCore(unittest.TestCase):
    def test_matches_opencv_model(self):
        c = {"k1": -0.21, "k2": 0.05, "k3": 0.01, "p1": 0.002, "p2": -0.001}
        w, h = 1920, 1080
        K = np.array([[w, 0, (w - 1) / 2], [0, w, (h - 1) / 2], [0, 0, 1]], np.float64)
        m1, m2 = cv2.initUndistortRectifyMap(K, np.array([c["k1"], c["k2"], c["p1"], c["p2"], c["k3"]]), None, K,
                                             (w, h), cv2.CV_32FC1)
        xs, ys = lens.source_coords(np.array([5.0, 960.0, 1900.0]), np.array([7.0, 540.0, 1070.0]), w, h, c)
        np.testing.assert_allclose(xs, m1[[7, 540, 1070], [5, 960, 1900]], atol=1e-3)
        np.testing.assert_allclose(ys, m2[[7, 540, 1070], [5, 960, 1900]], atol=1e-3)

    def test_identity_and_clamping(self):
        f = _grid()
        self.assertTrue(np.array_equal(lens.Corrector().apply(f, None), f))
        self.assertTrue(lens.is_identity(lens.coeffs({"k1": "x"})))
        self.assertEqual(lens.coeffs({"k1": 9, "p1": -9})["k1"], 1.0)
        self.assertEqual(lens.coeffs({"p1": -9})["p1"], -0.05)

    def test_straightens_barrel_distortion(self):
        straight = _grid()
        barrel = lens.Corrector().apply(straight, {"k1": 0.25})       # simulate a barrel-distorted camera
        fixed = lens.Corrector().apply(barrel, {"k1": -0.25, "k2": 0.15})

        def bend(img):                                                # sideways wander of the left line
            xs = [int(np.argmax(img[y, :200, 0] > 128)) for y in (20, 240, 460)]
            return max(xs) - min(xs)
        self.assertGreater(bend(barrel), 8)
        self.assertLess(bend(fixed), bend(barrel) / 3)

    def test_rotation_folded_in_one_pass(self):
        f = _grid()
        from vto.core.roi import rotation_matrix

        rot = cv2.warpAffine(f, np.array(rotation_matrix(3.0, 640, 480), np.float32), (640, 480))
        one = lens.Corrector().apply(f, None, 3.0)                    # rotation only, through the remap path
        self.assertLess(np.abs(one.astype(int) - rot.astype(int)).mean(), 2.0)


class TestLensInCapture(unittest.TestCase):
    def test_live_and_recording_corrected(self):
        cap = CaptureThread({"type": "device", "index": 0})
        cap.set_lens({"k1": -0.2})
        self.assertIsNotNone(cap.lens)
        out = cap._lens.apply(_grid(), cap.lens, cap.rotation)
        self.assertFalse(np.array_equal(out, _grid()))
        cap.set_lens({"k1": 0.0})
        self.assertIsNone(cap.lens)                                   # all zero: no work at all
        cap.set_lens(None)
        self.assertIsNone(cap.lens)


class TestLensSettings(_Win):
    def test_profiles_per_camera_live_preview_and_restore(self):
        w = self.win()
        page = w.lens_page
        tabs = [w.settings.tabs.tabText(i) for i in range(w.settings.tabs.count())]
        self.assertIn("Lens", tabs)
        self.assertFalse(page.spins["k1"].isEnabled())                # 'Geen correctie': nothing to edit
        sent = []
        page.values_changed.connect(sent.append)
        self.assertTrue(page.new_profile("Zoom 4 mm"))
        page.spins["k1"].setValue(-0.123)
        page.spins["p2"].setValue(0.0021)
        self.assertEqual(sent[-1]["k1"], -0.123)                      # live preview value
        key = w._roi_key()
        self.assertEqual(self.cfg.get("lens_by_source")[key]["active"], "Zoom 4 mm")
        self.assertEqual(self.cfg.get("lens_by_source")[key]["profiles"]["Zoom 4 mm"]["p2"], 0.0021)
        page.sliders["k2"].setValue(500)                              # slider also works (half way = 0.5)
        self.assertAlmostEqual(page.spins["k2"].value(), 0.5)
        self.assertFalse(page.new_profile("Zoom 4 mm"))
        w2 = self.win(Config(self.path))                              # restart: same camera, same profile
        w2._apply_source_geometry()
        self.assertEqual(w2.lens_page.current()["k1"], -0.123)
        page.select("Geen correctie")
        self.assertIsNone(sent[-1])                                   # correction off at once
        self.assertIn("Zoom 4 mm", self.cfg.get("lens_by_source")[key]["profiles"])   # profile kept

    def test_other_camera_has_its_own_profiles(self):
        w = self.win()
        w.lens_page.new_profile("Cam A lens")
        w.lens_page.spins["k1"].setValue(-0.3)
        store = self.cfg.get("lens_by_source")
        store["device:1"] = {"active": "", "profiles": {"Cam B lens": {"k1": 0.1}}}
        self.cfg.set("lens_by_source", store)
        w.lens_page.set_source("Capture #1", store["device:1"])
        self.assertIsNone(w.lens_page.current())
        self.assertEqual(w.lens_page.profile_combo.count(), 2)        # Geen correctie + Cam B lens

    def test_grid_screen_only(self):
        v = VideoView()
        v.resize(400, 300)
        v.set_frame(np.zeros((300, 400, 3), np.uint8))
        v.set_grid(True)
        screen = v.grab().toImage()
        self.assertGreater(screen.pixelColor(int(400 * 6 / 12), 150).blue(), 40)
        self.assertEqual(v.snapshot_view().pixelColor(int(400 * 6 / 12), 150).blue(), 0)


if __name__ == "__main__":
    unittest.main()
