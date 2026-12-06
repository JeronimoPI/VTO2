import os
import tempfile
import threading
import time
import unittest

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from vto.core.burn import ORANGE, RED, burn_reference, make_burner  # noqa: E402
from vto.video import recorder  # noqa: E402
from vto.video.capture import CaptureThread  # noqa: E402

PTS = {1: (100.0, 300.0), 2: (500.0, 300.0), 3: (100.0, 200.0), 4: (500.0, 200.0)}
ATHLETES = [{"name": "An", "bib": "1"}, {"name": "Bo", "bib": "2"}, {"name": "Cas", "bib": "3"}]



def _reddish(img, y, x, r=3):
    """A 1 px red line survives the encoder (4:2:0 chroma) as a clearly red pixel nearby."""
    win = img[y - r:y + r + 1, x - r:x + r + 1].reshape(-1, 3).astype(int)
    return any(px[2] > 120 and px[2] - max(px[0], px[1]) > 60 for px in win)

def _close(px, bgr, tol=60):
    return all(abs(int(a) - int(b)) <= tol for a, b in zip(px, bgr))


class TestBurnIn(unittest.TestCase):
    def test_lines_and_points_drawn_input_untouched(self):
        frame = np.zeros((400, 600, 3), np.uint8)
        out = burn_reference(frame, PTS)
        self.assertEqual(frame.max(), 0)
        self.assertTrue(_close(out[300, 300], RED))       # null line between 1 and 2
        self.assertTrue(_close(out[300, 590], RED))       # ... drawn across the full image
        solid = [_close(out[200, x], ORANGE) for x in range(120, 480)]
        self.assertTrue(all(solid))                       # 20 cm line: solid by default
        dashed = burn_reference(frame, PTS, ref_style={"style": "dash"})
        dashed = [_close(dashed[200, x], ORANGE) for x in range(120, 480)]
        self.assertTrue(any(dashed) and not all(dashed))  # ... dashed when chosen
        self.assertTrue(out[300, 100].any() and out[200, 500].any())  # point markers
        self.assertTrue(out[290:300, 106:120].max() > 200)            # number label

    def test_no_reference_no_burner_and_bgra(self):
        self.assertIsNone(make_burner({}))
        out = make_burner(PTS)(np.zeros((400, 600, 4), np.uint8))
        self.assertEqual(out.shape, (400, 600, 3))

    def test_saved_clip_contains_reference(self):
        cap = CaptureThread({"type": "capture", "index": 0})
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "VTO_sprong_001.mp4")
            done = threading.Event()
            result = {}
            from PySide6.QtCore import Qt

            cap.recording_saved.connect(lambda p: (result.setdefault("path", p), done.set()), Qt.DirectConnection)
            cap.recording_failed.connect(lambda e: (result.setdefault("error", e), done.set()), Qt.DirectConnection)
            t = time.perf_counter_ns()
            cap._buffer.extend((t + i * 40_000_000, np.full((400, 600, 3), 60, np.uint8)) for i in range(10))
            cap.start_recording(path, burn=make_burner(PTS))
            with cap._lock:
                cap._finish_recording()
            self.assertTrue(done.wait(20), result)
            self.assertNotIn("error", result)
            self.assertEqual(result["path"], path)
            frames, _ = recorder.load_clip_frames(result["path"])
            self.assertEqual(len(frames), 10)
            for f in (frames[0], frames[-1]):
                self.assertTrue(_reddish(f, 300, 300), f[300, 295:306])
                self.assertTrue(_close(f[100, 300], (60, 60, 60), 25))  # rest of the image unchanged
            raw, _ = recorder.load_clip_frames(recorder.find_raw(path))
            self.assertEqual(len(raw), 10)
            self.assertTrue(_close(raw[0][300, 300], (60, 60, 60), 25))  # untouched copy in Origineel/
            self.assertEqual(sorted(os.listdir(d)), ["Origineel", "VTO_sprong_001.mp4", "VTO_sprong_001.mp4.vto.json"])  # + clip geometry
            from vto.core.naming import next_sequence_in_folder

            self.assertEqual(next_sequence_in_folder(d, "VTO_sprong"), 2)
            self.assertIsNone(cap._burn)


class _WindowCase(unittest.TestCase):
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

    def tearDown(self):
        self.win.up_next.close()
        self.win.results.close()
        self.win.deleteLater()
        self.tmp.cleanup()

    def _load_clip(self, n=30):
        frames = [np.full((240, 320, 3), i * 8 % 255, np.uint8) for i in range(n)]
        path = recorder.write_clip(frames, os.path.join(self.tmp.name, "VTO_sprong_001.mp4"), 25)
        self.win._last_recorded_id = self.win.results.add_jump(path, self.win._current_athlete(),
                                                               self.win._competition_context())
        self.win._load_clip(path)
        return path

    def _activate(self):
        from PySide6.QtTest import QTest

        self.win.show()
        self.win.activateWindow()
        QTest.qWaitForWindowActive(self.win, 2000)

    def _key(self, widget, key, mod=None):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        widget.setFocus()
        QTest.keyClick(widget, key, mod or Qt.NoModifier)
        self.app.processEvents()


class TestReviewUsesRawCopy(_WindowCase):
    def test_review_and_measure_on_raw_frames(self):
        frames = [np.full((400, 600, 3), 60, np.uint8)] * 5
        path = recorder.write_clip_pair(frames, os.path.join(self.tmp.name, "VTO_sprong_001.mp4"), 25,
                                        make_burner(PTS))
        self.win.results.add_jump(path, self.win._current_athlete(), self.win._competition_context())
        self.win._load_clip(path)
        self.assertEqual(self.win._clip_path, path)  # results stay linked to the shared clip
        self.assertIsNotNone(self.win._current_jump_id)
        self.assertTrue(_close(self.win._clip_frames[0][300, 300], (60, 60, 60), 25))  # no burned line
        os.remove(recorder.find_raw(path))
        self.win._load_clip(path)  # older clips without a raw copy still open
        self.assertTrue(_reddish(self.win._clip_frames[0], 300, 300))


class TestReviewNavigation(_WindowCase):
    def test_slider_scroll_and_keys_move_the_image(self):
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent

        self._load_clip()
        slider = self.win.review.position
        slider.setValue(5)  # click/drag/keyboard on the frame bar
        self.assertEqual(self.win._clip_index, 5)
        self.assertIs(self.win.video._frame, self.win._clip_frames[5])
        ev = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120), Qt.NoButton,
                         Qt.NoModifier, Qt.NoScrollPhase, False)
        self.app.sendEvent(slider, ev)  # scroll wheel on the frame bar
        self.assertNotEqual(self.win._clip_index, 5)
        self.assertEqual(self.win._clip_index, slider.value())
        self.assertIs(self.win.video._frame, self.win._clip_frames[slider.value()])

    def test_keyboard_shortcuts_in_review(self):
        from PySide6.QtCore import Qt

        self._load_clip()
        self._activate()
        v = self.win.video
        self._key(v, Qt.Key_Right)
        self.assertEqual(self.win._clip_index, 1)
        self._key(self.win.review.position, Qt.Key_Right)  # also while the frame bar has focus
        self.assertEqual(self.win._clip_index, 2)
        self._key(v, Qt.Key_Right, Qt.ShiftModifier)
        self.assertEqual(self.win._clip_index, 12)
        self._key(v, Qt.Key_Left)
        self.assertEqual(self.win._clip_index, 11)
        self._key(v, Qt.Key_End)
        self.assertEqual(self.win._clip_index, 29)
        self._key(v, Qt.Key_Home)
        self.assertEqual(self.win.review.position.value(), 0)
        speed = self.win.review.speed_value()
        self._key(v, Qt.Key_Up)
        self.assertAlmostEqual(self.win.review.speed_value(), speed + 0.1)
        self._key(v, Qt.Key_Space)
        self.assertTrue(self.win.review.play_btn.isChecked())
        self._key(v, Qt.Key_Space)
        self.assertFalse(self.win.review.play_btn.isChecked())
        self._key(v, Qt.Key_G)
        self.assertEqual(self.win.results.get(self.win._current_jump_id)["verdict"], "geldig")
        self.assertEqual(self.win._cursor(), (1, 1))  # G = verdict -> next athlete
        self._key(v, Qt.Key_M)
        self.assertTrue(self.win.measure_btn.isChecked())
        self._key(v, Qt.Key_L)
        self.assertFalse(self.win._review_mode)
        self.win.hide()

    def test_letters_go_to_text_field_while_typing(self):
        from PySide6.QtCore import Qt

        self.win.competition.enable.setChecked(False)
        self.win._on_link_toggled(False)
        self._activate()
        edit = self.win.athlete_combo.lineEdit()
        edit.clear()
        for k in (Qt.Key_M, Qt.Key_A, Qt.Key_X):
            self._key(edit, k)
        self.assertEqual(edit.text().lower(), "max")
        self.assertFalse(self.win.measure_btn.isChecked())
        self.win.hide()

    def test_all_shortcut_actions_registered(self):
        from vto.ui import shortcuts

        keys = [k for k, a, _d, _w in shortcuts.KEYS if a]
        self.assertEqual(sorted(self.win._shortcuts), sorted(keys))
        self.assertEqual(len(set(keys)), len(keys))


class TestNextAthleteAndScoreboard(_WindowCase):
    def test_next_athlete_button_in_review(self):
        self._load_clip()
        btn = self.win.next_athlete_btn
        self.assertTrue(btn.isVisibleTo(self.win))
        layout = self.win.verdict_panel.layout()
        self.assertEqual(layout.indexOf(btn), layout.indexOf(self.win.reason_combo) + 1)
        btn.click()
        self.assertEqual(self.win._cursor(), (1, 1))
        self.win.valid_btn.click()  # verdict afterwards must not skip Cas
        self.assertEqual(self.win._cursor(), (1, 1))
        btn.click()
        btn.click()
        self.assertEqual(self.win._cursor(), (0, 2))
        self.assertEqual(self.win.round_label.text(), "RONDE 2")

    def test_next_athlete_hidden_without_start_list(self):
        self.win.competition.enable.setChecked(False)
        self.win._on_link_toggled(False)
        self._load_clip()
        self.assertFalse(self.win.next_athlete_btn.isVisibleTo(self.win))

    def test_scoreboard_shows_result_for_a_few_seconds(self):
        from PySide6.QtTest import QTest

        self._load_clip()
        self.win.results.set_measurement(self.win._current_jump_id, 4.2, False)
        up = self.win.up_next
        up.show()
        self.win.valid_btn.click()
        self.assertTrue(up.result_banner.isVisible())
        self.assertEqual(up.result_banner.text(), "1 \u2013 An  \u2014  GELDIG  \u00b7  4.2 cm")
        self.assertIn("#1f8a5b", up.result_banner.styleSheet())
        self.assertEqual(up.now_name.text(), "Bo")  # already moved on
        up.show_result("2 \u2013 Bo", False, 1.0, seconds=0.2)
        self.assertEqual(up.result_banner.text(), "2 \u2013 Bo  \u2014  OVERTREDING")
        self.assertIn("#c62828", up.result_banner.styleSheet())
        QTest.qWait(400)
        self.assertFalse(up.result_banner.isVisible())


class TestShortcutsTab(unittest.TestCase):
    def test_tab_lists_every_key_and_mouse_function(self):
        from PySide6.QtWidgets import QApplication, QTableWidget

        from vto.ui import shortcuts
        from vto.ui.settings_dialog import SettingsDialog

        QApplication.instance() or QApplication([])
        d = SettingsDialog()
        self.assertEqual([d.tabs.tabText(i) for i in range(d.tabs.count())], ["Netwerk && bron", "Opname", "Frame Interpolation", "Weergave", "Shortcuts"])
        keys = d.findChild(QTableWidget, "shortcuts-keys")
        mouse = d.findChild(QTableWidget, "shortcuts-mouse")
        self.assertEqual(keys.rowCount(), len(shortcuts.KEYS))
        self.assertEqual(mouse.rowCount(), len(shortcuts.MOUSE))
        texts = [keys.item(r, 1).text() for r in range(keys.rowCount())]
        self.assertIn("Volgende atleet (startlijst)", texts)
        self.assertTrue(all(keys.item(r, 0).text() for r in range(keys.rowCount())))


def tearDownModule():
    try:
        from tests.qtclean import dispose_all
    except ImportError:
        from qtclean import dispose_all
    dispose_all()


if __name__ == "__main__":
    unittest.main()
