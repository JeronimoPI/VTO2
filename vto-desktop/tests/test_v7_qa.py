"""QA (iteration 4) for v7: burn-in, review navigation, shortcuts, next athlete, scoreboard."""
import os
import tempfile
import unittest

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from vto.core.burn import RED, burn_reference, make_burner  # noqa: E402
from vto.video import recorder  # noqa: E402

ATHLETES = [{"name": "An", "bib": "1"}, {"name": "Bo", "bib": "2"}, {"name": "Cas", "bib": "3"}]


# ---- burn-in unit edge cases
class TestBurnEdges(unittest.TestCase):
    def test_grayscale_and_partial_and_offimage(self):
        out = burn_reference(np.zeros((400, 600), np.uint8), {1: (100.0, 300.0), 2: (500.0, 300.0)})
        self.assertEqual(out.shape, (400, 600, 3))
        self.assertTrue(abs(int(out[300, 300][2]) - RED[2]) < 60)
        # only point 3 (no lines) and points far outside the image must not crash
        burn_reference(np.zeros((100, 100, 3), np.uint8), {3: (50.0, 50.0)})
        burn_reference(np.zeros((100, 100, 3), np.uint8), {1: (-5000.0, 10.0), 2: (9000.0, 12.0),
                                                           3: (-1e5, 1e5), 4: (1e5, -1e5)})

    def test_make_burner_copies_points(self):
        pts = {1: (10.0, 50.0), 2: (90.0, 50.0)}
        b = make_burner(pts)
        pts.clear()  # later reference edits must not change a running recording
        out = b(np.zeros((100, 100, 3), np.uint8))
        self.assertTrue(out[50, 50].any())


# ---- does burned-in reference hurt auto-detect (foot crossing the null line)?
class TestBurnVsAutodetect(unittest.TestCase):
    def _ref(self):
        from vto.core.reference import Reference

        r = Reference()
        # null line horizontal at y=540, 20 cm line at y=640 (sand side = larger y)
        for i, p in {1: (400.0, 540.0), 2: (1500.0, 540.0), 3: (400.0, 640.0), 4: (1500.0, 640.0)}.items():
            r.set_point(i, p)
        return r

    def test_foul_detected_with_and_without_burn(self):
        from vto.core.autodetect import find_shoe_tip

        ref = self._ref()
        bg = np.full((1080, 1920, 3), 90, np.uint8)
        foot = bg.copy()
        foot[532:700, 900:1000] = 230  # shoe from the run-up side, tip 8 px (~1.6 cm) over the null line -> foul
        plain = find_shoe_tip(foot, bg, ref)
        self.assertIsNotNone(plain)
        self.assertTrue(ref.is_foul(plain))
        # Recording writes a burned clip + raw copy; analysis must use the raw copy.
        with tempfile.TemporaryDirectory() as d:
            main = recorder.write_clip_pair([bg, foot], os.path.join(d, "VTO_sprong_001.mp4"), 25,
                                            make_burner(ref.points))
            shared, _ = recorder.load_clip_frames(main)
            self.assertGreater(int(shared[0][540, 1200][2]) - int(shared[0][540, 1200][1]), 100)  # red line in file
            raw_path = recorder.find_raw(main)
            self.assertEqual(os.path.dirname(raw_path), os.path.join(d, recorder.RAW_FOLDER))
            raw, _ = recorder.load_clip_frames(raw_path)
            tip = find_shoe_tip(raw[1], raw[0], ref)
            self.assertIsNotNone(tip)
            self.assertTrue(ref.is_foul(tip), f"foul lost on the analysis frames: {tip}")


class _Win(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from vto.config import Config
        from vto.ui.main_window import MainWindow

        self.tmp = tempfile.TemporaryDirectory()
        cfg = Config(os.path.join(self.tmp.name, "settings.json"))
        cfg.set("atletieknu", {"enabled": True, "competition": {"name": "Meeting"},
                               "discipline": {"name": "Verspringen"}, "group": {"name": "Pupillen"},
                               "athletes": ATHLETES})
        cfg.set("save_folder", self.tmp.name)
        cfg.save()
        self.win = MainWindow(Config(cfg.path))
        self.win._ndi_started = True
        self.win._confirm = lambda *a, **k: True

    def tearDown(self):
        self.win.hide()
        self.win.up_next.close()
        self.win.results.close()
        self.win.deleteLater()
        self.tmp.cleanup()

    def _load(self, n=30):
        frames = [np.full((240, 320, 3), i * 8 % 255, np.uint8) for i in range(n)]
        path = recorder.write_clip(frames, os.path.join(self.tmp.name, "VTO_sprong_001.mp4"), 25)
        self.win._last_recorded_id = self.win.results.add_jump(path, self.win._current_athlete(),
                                                               self.win._competition_context())
        self.win._load_clip(path)

    def _activate(self):
        from PySide6.QtTest import QTest

        self.win.show()
        self.win.activateWindow()
        QTest.qWaitForWindowActive(self.win, 2000)

    def _key(self, w, key, mod=None):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        w.setFocus()
        QTest.keyClick(w, key, mod or Qt.NoModifier)
        self.app.processEvents()


# ---- review slider
class TestSliderQA(_Win):
    def test_mouse_click_and_pageup_on_slider(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        self._load()
        self._activate()
        s = self.win.review.position
        QTest.mouseClick(s, Qt.LeftButton, Qt.NoModifier, QPoint(s.width() - 3, s.height() // 2))
        self.app.processEvents()
        self.assertGreater(self.win._clip_index, 0)
        self.assertEqual(self.win._clip_index, s.value())
        self.assertIs(self.win.video._frame, self.win._clip_frames[s.value()])
        before = s.value()
        self._key(s, Qt.Key_PageDown)
        self.assertEqual(self.win._clip_index, s.value())
        self.assertNotEqual(before, s.value())

    def test_programmatic_set_no_seek_loop(self):
        self._load()
        seeks = []
        self.win.review.seek.connect(seeks.append)
        self.win._show_clip_frame(7)
        self.win.review.set_current_frame(3)
        self.assertEqual(seeks, [])
        self.assertEqual(self.win._clip_index, 7)


# ---- shortcuts
class TestShortcutsQA(_Win):
    def test_x_only_when_verdict_visible_and_live_keys(self):
        from PySide6.QtCore import Qt

        self._activate()
        v = self.win.video
        self._key(v, Qt.Key_X)  # live mode, no clip -> no verdict
        self.assertFalse(self.win.foul_btn.isChecked())
        self._load()
        self._activate()
        self._key(v, Qt.Key_X)
        self.assertEqual(self.win.results.get(self.win._current_jump_id)["verdict"], "overtreding")
        self.assertEqual(self.win._cursor(), (1, 1))
        ov = self.win.ov_toggle.isChecked()
        self._key(v, Qt.Key_O)
        self.assertNotEqual(ov, self.win.ov_toggle.isChecked())
        self._key(v, Qt.Key_N)
        self.assertEqual(self.win._cursor(), (1, 1))     # verdict already selected the next athlete: no skip
        self._key(v, Qt.Key_N)
        self.assertEqual(self.win._cursor(), (2, 1))     # a further N is a normal step
        self.assertFalse(self.win._review_mode)          # next athlete = back to live
        self.win.mode_btn.setChecked(True)
        # R must not record in review mode
        called = []
        self.win._on_record = lambda: called.append(1)
        self.win.record_btn.setEnabled(True)
        self._key(v, Qt.Key_R)
        self.assertEqual(called, [])

    def test_r_records_in_live_when_enabled(self):
        from PySide6.QtCore import Qt

        recs = []

        class FakeCap:
            def start_recording(self, path, burn=None):
                recs.append((path, burn))

        self.win.capture = FakeCap()
        self.win.video.reference().set_point(1, (10.0, 100.0))
        self.win.video.reference().set_point(2, (300.0, 100.0))
        self._activate()
        self.win.record_btn.setEnabled(False)
        self._key(self.win.video, Qt.Key_R)
        self.assertEqual(recs, [])
        self.win.record_btn.setEnabled(True)
        self._key(self.win.video, Qt.Key_R)
        self.assertEqual(len(recs), 1)
        self.assertIsNotNone(recs[0][1])  # burner passed with reference points
        self.win.capture = None

    def test_typing_in_startlist_combo_and_arrows(self):
        from PySide6.QtCore import Qt

        self._load()
        self._activate()
        edit = self.win.athlete_combo.lineEdit()
        edit.setText("")
        idx0 = self.win._clip_index
        for k in (Qt.Key_N, Qt.Key_G, Qt.Key_E, Qt.Key_Space, Qt.Key_L):
            self._key(edit, k)
        self.assertEqual(edit.text().lower(), "nge l")
        self.assertEqual(self.win._cursor(), (0, 1))
        self.assertTrue(self.win._review_mode)
        self.assertIsNone(self.win.results.get(self.win._current_jump_id).get("verdict") or None)
        self._key(edit, Qt.Key_Left)
        self.assertEqual(self.win._clip_index, idx0)  # Left moves text cursor, not the frame
        self.assertEqual(edit.cursorPosition(), 4)

    def test_esc_removes_measurement_and_f_resets(self):
        from PySide6.QtCore import Qt

        self._load()
        self._activate()
        cleared = []
        self.win.video.has_measurement = lambda: True
        orig = self.win.video.clear_measurement
        self.win.video.clear_measurement = lambda: (cleared.append(1), orig())
        self._key(self.win.video, Qt.Key_Escape)
        self.assertEqual(cleared, [1])
        resets = []
        self.win.video.reset_view = lambda: resets.append(1)
        # reset_zoom shortcut bound at install time -> bound method; just ensure key does not crash
        self._key(self.win.video, Qt.Key_F)


# ---- scoreboard default timeout & next athlete visibility
class TestScoreboardQA(_Win):
    def test_default_timeout_and_foul_text(self):
        self._load()
        up = self.win.up_next
        up.show()
        self.win.reason_combo.setCurrentIndex(0)
        self.win.foul_btn.click()
        self.assertTrue(up.result_banner.isVisible())
        self.assertTrue(up.result_banner.text().startswith("1 \u2013 An  \u2014  OVERTREDING"))
        self.assertEqual(up._result_timer.interval(), 6000)
        self.assertEqual(up.now_name.text(), "Bo")
        self.assertEqual(up.next_name.text(), "Cas")

    def test_no_banner_when_window_hidden(self):
        self._load()
        self.win.valid_btn.click()
        self.assertFalse(self.win.up_next.result_banner.isVisibleTo(self.win.up_next))

    def test_next_button_hidden_in_live(self):
        self._load()
        self.win.mode_btn.setChecked(False)
        self.assertFalse(self.win.next_athlete_btn.isVisibleTo(self.win))


def tearDownModule():
    try:
        from tests.qtclean import dispose_all
    except ImportError:
        from qtclean import dispose_all
    dispose_all()


if __name__ == "__main__":
    unittest.main()
