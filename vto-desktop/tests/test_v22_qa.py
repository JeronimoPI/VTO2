"""QA (testing agent) for v22: windowed exit flush, overlay anti-aliasing, reference fine-tune, settings export/import."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from vto.config import Config  # noqa: E402
from vto.core import geometry, overlay, settings_io  # noqa: E402
from vto.ui import shortcuts  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402

PTS = {1: (300, 50), 2: (340, 550), 3: (400, 50), 4: (440, 550)}


# ---- BUG: exit without console ----------------------------------------------------------
class TestWindowedExit(unittest.TestCase):
    def _run(self, code):
        return subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)

    def test_subprocess_none_streams(self):
        r = self._run("import sys, os; import main; sys.stdout=None; sys.stderr=None; main.flush_streams(); os._exit(0)")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_subprocess_old_code_would_crash(self):
        # proves the simulation is valid: the old call crashes in the same environment
        r = self._run("import sys; sys.stdout=None; sys.stdout.flush()")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("'NoneType' object has no attribute 'flush'", r.stderr)

    def test_subprocess_real_streams_flushed(self):
        r = self._run("import sys, os; import main; print('hello', end=''); sys.stderr.write('err'); main.flush_streams(); os._exit(0)")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "hello")
        self.assertEqual(r.stderr, "err")

    def test_closed_stream_ok(self):
        import io
        import main as vto_main
        s = io.StringIO()
        s.close()
        with mock.patch.object(sys, "stdout", s), mock.patch.object(sys, "stderr", None):
            vto_main.flush_streams()

    def test_full_main_exit_path_with_none_streams(self):
        # run real main() with app.exec patched to return immediately, stdout/stderr None
        code = (
            "import sys, os\n"
            "os.environ['QT_QPA_PLATFORM']='offscreen'\n"
            "import tempfile\n"
            "sys.stdout=None; sys.stderr=None\n"
            "import main\n"
            "from PySide6.QtWidgets import QApplication\n"
            "QApplication.exec = lambda self: 0\n"
            "import vto.ui.main_window as mw\n"
            "orig = mw.MainWindow.__init__\n"
            "def init(self, *a, **k):\n"
            "    orig(self, *a, **k); self._ndi_started = True\n"
            "mw.MainWindow.__init__ = init\n"
            "import vto.config as c\n"
            "d = tempfile.mkdtemp()\n"
            "oc = c.Config.__init__\n"
            "c.Config.__init__ = lambda self, path=None: oc(self, os.path.join(d, 's.json'))\n"
            "sys.argv=['main.py']\n"
            "main.main()\n"
        )
        r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=90)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertNotIn("flush", r.stderr)


# ---- overlay anti-aliasing ----------------------------------------------------------
class TestOverlayAA(unittest.TestCase):
    def test_partial_alpha_and_steep_lines(self):
        frame = np.full((120, 160, 3), 40, np.uint8)
        for p1, p2 in [((10.0, 0.0), (150.0, 119.0)), ((80.3, 0.0), (80.3, 119.0)), ((0.0, 30.0), (159.0, 70.0))]:
            line = geometry.line_through(p1, p2)
            hard = overlay.apply_overlay(frame, line, "behind", (200, 100, 0), 0.5)
            soft = overlay.apply_overlay(frame, line, "behind", (200, 100, 0), 0.5, antialias=True)
            self.assertEqual(soft.dtype, np.uint8)
            d = np.abs(soft.astype(int) - hard.astype(int)).max(axis=2)
            ys, xs = np.mgrid[0:120, 0:160]
            dist = np.abs(line[0] * xs + line[1] * ys + line[2])
            self.assertEqual(int(d[dist > 1.0].max()), 1 if d[dist > 1.0].max() else 0)  # rounding at most 1
            self.assertTrue((frame == 40).all())

    def test_no_side_or_zero_alpha(self):
        f = np.random.randint(0, 255, (20, 20, 3), np.uint8)
        line = geometry.line_through((5.0, 0.0), (9.0, 19.0))
        self.assertTrue((overlay.apply_overlay(f, line, None, (0, 0, 255), 1, antialias=True) == f).all())
        self.assertTrue((overlay.apply_overlay(f, line, "front", (0, 0, 255), 0, antialias=True) == f).all())
        self.assertTrue((overlay.apply_overlay(f, None, "front", (0, 0, 255), 1, antialias=True) == f).all())

    def test_front_behind_complementary(self):
        f = np.zeros((50, 50, 3), np.uint8)
        line = geometry.line_through((10.0, 0.0), (30.0, 49.0))
        a = overlay.apply_overlay(f, line, "front", (0, 0, 255), 1, antialias=True)[:, :, 2].astype(int)
        b = overlay.apply_overlay(f, line, "behind", (0, 0, 255), 1, antialias=True)[:, :, 2].astype(int)
        self.assertTrue((np.abs(a + b - 255) <= 1).all())

    def test_default_render_antialias_on(self):
        from vto.core import lines
        self.assertTrue(lines.render_opts(None)["antialias"])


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

    def refs(self, w):
        w._on_live_frame(np.zeros((600, 800, 3), np.uint8))
        v = w.video
        v.begin_set_reference()
        for i in (1, 2, 3, 4):
            v.reference().set_point(i, PTS[i])
            v._ref_sel = i
            v.reference_point_added.emit(i)
        v.set_mode("idle")
        return v


# ---- reference fine-tune ----------------------------------------------------------
class TestFineTune(_Win):
    def test_clamped_at_frame_edge(self):
        w = self.win()
        v = self.refs(w)
        v.reference().set_point(4, (799, 599))
        v.select_reference_point(4)
        w._nudge_measure(1, 1)
        self.assertEqual(v.reference().points[4], (799.0, 599.0))

    def test_not_onto_partner(self):
        w = self.win()
        v = self.refs(w)
        v.reference().set_point(2, (300, 51))
        v.select_reference_point(2)
        w._nudge_measure(0, -1)
        self.assertEqual(tuple(v.reference().points[2]), (300, 51))

    def test_real_alt_arrow_key_events(self):
        w = self.win()
        v = self.refs(w)
        w.show()
        w.activateWindow()
        v.setFocus()
        QApplication.processEvents()
        QTest.keyClick(w, Qt.Key_Right, Qt.AltModifier)
        QTest.keyClick(w, Qt.Key_Down, Qt.AltModifier)
        QApplication.processEvents()
        self.assertEqual(tuple(v.reference().points[4]), (441, 551))
        self.assertEqual(tuple(self.cfg.get("reference")["points"]["4"]), (441, 551))
        # persisted in the file on disk
        with open(self.path, encoding="utf-8") as fh:
            self.assertEqual(tuple(json.load(fh)["reference"]["points"]["4"]), (441, 551))

    def test_measure_point_moves_when_nothing_selected(self):
        w = self.win()
        v = self.refs(w)
        v.set_measure_point((500, 300))
        w._nudge_measure(1, 0)
        self.assertEqual(tuple(v._measure_point), (501, 300))
        self.assertEqual(tuple(v.reference().points[4]), PTS[4])

    def test_esc_deselects(self):
        w = self.win()
        v = self.refs(w)
        v.set_measure_point((500, 300))
        v.select_reference_point(3)
        w._remove_measurement()
        self.assertIsNone(v.selected_reference_point())

    def test_reload_window_keeps_moved_point(self):
        w = self.win()
        v = self.refs(w)
        w._nudge_measure(-2, 0)
        w2 = self.win(Config(self.path))
        self.assertEqual(tuple(w2.video.reference().points[4]), (438, 550))


# ---- export / import ----------------------------------------------------------
class TestSettingsIO(_Win):
    def test_export_via_dialog_button(self):
        w = self.win()
        self.cfg.set("shortcut_profiles", {"Jan": {"nudge_left": "Ctrl+J"}})
        target = os.path.join(self.tmp.name, "out")
        with mock.patch("PySide6.QtWidgets.QFileDialog.getSaveFileName", return_value=(target, "")):
            w.settings.export_btn.click()
        files = [f for f in os.listdir(self.tmp.name) if f.startswith("out")]
        self.assertEqual(len(files), 1, files)
        self.assertTrue(files[0].endswith(".vto-settings"))
        data = json.load(open(os.path.join(self.tmp.name, files[0]), encoding="utf-8"))
        self.assertEqual(data["format"], "vto-settings")
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["shortcut_profiles"], {"Jan": {"nudge_left": "Ctrl+J"}})
        self.assertNotIn("hw_accel", data["look"]["line_render"])
        self.assertIn("Ge\u00ebxporteerd", w.settings.io_label.text())
        self.assertFalse(w.settings.io_label.property("warn"))

    def test_import_via_dialog_button_keeps_hw_accel(self):
        src = os.path.join(self.tmp.name, "in.vto-settings")
        json.dump({"format": "vto-settings", "version": 1,
                   "shortcut_profiles": {"Piet": {"nudge_left": "Ctrl+P"}, "Standaard": {"x": "y"}},
                   "look": {"null_line": {"color": "#00ff00", "width": 3},
                            "line_render": {"antialias": False, "hw_accel": True}}}, open(src, "w"))
        self.cfg.set("line_render", {"antialias": True, "hw_accel": False})
        self.cfg.set("shortcut_profiles", {"Jan": {"nudge_left": "Ctrl+J"}})
        w = self.win()
        with mock.patch("PySide6.QtWidgets.QFileDialog.getOpenFileName", return_value=(src, "")):
            w.settings.import_btn.click()
        prof = self.cfg.get("shortcut_profiles")
        self.assertIn("Jan", prof)
        self.assertIn("Piet", prof)
        self.assertNotIn(shortcuts.STANDARD, prof)
        self.assertFalse(self.cfg.get("line_render")["hw_accel"])
        self.assertFalse(self.cfg.get("line_render")["antialias"])
        self.assertFalse(w.video._render["antialias"])
        self.assertEqual(self.cfg.get("null_line")["color"], "#00ff00")
        self.assertIn("Ge\u00efmporteerd", w.settings.io_label.text())

    def test_import_active_profile_shortcuts_refresh(self):
        self.cfg.set("shortcut_profiles", {"Jan": {"nudge_left": "Ctrl+J"}})
        self.cfg.set("shortcut_profile", "Jan")
        w = self.win()
        src = os.path.join(self.tmp.name, "in.vto-settings")
        json.dump({"format": "vto-settings", "version": 1,
                   "shortcut_profiles": {"Jan": {"nudge_left": "Ctrl+K"}}, "look": {}}, open(src, "w"))
        w._import_settings(src)
        self.assertEqual(self.cfg.get("shortcuts")["nudge_left"], "Ctrl+K")
        from PySide6.QtGui import QShortcut
        keys = [s.key().toString() for s in w.findChildren(QShortcut)]
        self.assertIn("Ctrl+K", keys)

    def _bad(self, content):
        self.cfg.set("shortcut_profiles", {"Jan": {"a": "b"}})
        w = self.win()
        before = json.dumps(self.cfg.get("shortcut_profiles"))
        src = os.path.join(self.tmp.name, "bad.vto-settings")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write(content)
        w._import_settings(src)
        self.assertTrue(w.settings.io_label.property("warn"))
        self.assertEqual(json.dumps(self.cfg.get("shortcut_profiles")), before)
        return w

    def test_bad_files(self):
        for c in ["{not json", json.dumps({"format": "other"}), json.dumps({"format": "vto-settings", "version": 2}),
                  json.dumps([1, 2]), json.dumps({"format": "vto-settings", "version": 1, "shortcut_profiles": [1]})]:
            with self.subTest(c=c):
                self._bad(c)

    def test_non_numeric_version(self):
        self._bad(json.dumps({"format": "vto-settings", "version": "x"}))

    def test_list_version_does_not_crash(self):
        self._bad(json.dumps({"format": "vto-settings", "version": [1]}))

    def test_missing_file(self):
        w = self.win()
        w._import_settings(os.path.join(self.tmp.name, "nope.vto-settings"))
        self.assertTrue(w.settings.io_label.property("warn"))

    def test_corrupt_magnifier_value_does_not_crash(self):
        w = self.win()
        src = os.path.join(self.tmp.name, "m.vto-settings")
        json.dump({"format": "vto-settings", "version": 1, "shortcut_profiles": {},
                   "look": {"magnifier": {"enabled": True, "factor": "abc"}}}, open(src, "w"))
        try:
            w._import_settings(src)   # should refuse or sanitise, not raise
        except Exception as exc:
            self.fail(f"import raised {exc!r}")
        # and the next start must still work with the stored config
        try:
            self.win(Config(self.path))
        except Exception as exc:
            self.fail(f"restart after bad import raised {exc!r}")

    def test_round_trip_two_laptops(self):
        self.cfg.set("shortcut_profiles", {"Jan": {"nudge_left": "Ctrl+J"}})
        self.cfg.set("measure_line", {"color": "#123456", "width": 4})
        self.cfg.set("magnifier", {"enabled": False, "factor": 8})
        out = os.path.join(self.tmp.name, "x.vto-settings")
        settings_io.write(out, self.cfg, "0.4.1")
        other = Config(os.path.join(self.tmp.name, "other.json"))
        other.set("updates", {"check_on_start": False})
        other.set("line_render", {"hw_accel": True})
        w = self.win(other)
        w._import_settings(out)
        self.assertEqual(other.get("shortcut_profiles")["Jan"], {"nudge_left": "Ctrl+J"})
        self.assertEqual(other.get("measure_line")["color"], "#123456")
        self.assertEqual(other.get("magnifier"), {"enabled": False, "factor": 8})
        self.assertTrue(other.get("line_render")["hw_accel"])
        self.assertEqual(w.video._mag, {"enabled": False, "factor": 8})


if __name__ == "__main__":
    unittest.main()
