"""0.3.7: dark + light look for every window; all texts readable (WCAG contrast)."""
import os
import tempfile
import unittest
import unittest.mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

from vto.config import Config  # noqa: E402
from vto.ui import style  # noqa: E402

# (foreground, background) pairs that occur in the UI
PAIRS = [("text", "bg"), ("text", "panel"), ("text", "panel2"), ("text2", "panel2"), ("text2", "bg"),
         ("muted", "bg"), ("muted", "panel"), ("muted", "panel2"), ("accent_text", "bg"), ("accent_text", "panel"),
         ("good", "bg"), ("good", "panel"), ("good", "panel2"), ("warn", "bg"), ("warn", "panel"),
         ("bad", "bg"), ("bad", "panel"), ("bad", "panel2"), ("on_accent", "accent"),
         ("board_text", "board_bg"), ("muted", "board_bg"), ("good", "board_bg"), ("accent_text", "board_bg"),
         ("text2", "board_bg")]


class TestContrast(unittest.TestCase):
    def test_every_text_colour_readable_in_both_themes(self):
        for theme, c in style.THEMES.items():
            for fg, bg in PAIRS:
                self.assertGreaterEqual(style.contrast(c[fg], c[bg]), 4.5, f"{theme}: {fg} on {bg}")

    def test_same_roles_in_both_themes(self):
        self.assertEqual(set(style.THEMES["dark"]), set(style.THEMES["light"]))

    def test_stylesheet_covers_all_widget_types(self):
        qss = style.build_qss("light")
        for sel in ("QTabBar::tab", "QTabWidget::pane", "QMenu", "QToolTip", "QHeaderView::section",
                    "QTableView", "QScrollBar", "QProgressBar", "QMessageBox", "QCheckBox", "QComboBox QAbstractItemView",
                    "QLabel#Hint", "QLabel#Readout[state=\"foul\"]"):
            self.assertIn(sel, qss, sel)
        self.assertNotIn(style.THEMES["dark"]["bg"], qss)        # no dark colour left in the light sheet


class TestThemeSwitch(unittest.TestCase):
    def setUp(self):
        from vto.ui.main_window import MainWindow

        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Config(os.path.join(self.tmp.name, "s.json"))
        self.cfg.set("updates", {"check_on_start": False})
        self.win = MainWindow(self.cfg)

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()
        style.apply_theme("dark")
        self.tmp.cleanup()

    def test_default_dark_whole_app(self):
        self.assertEqual(style.current(), "dark")
        self.assertIn(style.THEMES["dark"]["bg"], APP.styleSheet())
        self.assertEqual(APP.palette().window().color().name(), style.THEMES["dark"]["bg"])

    def test_switch_to_light_everywhere_and_saved(self):
        w = self.win
        w.settings.theme_combo.setCurrentIndex(w.settings.theme_combo.findData("light"))
        self.assertEqual(self.cfg.get("theme"), "light")
        self.assertEqual(style.current(), "light")
        self.assertIn(style.THEMES["light"]["bg"], APP.styleSheet())     # app-wide: every dialog/window
        self.assertIn(style.THEMES["light"]["board_bg"], w.up_next.styleSheet())
        self.assertIn(style.THEMES["light"]["board_text"], w.up_next.now_name.styleSheet())
        w.up_next.show()
        APP.processEvents()
        self.assertGreater(w.up_next.grab().toImage().pixelColor(5, 5).lightness(), 240)   # board is light too
        w.up_next.hide()
        img = w.settings.grab().toImage()
        self.assertGreater(img.pixelColor(5, img.height() - 5).lightness(), 200)    # light dialog background

    def test_saved_theme_used_at_start_and_system_resolves(self):
        from vto.ui.main_window import MainWindow

        self.cfg.set("theme", "light")
        w2 = MainWindow(self.cfg)
        self.assertEqual(style.current(), "light")
        self.assertEqual(w2.settings.theme(), "light")
        w2.close()
        w2.deleteLater()
        self.assertIn(style.resolve("system"), ("dark", "light"))
        self.assertEqual(style.resolve("nonsense"), "dark")

    def test_states_follow_theme(self):
        w = self.win
        w._last_measure = (3.2, True)
        w.foul_check.setChecked(True)
        w._style_readout()
        self.assertEqual(w.readout.property("state"), "foul")
        self.assertTrue(w.readout.text().startswith("OVERTREDING  \u22123.2"))
        w.foul_check.setChecked(False)
        w._style_readout()
        self.assertEqual(w.readout.text(), "\u22123.2 cm")                   # other side = negative, always


if __name__ == "__main__":
    unittest.main()


class TestAthleteInExport(unittest.TestCase):
    def test_caption_and_attempt(self):
        from vto.core.results import FOUL, VALID, attempt_number, export_caption

        rows = [{"id": 1, "athlete": "Jan", "bib": "12"}, {"id": 2, "athlete": "Piet"},
                {"id": 3, "athlete": "Jan", "bib": "12"}]
        self.assertEqual(attempt_number(rows, 3), 2)
        self.assertEqual(attempt_number(rows, 2), 1)
        row = {"id": 3, "athlete": "Jan", "bib": "12", "club": "AV Test", "distance_cm": 3.14,
               "auto_verdict": FOUL, "verdict": FOUL}
        self.assertEqual(export_caption(row, 2), "Jan (12)  |  AV Test  |  Poging 2  |  -3.1 cm  |  OVERTREDING")
        row.update(auto_verdict=VALID, verdict=VALID, distance_cm=12.0, club="")
        self.assertEqual(export_caption(row, 1), "Jan (12)  |  Poging 1  |  12.0 cm  |  GELDIG")
        self.assertEqual(export_caption(None, 0), "")

    def test_caption_burned_in_bottom_left(self):
        import numpy as np

        from vto.video import slowmo
        from vto.video.interp import Timeline

        f = np.full((360, 640, 3), 120, np.uint8)
        tl = Timeline(3, 120.0, 2)
        with_cap = slowmo.label_frame(f, tl, 1, "Jan (12)  |  Poging 2  |  -3.1 cm  |  OVERTREDING")
        without = slowmo.label_frame(f, tl, 1)
        self.assertLess(with_cap[340:352, 10:40].mean(), 80)            # dark caption bar at the bottom
        self.assertEqual(int(without[345, 20].max()), 120)
        only = slowmo.label_frame(f, tl, 1, "Jan", tag=False)          # caption without the frame tag
        self.assertEqual(int(only[8, 8].max()), 120)
        self.assertLess(only[340:352, 10:20].mean(), 80)
        long = slowmo.label_frame(f, tl, 1, "Wilhelmina-Johanna van Oldenbarnevelt-Achterberg (1234)  |  "
                                            "Atletiekvereniging Zuid  |  Poging 3  |  12.3 cm  |  GELDIG")
        self.assertEqual(long.shape, f.shape)

    def test_dialog_passes_caption(self):
        import numpy as np

        from vto.ui.slowmo_dialog import SlowmoDialog

        frames = [np.zeros((90, 160, 3), np.uint8) for _ in range(4)]
        fi = {"fragment_s": 0.5, "accel": "auto"}
        d = SlowmoDialog(None, frames, 120.0, "", 1, 2, "flow", fi, "Jan (12)  |  Poging 1")
        self.assertTrue(d.athlete.isChecked() and d.athlete.isEnabled())
        self.assertIn("Jan (12)", d.athlete.text())
        d2 = SlowmoDialog(None, frames, 120.0, "", 1, 2, "flow", fi)
        self.assertFalse(d2.athlete.isEnabled())
        d.deleteLater()
        d2.deleteLater()


class TestQAFixes(unittest.TestCase):
    def test_same_pixel_click_rejected(self):
        from vto.ui.video_view import MODE_SET_REF, VideoView
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        import numpy as np

        v = VideoView()
        v.resize(640, 360)
        v.set_frame(np.zeros((360, 640, 3), np.uint8))
        v.set_mode(MODE_SET_REF)
        v.grab()                                                   # computes the view mapping
        msgs = []
        v.status.connect(msgs.append)
        for _ in range(2):
            v.mousePressEvent(QMouseEvent(QMouseEvent.MouseButtonPress, QPointF(200, 100), Qt.LeftButton,
                                          Qt.LeftButton, Qt.NoModifier))
        self.assertEqual(list(v._reference.points), [1])
        self.assertTrue(any("ligt op punt 1" in m for m in msgs))
        v.grab()                                                   # painting never raises
        v.deleteLater()

    def test_long_caption_keeps_distance_and_verdict(self):
        import numpy as np

        import vto.video.slowmo as sm

        seen = []
        real = sm.cv2_put = None
        import cv2

        orig = cv2.putText
        with unittest.mock.patch.object(cv2, "putText", side_effect=lambda img, t, *a, **k: (seen.append(t), orig(img, t, *a, **k))):
            sm.label_frame(np.zeros((180, 320, 3), np.uint8), sm.Timeline(3, 120.0, 2), 1,
                           "Wilhelmina-Johanna van Oldenbarnevelt (1234)  |  AV Zuid  |  Poging 3  |  -3.1 cm  |  OVERTREDING",
                           tag=False)
        self.assertTrue(any("-3.1 cm" in t and "OVERTREDING" in t and "Poging 3" in t for t in seen), seen)
        del real

    def test_foul_distance_negative_in_results_and_excel(self):
        from vto.core.results import FOUL, VALID, signed_distance

        self.assertEqual(signed_distance({"distance_cm": 3.1, "auto_verdict": FOUL}), -3.1)
        self.assertEqual(signed_distance({"distance_cm": 3.1, "auto_verdict": VALID}), 3.1)
        self.assertIsNone(signed_distance({"distance_cm": None}))
        src = open(os.path.join(os.path.dirname(__file__), "..", "vto", "core", "export.py"), encoding="utf-8").read()
        self.assertIn("signed_distance(r)", src)

    def test_indicators_and_summary_styled(self):
        qss = style.build_qss("dark")
        self.assertIn("QCheckBox::indicator", qss)
        self.assertIn("QRadioButton::indicator:checked", qss)
        self.assertIn("QLabel#Summary", qss)
        self.assertGreaterEqual(style.contrast(style.THEMES["dark"]["muted"], style.THEMES["dark"]["panel2"]), 4.5)
