"""QA (iteration 14) for v23: overrule + Volgende atleet, live view cropped to ROI, manual lens correction."""
import os
import sys
import tempfile
import threading
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from vto.config import Config  # noqa: E402
from vto.core import lens  # noqa: E402
from vto.core.results import FOUL, VALID  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402
from vto.ui.video_view import VideoView  # noqa: E402
from vto.video import capture as capture_mod  # noqa: E402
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
        self.n = 0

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
        self.n += 1
        jid = w.results.add_jump(os.path.join(self.tmp.name, f"j{self.n}.mp4"), w._current_athlete(),
                                 w._competition_context())
        w._last_recorded_id = jid
        w._current_jump_id = jid
        w._auto_stepped = False
        return jid

    def cur(self, w):
        return w._athlete_key(w._start_list()[w._cursor()[0]])


# ---- (2) overrule + Volgende atleet --------------------------------------------------------
class TestOverruleQA(_Win):
    def test_customer_case_via_button(self):
        w = self.win()
        jid = self.jump(w)
        w.results.set_measurement(jid, -2.0, True)
        w._set_verdict(VALID)
        self.assertIn("Bo", self.cur(w))
        w.next_athlete_btn.click()
        self.assertIn("Bo", self.cur(w))
        w.next_athlete_btn.click()
        self.assertIn("Cas", self.cur(w))

    def test_shortcut_n_after_overrule(self):
        from PySide6.QtTest import QTest

        w = self.win()
        w.show()
        w.activateWindow()
        QTest.qWaitForWindowActive(w, 2000)
        jid = self.jump(w)
        w.results.set_measurement(jid, -2.0, True)
        w._set_verdict(VALID)
        w.video.setFocus()
        QTest.keyClick(w.video, Qt.Key_N)
        app.processEvents()
        self.assertIn("Bo", self.cur(w))
        QTest.keyClick(w.video, Qt.Key_N)
        app.processEvents()
        self.assertIn("Cas", self.cur(w))

    def test_foul_verdict_path(self):
        w = self.win()
        jid = self.jump(w)
        w.results.set_measurement(jid, 3.0, False)            # VTO says valid, operator says foul
        w._set_verdict(FOUL)
        self.assertIn("Bo", self.cur(w))
        w._next_athlete()
        self.assertIn("Bo", self.cur(w))
        w._next_athlete()
        self.assertIn("Cas", self.cur(w))

    def test_changing_verdict_twice_does_not_step_again(self):
        w = self.win()
        jid = self.jump(w)
        w.results.set_measurement(jid, -2.0, True)
        w._set_verdict(FOUL)
        w._set_verdict(VALID)                                  # operator changes his mind
        self.assertIn("Bo", self.cur(w))
        w._next_athlete()
        self.assertIn("Bo", self.cur(w))

    def test_next_leaves_review_mode(self):
        w = self.win()
        jid = self.jump(w)
        w._set_verdict(VALID)
        w.mode_btn.setChecked(True)
        w._next_athlete()
        self.assertFalse(w.mode_btn.isChecked())
        self.assertIn("Bo", self.cur(w))

    def test_wrap_to_next_round(self):
        w = self.win()
        w.athlete_combo.setCurrentIndex(2)                      # Cas (as the operator does in the combo)
        w._on_athlete_picked(2)
        jid = self.jump(w)
        w._set_verdict(VALID)
        self.assertEqual(w._cursor(), (0, 2))
        w._next_athlete()
        self.assertEqual(w._cursor(), (0, 2))                   # stays An, round 2
        w._next_athlete()
        self.assertEqual(w._cursor(), (1, 2))

    def test_new_recording_resets_flag(self):
        w = self.win()
        jid = self.jump(w)
        w._set_verdict(VALID)
        self.assertTrue(w._auto_stepped)
        clip = os.path.join(self.tmp.name, "rec.mp4")
        vw = cv2.VideoWriter(clip, cv2.VideoWriter_fourcc(*"mp4v"), 25, (160, 120))
        for _ in range(5):
            vw.write(np.zeros((120, 160, 3), np.uint8))
        vw.release()
        w.analysis.values = lambda: {"auto_after_record": False}
        w._load_clip = lambda _p: None                          # no modal if this OS can't write mp4v
        w._on_recording_saved(clip)
        self.assertFalse(w._auto_stepped)
        w._next_athlete()                                       # no verdict on Bo's jump: normal step
        self.assertIn("Cas", self.cur(w))

    def test_manual_pick_after_auto_step(self):
        w = self.win()
        self.jump(w)
        w._set_verdict(VALID)                                   # -> Bo, flag set
        w._on_athlete_picked(2)                                 # operator picks Cas
        w._next_athlete()
        self.assertEqual(w._cursor()[0], 0)                     # Cas -> An (normal step)


# ---- (1) live view shows only the recording frame ------------------------------------------
class TestCropQA(_Win):
    def view(self):
        v = VideoView()
        v.resize(800, 600)
        f = np.zeros((600, 800, 3), np.uint8)
        f[:, 400:] = 200
        v.set_frame(f)
        v.grab()
        return v

    def test_roi_label_not_drawn_and_grid_inside_crop(self):
        v = self.view()
        v.set_roi((300, 100, 200, 300))
        v.set_grid(True)
        img = v.grab().toImage()
        tl = v._src_to_widget((300, 100))
        self.assertEqual(img.pixelColor(int(tl.x()) - 3, 50).blue(), 0)   # no grid outside the crop
        self.assertEqual(img.pixelColor(int(tl.x()) - 3, 300).blue(), 0)

    def test_zoom_and_pan_clamped_to_crop(self):
        v = self.view()
        v.set_roi((300, 100, 200, 300))
        v.grab()
        v._zoom = 4.0
        v._view_cx, v._view_cy = 0.0, 0.0
        v.grab()
        self.assertGreaterEqual(v._view_cx, 300.0)
        self.assertGreaterEqual(v._view_cy, 100.0)

    def test_main_window_review_not_cropped(self):
        w = self.win()
        f = np.zeros((600, 800, 3), np.uint8)
        w.video.set_frame(f)
        w._roi_size = (800, 600)
        w._set_roi((100, 100, 300, 300))
        self.assertEqual(w.video._view_crop(), (100, 100, 300, 300))
        w.roi_edit_btn.setChecked(True)
        self.assertIsNone(w.video._view_crop())                 # editing: full source visible
        w.roi_edit_btn.setChecked(False)
        self.assertEqual(w.video._view_crop(), (100, 100, 300, 300))
        w._review_mode = True
        w._set_roi((100, 100, 300, 300), save=False)
        self.assertIsNone(w.video._view_crop())
        w._review_mode = False

    def test_snapshot_full_in_crop_mode(self):
        """'Foto > Volledig beeld' in live with a ROI must still be the whole frame at source resolution."""
        v = self.view()
        f = np.zeros((600, 800, 3), np.uint8)
        f[:, :, 2] = (np.arange(800) * 255 // 800).astype(np.uint8)[None, :]
        v.set_frame(f)
        v.grab()
        v.set_roi((300, 100, 200, 300))
        v.grab()
        img = v.snapshot_full()
        self.assertEqual((img.width(), img.height()), (800, 600))
        for x in (50, 310, 450, 700):                            # same pixel as the source frame
            self.assertLess(abs(img.pixelColor(x, 300).red() - int(f[300, x, 2])), 6, f"x={x}")


# ---- (3) lens correction -------------------------------------------------------------------
def _grid(w=640, h=480):
    img = np.full((h, w, 3), 30, np.uint8)
    for x in range(40, w, 80):
        img[:, x] = 255
    for y in range(40, h, 80):
        img[y, :] = 255
    return img


class TestLensQA(unittest.TestCase):
    def test_coeffs_sanitize(self):
        c = lens.coeffs({"k1": float("nan"), "k2": float("inf"), "k3": None, "p1": "0.01", "zz": 5})
        self.assertEqual(c, {"k1": 0.0, "k2": 0.0, "k3": 0.0, "p1": 0.01, "p2": 0.0})
        self.assertTrue(lens.is_identity(None))
        self.assertFalse(lens.is_identity({"p2": 0.0001}))

    def test_straighten_both_axes(self):
        straight = _grid()
        barrel = lens.Corrector().apply(straight, {"k1": 0.25})
        fixed = lens.Corrector().apply(barrel, {"k1": -0.25, "k2": 0.15})

        def bend_v(img):
            xs = [int(np.argmax(img[y, :200, 0] > 128)) for y in (20, 240, 460)]
            return max(xs) - min(xs)

        def bend_h(img):
            ys = [int(np.argmax(img[:200, x, 0] > 128)) for x in (20, 320, 620)]
            return max(ys) - min(ys)
        self.assertGreater(bend_v(barrel), 8)
        self.assertLess(bend_v(fixed), bend_v(barrel) / 3)
        self.assertLess(bend_h(fixed), max(3, bend_h(barrel) / 3))

    def test_lens_plus_rotation_equals_sequential(self):
        from vto.core.roi import rotation_matrix

        f = _grid()
        c = {"k1": -0.2}
        seq = cv2.warpAffine(lens.Corrector().apply(f, c), np.array(rotation_matrix(4.0, 640, 480), np.float32),
                             (640, 480))
        one = lens.Corrector().apply(f, c, 4.0)
        self.assertLess(np.abs(one.astype(int) - seq.astype(int)).mean(), 3.0)

    def test_cache_rebuilds_only_on_change(self):
        cor = lens.Corrector()
        f = _grid()
        cor.apply(f, {"k1": -0.1})
        maps = cor._maps
        cor.apply(f, {"k1": -0.1})
        self.assertIs(cor._maps, maps)
        cor.apply(f, {"k1": -0.11})
        self.assertIsNot(cor._maps, maps)
        cor.apply(_grid(320, 240), {"k1": -0.11})
        self.assertEqual(cor._maps[0].shape[:2], (240, 320))

    def test_latency_same_as_rotation_only(self):
        cv2.setNumThreads(2)
        from vto.core.roi import rotation_matrix

        f = np.random.randint(0, 255, (1080, 1920, 3), np.uint8)
        M = np.array(rotation_matrix(1.5, 1920, 1080), np.float32)
        cor = lens.Corrector()
        c = {"k1": -0.2, "k2": 0.05, "k3": 0.0, "p1": 0.001, "p2": 0.0}
        cor.apply(f, c, 1.5)                                    # build maps once
        def t(fn, n=30):
            t0 = time.perf_counter()
            for _ in range(n):
                fn()
            return (time.perf_counter() - t0) / n * 1000
        rot = t(lambda: cv2.warpAffine(f, M, (1920, 1080), flags=cv2.INTER_LINEAR))
        rem = t(lambda: cor.apply(f, c, 1.5))
        t0 = time.perf_counter()
        lens.build_maps(1920, 1080, c, 1.5)
        build = (time.perf_counter() - t0) * 1000
        print(f"1080p warpAffine {rot:.2f} ms, lens+rot remap {rem:.2f} ms, map build {build:.0f} ms")
        self.assertLess(rem, rot * 1.6 + 1.0)


class _FakeSource:
    fps = 30.0
    mode_text = "fake"

    def __init__(self):
        self.n = 0

    def open(self):
        pass

    def read(self):
        self.n += 1
        time.sleep(0.005)
        return True, _grid()

    def release(self):
        pass


class TestCaptureLoopQA(unittest.TestCase):
    def test_loop_applies_lens_to_buffer_and_live(self):
        orig = capture_mod.create_source
        capture_mod.create_source = lambda spec: _FakeSource()
        try:
            cap = CaptureThread({"type": "device", "index": 0})
            cap.set_lens({"k1": -0.25})
            cap.set_rotation(2.0)
            th = threading.Thread(target=cap.run, daemon=True)
            th.start()
            time.sleep(0.4)
            cap.stop()
            th.join(2)
        finally:
            capture_mod.create_source = orig
        self.assertTrue(cap._buffer)
        frame = cap._buffer[-1][1]
        expect = lens.Corrector().apply(_grid(), {"k1": -0.25}, 2.0)
        self.assertTrue(np.array_equal(frame, expect))           # pre-roll/recording frame corrected
        self.assertTrue(np.array_equal(cap._latest._frame if cap._latest._frame is not None else frame, expect))
        self.assertGreater(cap.lens_ms, 0.0)


class TestLensPageQA(_Win):
    def test_reset_delete_and_disabled_state(self):
        w = self.win()
        page = w.lens_page
        sent = []
        page.values_changed.connect(sent.append)
        self.assertFalse(page.reset_btn.isEnabled())
        self.assertFalse(page.delete_btn.isEnabled())
        self.assertFalse(page.sliders["k1"].isEnabled())
        page.new_profile("TEST_lens")
        page.spins["k1"].setValue(-0.3)
        page.reset_btn.click()
        self.assertEqual(page.current()["k1"], 0.0)
        self.assertEqual(sent[-1]["k1"], 0.0)
        self.assertEqual(self.cfg.get("lens_by_source")[w._roi_key()]["profiles"]["TEST_lens"]["k1"], 0.0)
        page.delete_btn.click()
        self.assertIsNone(sent[-1])
        self.assertNotIn("TEST_lens", self.cfg.get("lens_by_source")[w._roi_key()]["profiles"])
        self.assertFalse(page.new_profile("  "))
        self.assertFalse(page.new_profile("Geen correctie"))

    def test_new_profile_copies_current(self):
        w = self.win()
        page = w.lens_page
        page.new_profile("A")
        page.spins["k1"].setValue(-0.2)
        page.new_profile("B")
        self.assertEqual(page.current()["k1"], -0.2)
        page.spins["k1"].setValue(-0.1)
        page.select("A")
        self.assertEqual(page.spins["k1"].value(), -0.2)        # profiles independent

    def test_broken_state_tolerated(self):
        w = self.win()
        page = w.lens_page
        page.set_source("X", {"active": "nope", "profiles": {"": {"k1": 1}, "ok": {"k1": "bad"}}})
        self.assertIsNone(page.current())
        self.assertEqual([page.profile_combo.itemText(i) for i in range(page.profile_combo.count())],
                         ["Geen correctie", "ok"])
        page.set_source("X", None)
        self.assertIsNone(page.current())

    def test_slider_p_range(self):
        w = self.win()
        page = w.lens_page
        page.new_profile("P")
        page.sliders["p1"].setValue(1000)
        self.assertAlmostEqual(page.spins["p1"].value(), 0.05)
        page.sliders["p1"].setValue(-200)
        self.assertAlmostEqual(page.spins["p1"].value(), -0.01)

    def test_lens_wired_to_capture(self):
        w = self.win()

        class Cap:
            lens_ms = 6.5

            def __init__(self):
                self.got = []

            def set_lens(self, v):
                self.got.append(v)

            def set_rotation(self, d):
                pass

            def set_roi(self, r):
                pass
        w.capture = Cap()
        w.lens_page.new_profile("W")
        w.lens_page.spins["k1"].setValue(-0.05)
        self.assertEqual(w.capture.got[-1]["k1"], -0.05)
        w.lens_page._show_timing()
        self.assertIn("6.5 ms", w.lens_page.timing_label.text())
        w._apply_source_geometry()                              # source (re)start: restored value sent
        self.assertEqual(w.capture.got[-1]["k1"], -0.05)
        w.capture = None


if __name__ == "__main__":
    unittest.main()
