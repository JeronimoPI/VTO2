"""Exit without console (stdout None), anti-aliased overlay edge, reference point fine-tune with Alt+arrows,
export/import of shortcut profiles and line settings."""
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402
from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import main as vto_main  # noqa: E402
from vto.config import Config  # noqa: E402
from vto.core import geometry, overlay, settings_io  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402

PTS = {1: (300, 50), 2: (340, 550), 3: (400, 50), 4: (440, 550)}


class TestExitWithoutConsole(unittest.TestCase):
    def test_flush_streams_when_windowed(self):
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None):
            vto_main.flush_streams()                                     # was: AttributeError 'flush'
        buf = io.StringIO()
        with mock.patch.object(sys, "stdout", buf):
            print("x", end="")
            vto_main.flush_streams()
        self.assertEqual(buf.getvalue(), "x")

    def test_main_uses_safe_flush(self):
        src = open(os.path.join(ROOT, "main.py"), encoding="utf-8").read()
        self.assertNotIn("sys.stdout.flush()", src)
        self.assertNotIn("sys.stderr.flush()", src)


class TestOverlayAntialias(unittest.TestCase):
    def test_soft_one_pixel_edge(self):
        frame = np.zeros((100, 100, 3), np.uint8)
        line = geometry.line_through((20.0, 0.0), (60.0, 99.0))          # slanted
        hard = overlay.apply_overlay(frame, line, "front", (0, 0, 255), 1.0)
        soft = overlay.apply_overlay(frame, line, "front", (0, 0, 255), 1.0, antialias=True)
        partial = lambda img: int(((img[:, :, 2] > 0) & (img[:, :, 2] < 255)).sum())   # noqa: E731
        self.assertEqual(partial(hard), 0)                                # stair steps
        self.assertGreater(partial(soft), 90)                             # ~1 soft pixel per row
        self.assertTrue(((soft[:, :, 2] > 0) & (soft[:, :, 2] < 255)).sum(axis=1).max() <= 2)
        self.assertEqual(int(soft[50, 0, 2]) in (0, 255) and int(soft[50, 99, 2]) in (0, 255), True)
        self.assertEqual(int(soft[50, 0, 2]), int(hard[50, 0, 2]))        # away from the edge: identical
        self.assertEqual(frame.max(), 0)

    def test_view_uses_setting(self):
        from vto.ui.video_view import VideoView

        v = VideoView()
        v.resize(400, 300)
        v.set_frame(np.zeros((300, 400, 3), np.uint8))
        ref = v.reference()
        for i, p in {1: (100.0, 0.0), 2: (180.0, 299.0), 3: (200, 0), 4: (280, 299)}.items():
            ref.set_point(i, p)
        v.set_overlay("front", (0, 0, 255), 1.0)
        calls = []
        orig = overlay.apply_overlay
        with mock.patch.object(overlay, "apply_overlay", side_effect=lambda *a, **k: calls.append(k) or orig(*a, **k)):
            v.snapshot_full()
            v.set_line_styles({}, {"antialias": False})
            v.snapshot_full()
        self.assertEqual([c.get("antialias") for c in calls], [True, False])


class _Win(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "s.json")
        self.cfg = Config(self.path)
        self.cfg.set("updates", {"check_on_start": False})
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


class TestReferenceFineTune(_Win):
    def _setup_refs(self, w):
        w._on_live_frame(np.zeros((600, 800, 3), np.uint8))
        v = w.video
        v.begin_set_reference()
        for i in (1, 2, 3, 4):
            ref = v.reference()
            ref.set_point(i, PTS[i])
            v._ref_sel = i
            v.reference_point_added.emit(i)
        v.set_mode("idle")
        return v

    def test_last_placed_point_moves_and_is_saved(self):
        w = self.win()
        v = self._setup_refs(w)
        self.assertEqual(v.selected_reference_point(), 4)
        w._nudge_measure(1, 0)                                           # Alt+Right
        self.assertEqual(v.reference().points[4], (441, 550))
        self.assertEqual(v._mag_src, (441, 550))                         # magnifier follows
        self.assertIn("punt 4", v._mag_label(4))
        self.assertEqual(tuple(self.cfg.get("reference")["points"]["4"]), (441, 550))
        w._nudge_measure(0, -1)
        self.assertEqual(v.reference().points[4], (441, 549))

    def test_measurement_follows_and_measure_click_takes_over(self):
        w = self.win()
        v = self._setup_refs(w)
        v.set_measure_point((500, 300))                                  # measuring: Alt+arrows -> measuring point
        self.assertIsNone(v.selected_reference_point())
        v.select_reference_point(1)
        before = v._measure_cm
        w._nudge_measure(-5, 0)
        self.assertEqual(v.reference().points[1], (295, 50))
        self.assertNotEqual(v._measure_cm, before)                       # same point, moved null line
        self.assertEqual(v._measure_point, (500, 300))
        v.clear_measurement()
        self.assertIsNone(v.selected_reference_point())
        w._nudge_measure(1, 0)
        self.assertEqual(v.reference().points[1], (295, 50))             # nothing selected: nothing moves

    def test_alt_click_selects_point(self):
        w = self.win()
        v = self._setup_refs(w)
        v.resize(800, 600)
        v.grab()
        v.select_reference_point(None)
        pos = v._src_to_widget(PTS[2])
        ev = mock.Mock()
        ev.position.return_value = QPointF(pos.x() + 3, pos.y() - 2)
        ev.button.return_value = Qt.LeftButton
        ev.modifiers.return_value = Qt.AltModifier
        v.mousePressEvent(ev)
        self.assertEqual(v.selected_reference_point(), 2)
        self.assertEqual(v.reference().points[2], PTS[2])               # selecting does not move it

    def test_review_moves_measuring_point_not_reference(self):
        w = self.win()
        v = self._setup_refs(w)
        w._review_mode = True
        v.set_measure_point((500, 300))
        v.select_reference_point(3)
        w._nudge_measure(1, 0)
        self.assertEqual(v.reference().points[3], PTS[3])
        self.assertEqual(v._measure_point, (501, 300))


class TestSettingsFile(_Win):
    def test_export_import_round_trip_to_other_laptop(self):
        w = self.win()
        s = w.settings
        s.save_profile_as("Jury A")
        s._key_edits["foul"].setKeySequence("J")
        s.look.boxes["null"].width.setValue(2.5)
        s.look.boxes["measure"].style.setCurrentIndex(2)
        s.look.mag_factor.setCurrentIndex(2)
        path = os.path.join(self.tmp.name, "mijn.vto-settings")
        w._export_settings(path)
        self.assertIn("Ge\u00ebxporteerd", s.io_label.text())
        data = json.load(open(path, encoding="utf-8"))
        self.assertEqual(data["format"], "vto-settings")
        self.assertEqual(data["shortcut_profiles"], {"Jury A": {"foul": "J"}})
        self.assertNotIn("hw_accel", data["look"]["line_render"])

        other = Config(os.path.join(self.tmp.name, "other.json"))       # the other laptop
        other.set("updates", {"check_on_start": False})
        other.set("shortcut_profiles", {"Jury A": {"valid": "V"}, "Eigen": {"next_athlete": "K"}})
        other.set("shortcut_profile", "Jury A")
        other.set("line_render", {"hw_accel": False})
        w2 = self.win(other)
        w2._import_settings(path)
        self.assertIn("1 bijgewerkt", w2.settings.io_label.text())
        self.assertEqual(other.get("shortcut_profiles"), {"Jury A": {"foul": "J"}, "Eigen": {"next_athlete": "K"}})
        self.assertIn("J", w2._shortcuts)                                 # active profile updated at once
        self.assertEqual(w2.settings.line_style("null")["width"], 2.5)
        self.assertEqual(w2.video.line_style("measure")["style"], "dot")
        self.assertEqual(w2.video._mag["factor"], 8)
        self.assertFalse(other.get("line_render")["hw_accel"])           # this computer's choice kept
        w3 = self.win(Config(other.path))                                 # remembered after restart
        self.assertEqual(w3.settings.line_style("null")["width"], 2.5)

    def test_bad_files_refused(self):
        w = self.win()
        for content, reason in (("{nope", "niet gelezen"), (json.dumps({"a": 1}), "geen VTO"),
                                (json.dumps({"format": "vto-settings", "version": 99}), "nieuwere")):
            p = os.path.join(self.tmp.name, "bad.json")
            open(p, "w").write(content)
            w._import_settings(p)
            self.assertIn(reason, w.settings.io_label.text())
            self.assertTrue(w.settings.io_label.property("warn"))
        self.assertEqual(self.cfg.get("shortcut_profiles"), {})

    def test_damaged_values_never_break_the_next_start(self):
        w = self.win()
        p = os.path.join(self.tmp.name, "kapot.vto-settings")
        json.dump({"format": "vto-settings", "version": 1, "shortcut_profiles": {"A": {"foul": 5}},
                   "look": {"magnifier": {"factor": "abc"}, "null_line": {"width": "dik", "opacity": None,
                                                                          "color": 123},
                            "reference_line": "x", "line_render": {"antialias": 0}}}, open(p, "w"))
        w._import_settings(p)
        self.assertEqual(self.cfg.get("magnifier"), {"enabled": True, "factor": 4})
        self.assertEqual(self.cfg.get("null_line")["width"], 1.0)
        self.assertEqual(self.cfg.get("null_line")["color"], "#ff2d2d")
        self.assertEqual(self.cfg.get("shortcut_profiles"), {"A": {}})
        self.assertFalse(self.cfg.get("line_render")["antialias"])
        cfg = Config(self.path)                                           # even a broken config.json
        cfg.set("magnifier", {"factor": "abc"})
        cfg.set("measure_line", {"width": [1], "color": None})
        cfg.save()
        w2 = self.win(Config(self.path))                                  # starts fine
        self.assertEqual(w2.video._mag["factor"], 4)
        self.assertEqual(w2.video.line_style("measure")["color"], "#00e0a4")
        for bad in ([1], {"x": 1}, "v2"):
            open(p, "w").write(json.dumps({"format": "vto-settings", "version": bad}))
            w._import_settings(p)
            self.assertIn("beschadigd", w.settings.io_label.text())

    def test_standard_never_overwritten(self):
        data = {"shortcut_profiles": {"Standaard": {"foul": "Q"}, "B": {}}, "look": {}}
        cfg = Config(os.path.join(self.tmp.name, "c.json"))
        settings_io.apply(cfg, data, "Standaard")
        self.assertEqual(cfg.get("shortcut_profiles"), {"B": {}})


if __name__ == "__main__":
    unittest.main()
