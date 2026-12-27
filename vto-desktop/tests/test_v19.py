"""Measuring-line colour/opacity, Alt+arrows nudge the measuring point, operator-editable shortcuts."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from vto.config import Config  # noqa: E402
from vto.ui import shortcuts  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402
from vto.ui.video_view import VideoView  # noqa: E402

PTS = {1: (300, 50), 2: (300, 550), 3: (400, 50), 4: (400, 550)}     # vertical null line at x=300


def _view(style=None):
    v = VideoView()
    v.set_line_styles({}, {"antialias": False})
    v.resize(800, 600)
    v.set_frame(np.full((600, 800, 3), 40, np.uint8))
    ref = v.reference()
    for i, p in PTS.items():
        ref.set_point(i, p)
    v.set_reference(ref)
    if style:
        v.set_measure_line_style(style)
    v.set_measure_point((500, 300))
    return v


def _diag(v, img):
    """Where the line really is, for a failure message."""
    from vto.core import geometry

    line = v.measure_line()
    seg = geometry.clip_segment_to_rect(line, 800, 600) if line else None
    hits = [x for x in range(800) if img.pixelColor(x, 150).blue() < 100 and img.pixelColor(x, 150).red() > 100]
    return (f"line={line!r} seg={seg!r} cm={v.reference().signed_cm((500, 300))!r} "
            f"H={v.reference().plane_map().tolist()!r} yellow_x_at_y150={hits} size={img.width()}x{img.height()} "
            f"w2s={v._src_to_widget((500, 150))} np={np.__version__}")


class TestMeasureLineStyle(unittest.TestCase):
    def test_colour_and_opacity(self):
        v = _view({"color": "#ffff00", "opacity": 1.0})
        img = v.snapshot_full()
        c = img.pixelColor(500, 150)
        self.assertEqual((c.red(), c.green(), c.blue()), (255, 255, 0), _diag(v, img))
        img = _view({"color": "#ffff00", "opacity": 0.5}).snapshot_full()
        c = img.pixelColor(500, 150)
        self.assertTrue(130 < c.red() < 160 and c.blue() < 60, (c.red(), c.green(), c.blue()))  # blended over 40
        img = _view({"color": "#ffff00", "opacity": 0.0}).snapshot_full()
        c = img.pixelColor(500, 150)
        self.assertEqual((c.red(), c.green(), c.blue()), (40, 40, 40))

    def test_nudge_moves_one_pixel_and_measures_again(self):
        v = _view()
        cm = v._measure_cm
        got = []
        v.measured.connect(lambda c, f: got.append(c))
        self.assertTrue(v.nudge_measure(1, 0))
        self.assertEqual(v._measure_point, (501, 300))
        self.assertGreater(v._measure_cm, cm)
        self.assertEqual(len(got), 1)
        v.nudge_measure(0, -1)
        self.assertEqual(v._measure_point, (501, 299))
        v.clear_measurement()
        self.assertFalse(v.nudge_measure(1, 0))                       # nothing to move


class TestWindow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "s.json")
        self.cfg = Config(self.path)
        self.cfg.set("updates", {"check_on_start": False})
        self.win = MainWindow(self.cfg)
        self.win._ndi_started = True                     # no real NDI search in tests
        self.win._on_live_frame(np.zeros((600, 800, 3), np.uint8))
        ref = self.win.video.reference()
        for i, p in PTS.items():
            ref.set_point(i, p)
        self.win.video.set_reference(ref)

    def tearDown(self):
        self.win.results.close()
        self.win.close()
        self.tmp.cleanup()

    def _key(self, key, mod=Qt.NoModifier):
        self.win.show()
        self.win.activateWindow()
        QTest.qWaitForWindowActive(self.win, 2000)
        self.win.video.setFocus()
        QTest.keyClick(self.win.video, key, mod)
        app.processEvents()

    def test_alt_arrows_nudge_measuring_point(self):
        self.win.video.set_measure_point((500, 300))
        self._key(Qt.Key_Left, Qt.AltModifier)
        self.assertEqual(self.win.video._measure_point, (499, 300))
        self._key(Qt.Key_Down, Qt.AltModifier)
        self.assertEqual(self.win.video._measure_point, (499, 301))

    def test_measure_line_setting_saved_and_applied(self):
        s = self.win.settings
        s.ml_opacity.setValue(30)
        self.assertEqual(self.cfg.get("measure_line")["opacity"], 0.3)
        self.assertEqual(self.win.video.line_style("measure")["opacity"], 0.3)
        s.set_line_style("measure", {"color": "#123456", "opacity": 0.3})
        s.line_style_changed.emit("measure", s.measure_line())
        win2 = MainWindow(Config(self.path))
        win2._ndi_started = True
        self.assertEqual(win2.settings.measure_line(), {"visible": True, "color": "#123456", "width": 1.0,
                                                         "style": "solid", "opacity": 0.3})
        self.assertEqual(win2.video.line_style("measure")["color"], "#123456")
        win2.results.close()
        win2.close()

    def test_operator_changes_a_key(self):
        s = self.win.settings
        self.assertTrue(s.save_profile_as("Jury A"))                    # Standaard itself is locked
        ed = s._key_edits["next_athlete"]
        ed.setKeySequence(QKeySequence("K"))
        self.assertEqual(self.cfg.get("shortcuts"), {"next_athlete": "K"})
        self.assertEqual(self.cfg.get("shortcut_profiles"), {"Jury A": {"next_athlete": "K"}})
        self.assertIn("K", self.win._shortcuts)
        self.assertNotIn("N", self.win._shortcuts)
        called = []
        self.win._next_athlete = lambda: called.append(1)
        self.win._install_shortcuts()                                  # picks up the patched method
        self._key(Qt.Key_K)
        self.assertEqual(called, [1])
        self._key(Qt.Key_N)
        self.assertEqual(called, [1])                                   # old key does nothing now
        win2 = MainWindow(Config(self.path))
        win2._ndi_started = True                            # remembered after restart
        self.assertIn("K", win2._shortcuts)
        self.assertEqual(win2.settings._key_edits["next_athlete"].keySequence().toString(), "K")
        win2.results.close()
        win2.close()

    def test_duplicate_key_refused_and_reset(self):
        s = self.win.settings
        s.save_profile_as("Jury A")
        s._key_edits["foul"].setKeySequence(QKeySequence("G"))         # G = Geldig
        self.assertEqual(s.shortcut_keys()["foul"], "X")
        self.assertIn("al gebruikt", s.keys_hint.text())
        self.assertTrue(s.keys_hint.property("warn"))
        self.assertFalse(self.cfg.get("shortcuts"))
        s._key_edits["foul"].clear()                                    # no key at all is allowed
        self.assertEqual(self.cfg.get("shortcuts"), {"foul": ""})
        self.assertNotIn("X", self.win._shortcuts)
        s.keys_reset_btn.click()
        self.assertEqual(self.cfg.get("shortcuts"), {})
        self.assertIn("X", self.win._shortcuts)
        self.assertEqual(s.shortcut_keys(), shortcuts.DEFAULTS)

    def test_every_action_has_an_editor_and_no_duplicate_defaults(self):
        self.assertEqual(set(self.win.settings._key_edits), set(shortcuts.DEFAULTS))
        self.assertEqual(shortcuts.duplicates(shortcuts.DEFAULTS), {})
        self.assertEqual(shortcuts.effective({"bogus": "Q", "valid": "V"})["valid"], "V")
        self.assertNotIn("bogus", shortcuts.effective({"bogus": "Q"}))


if __name__ == "__main__":
    unittest.main()
