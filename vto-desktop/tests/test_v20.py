"""0.4.0: layout (top bar, sliding Review block, overlay menu), Cam Control status, smooth styled lines,
line settings, shortcut PDF, magnifier and shortcut profiles."""
import os
import re
import socket
import sys
import tempfile
import threading
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtCore import QEvent, QPointF, QRectF  # noqa: E402
from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

app = QApplication.instance() or QApplication([])

from vto.config import Config  # noqa: E402
from vto.core import burn, lines  # noqa: E402
from vto.hardware.zowiecam import ZowieCamController  # noqa: E402
from vto.ui import shortcuts  # noqa: E402
from vto.ui.cam_status import CamMonitor, LinkState  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402
from vto.ui.shortcut_pdf import groups, write_pdf  # noqa: E402
from vto.ui.video_view import VideoView  # noqa: E402

PTS = {1: (300, 50), 2: (360, 550), 3: (400, 50), 4: (460, 550)}     # slanted null line


def _spin(ms=400):
    t0 = time.time()
    while time.time() - t0 < ms / 1000:
        app.processEvents()
        time.sleep(0.01)


def _view(opts=None, styles=None, pts=PTS):
    v = VideoView()
    v.resize(800, 600)
    v.set_frame(np.full((600, 800, 3), 40, np.uint8))
    ref = v.reference()
    for i, p in pts.items():
        ref.set_point(i, p)
    v.set_reference(ref)
    v.set_line_styles(styles or {}, opts or {})
    return v


def _row(img, y, x0=250, x1=420):
    return [img.pixelColor(x, y).red() for x in range(x0, x1)]


class _Win(unittest.TestCase):
    def make(self, extra=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "s.json")
        cfg = Config(self.path)
        cfg.set("updates", {"check_on_start": False})
        for k, v in (extra or {}).items():
            cfg.set(k, v)
        cfg.save()
        self.cfg = cfg
        w = MainWindow(cfg)
        w._ndi_started = True
        w.resize(1500, 950)
        return w

    def tearDown(self):
        for w in getattr(self, "wins", []):
            w.results.close()
            w.close()
        if hasattr(self, "tmp"):
            self.tmp.cleanup()


class TestLayout(_Win):
    def setUp(self):
        self.win = self.make()
        self.wins = [self.win]
        self.win.show()
        self.win._on_live_frame(np.zeros((720, 1280, 3), np.uint8))
        _spin(100)

    def test_top_bar_order_and_settings_tabs(self):
        w = self.win
        bar = w.start_btn.parentWidget().layout()
        order = [bar.indexOf(x) for x in (w.settings_btn, w.results_btn, w.live_btn, w.up_next_btn, w.start_btn)]
        self.assertEqual(order, sorted(order))
        self.assertEqual(order[-1], order[-2] + 1)                       # Start right after Volgorde-scherm
        self.assertGreater(bar.indexOf(w.measure_btn.parentWidget()), order[-1])
        self.assertGreater(bar.indexOf(w.mode_btn), bar.indexOf(w.measure_btn.parentWidget()))
        self.assertFalse(hasattr(w, "analysis_btn") or hasattr(w, "competition_btn"))
        tabs = [w.settings.tabs.tabText(i) for i in range(w.settings.tabs.count())]
        self.assertEqual(tabs[-5:], ["Meten", "Wedstrijd", "Kalibratie", "HSS-camera's", "Shortcuts"])
        self.assertIs(w.folder_btn, w.settings.folder_btn)               # Opslaan lives in Instellingen
        self.assertEqual(w.prefix_edit.text(), "VTO_sprong")
        self.assertLessEqual(w.active_source_label.width(), w.SOURCE_LABEL_W)
        self.assertTrue(w.photo_view_btn.isVisible())
        self.assertFalse(w.overlay_menu.isVisible() or w.verdict_panel.isVisible())

    def test_review_slides_over_live_video_keeps_size(self):
        w = self.win
        w._clip_frames = [np.zeros((720, 1280, 3), np.uint8)] * 5
        w._clip_fps = 100.0
        w.mode_btn.setEnabled(True)
        size, h = w.video.size(), w.bottom.height()
        w.mode_btn.setChecked(True)
        self.assertTrue(w.review.isVisible())                            # slides in immediately
        _spin(400)
        self.assertFalse(w.record_btn.isVisible())                       # Live block covered
        self.assertTrue(w.overlay_menu.isVisible())
        self.assertIs(w.overlay_menu.parentWidget(), w.video)            # over the picture
        self.assertEqual((w.video.size(), w.bottom.height()), (size, h))
        self.assertEqual(w.bottom.review.y(), 0)
        self.assertIsNotNone(w.video._mag_keepout)
        self.assertTrue(w.measure_btn.isVisible() and w.mode_btn.isVisible())
        w.mode_btn.setChecked(False)                                     # Back to Live
        _spin(400)
        self.assertTrue(w.record_btn.isVisible())
        self.assertFalse(w.review.isVisible() or w.overlay_menu.isVisible())
        self.assertEqual(w.video.size(), size)
        self.assertIsNone(w.video._mag_keepout)

    def test_fixed_height_fits_review_with_verdict(self):
        b = self.win.bottom
        self.win.verdict_panel.setVisible(True)
        self.assertGreaterEqual(b.height(), b.review.sizeHint().height())
        self.assertGreaterEqual(b.height(), b.live.sizeHint().height())


class TestCamStatus(_Win):
    def test_link_state_needs_two_misses(self):
        s = LinkState()
        self.assertEqual(s.connecting(), "wait")
        self.assertEqual(s.result(True), "ok")
        self.assertEqual(s.result(False), "ok")                          # one lost answer: no flashing
        self.assertEqual(s.result(False), "lost")
        self.assertEqual(s.result(True), "ok")                           # back by itself

    def test_button_colours_and_status_line(self):
        w = self.make()
        self.wins = [w]
        answers = []
        w._start_cam_monitor(lambda: answers.pop(0) if answers else False)
        self.assertEqual(w.camera_bar.connect_btn.property("camstate"), "wait")
        w._stop_cam_monitor()
        w._on_cam_answer(True)
        self.assertEqual(w.camera_bar.connect_btn.property("camstate"), "ok")
        self.assertIn("antwoordt", w.status_label.text())
        w._on_cam_answer(False)
        w._on_cam_answer(False)
        self.assertEqual(w.camera_bar.connect_btn.property("camstate"), "lost")
        self.assertIn("weggevallen", w.status_label.text())
        self.assertIn("WEGGEVALLEN", w.camera_bar.toggle_btn.text())
        w._on_cam_answer(True)
        self.assertEqual(w.camera_bar.connect_btn.text(), "Verbonden")
        self.assertIn("weer", w.status_label.text())

    def test_monitor_thread_reports(self):
        got = []
        m = CamMonitor(lambda: True, interval=0.05)
        m.answered.connect(got.append)
        m.start()
        _spin(300)
        m.stop()
        self.assertTrue(got and all(got))

    def test_visca_ping_answer_and_silence(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        srv.bind(("127.0.0.1", 0))
        port = srv.getsockname()[1]

        def answer():
            data, addr = srv.recvfrom(64)
            if data[8:13] == bytes([0x81, 0x09, 0x04, 0x00, 0xFF]):
                srv.sendto(bytes([0x01, 0x11, 0x00, 0x04, 0, 0, 0, 1, 0x90, 0x50, 0x02, 0xFF]), addr)

        threading.Thread(target=answer, daemon=True).start()
        self.assertTrue(ZowieCamController("127.0.0.1", port=port).ping(timeout=1.0))
        self.assertFalse(ZowieCamController("127.0.0.1", port=port).ping(timeout=0.3))   # no answer
        srv.close()


class TestSmoothLines(unittest.TestCase):
    def test_antialiased_diagonal_has_soft_edges(self):
        smooth = _row(_view().snapshot_full(), 300)
        hard = _row(_view({"antialias": False}).snapshot_full(), 300)
        partial = lambda r: [v for v in r if 45 < v < 250]               # noqa: E731
        self.assertGreater(len(partial(smooth)), len(partial(hard)))
        self.assertTrue(any(v > 100 for v in smooth))

    def test_style_width_and_dash(self):
        thick = _view(styles={"null": {"width": 4}}, opts={"antialias": False}).snapshot_full()
        thin = _view(opts={"antialias": False}).snapshot_full()
        count = lambda img: sum(v > 150 for v in _row(img, 300, 300, 340))   # noqa: E731
        self.assertGreaterEqual(count(thick), count(thin) + 2)
        dashed = _view(styles={"null": {"style": "dash"}}, opts={"antialias": False}).snapshot_full()
        col = [max(_row(dashed, y, 290, 370)) for y in range(60, 540)]
        self.assertTrue(any(v > 150 for v in col) and any(v < 60 for v in col))
        hidden = _view(styles={"null": {"visible": False}}).snapshot_full()
        self.assertLess(max(_row(hidden, 300, 300, 340)), 60)

    def test_measurement_identical_whatever_the_look(self):
        results = []
        for opts, styles in (({}, {}), ({"antialias": False, "subpixel": False}, {}),
                             ({"scale_with_zoom": True}, {"null": {"width": 5, "style": "dot"}})):
            v = _view(opts, styles)
            v.set_measure_point((512.25, 333.75))
            results.append(v._measure_cm)
        self.assertEqual(len(set(results)), 1)

    def test_scale_with_zoom(self):
        v = _view({"scale_with_zoom": True})
        v._zoom = 3.0
        from PySide6.QtGui import QPainter

        pens = []
        orig = QPainter.setPen
        QPainter.setPen = lambda self, p: (pens.append(p) if hasattr(p, "widthF") else None, orig(self, p))[1]
        try:
            v.snapshot_view()
        finally:
            QPainter.setPen = orig
        self.assertTrue(any(abs(p.widthF() - 3.0) < 1e-6 for p in pens))

    def test_burn_in_smooth_styled_original_untouched(self):
        f = np.zeros((300, 400, 3), np.uint8)
        pts = {1: (100.3, 0), 2: (180.7, 299), 3: (200, 0), 4: (280, 299)}
        out = burn.burn_reference(f, pts, ref_style={"style": "dot", "width": 2})
        self.assertEqual(f.max(), 0)
        row = out[150, 120:160, 2]
        self.assertTrue(any(0 < v < 200 for v in row))                   # soft edge = anti-aliased
        hard = burn.burn_reference(f, pts, opts={"antialias": False})
        self.assertFalse(any(0 < v < 200 for v in hard[150, 120:160, 2]))
        ref_col = [out[y, int(200 + 80 * y / 299) - 2:int(200 + 80 * y / 299) + 3].max() for y in range(20, 280)]
        self.assertTrue(any(v > 150 for v in ref_col) and any(v < 30 for v in ref_col))   # dotted
        self.assertEqual(lines.line_style("null", {"width": 99})["width"], lines.MAX_WIDTH)


class TestMagnifier(unittest.TestCase):
    def _ring(self, img, v):
        """Brightest pixel on the lens ring (light grey ring on a dark picture)."""
        lens = v._mag_lens(v._mag_centre())
        x = int(lens.center().x())
        best = max((img.pixelColor(x, y) for y in range(int(lens.top()) - 2, int(lens.top()) + 3)),
                   key=lambda c: c.red())
        return (best.red(), best.green(), best.blue())

    def test_lens_on_screen_only(self):
        v = _view()
        v.show()
        v.grab()
        v._mag_pos = QPointF(330, 300)
        screen = v.grab().toImage()
        self.assertGreater(self._ring(screen, v)[0], 150)
        lens = v._mag_lens(v._mag_centre())
        self.assertLess(self._ring(v.snapshot_view(), v)[0], 100)           # never in photos
        self.assertEqual(lens.width(), 160)
        v.set_magnifier(False, 4)
        self.assertLess(self._ring(v.grab().toImage(), v)[0], 100)
        v.leaveEvent(QEvent(QEvent.Leave))
        self.assertIsNone(v._mag_centre())

    def test_follows_nudged_point_and_avoids_edges_and_menu(self):
        v = _view()
        v.grab()
        v.set_measure_point((500, 300))
        v._mag_pos = QPointF(10, 10)
        v.nudge_measure(1, 0)
        self.assertEqual(v._mag_centre(), v._src_to_widget((501, 300)))
        lens = v._mag_lens(QPointF(790, 20))                              # top-right corner: flips inside
        self.assertTrue(QRectF(0, 0, 800, 600).contains(lens))
        v.set_mag_keepout(QRectF(0, 0, 200, 600))
        lens = v._mag_lens(QPointF(150, 300))
        self.assertFalse(lens.intersects(QRectF(0, 0, 200, 600)))


class TestLineSettings(_Win):
    def test_settings_saved_applied_and_restored(self):
        w = self.make()
        self.wins = [w]
        box = w.settings.look.boxes["reference"]
        box.width.setValue(2.5)
        box.style.setCurrentIndex(box.style.findData("dash"))
        self.assertEqual(self.cfg.get("reference_line")["width"], 2.5)
        self.assertEqual(w.video.line_style("reference")["style"], "dash")
        w.settings.look.antialias.setChecked(False)
        w.settings.look.zoom_mode.setCurrentIndex(1)
        self.assertEqual(self.cfg.get("line_render")["antialias"], False)
        self.assertTrue(w.video._render["scale_with_zoom"])
        w.settings.look.mag_factor.setCurrentIndex(2)
        self.assertEqual(w.video._mag, {"enabled": True, "factor": 8})
        self.assertIn("Niet ondersteund", w.settings.look.hw_note.text())   # no OpenGL here: normal drawing
        self.assertFalse(w._hw_active)
        w2 = MainWindow(Config(self.path))
        w2._ndi_started = True
        self.wins.append(w2)
        self.assertEqual(w2.settings.line_style("reference")["width"], 2.5)
        self.assertFalse(w2.settings.look.antialias.isChecked())
        self.assertEqual(w2.video._mag["factor"], 8)

    def test_defaults_from_plan(self):
        for k, colour in (("null", "#ff2d2d"), ("reference", "#ff6b35"), ("measure", "#00e0a4")):
            st = lines.line_style(k)
            self.assertEqual((st["color"], st["width"], st["style"], st["opacity"], st["visible"]),
                             (colour, 1.0, "solid", 1.0, True))
        self.assertEqual(lines.render_opts(), {"antialias": True, "subpixel": True, "scale_with_zoom": False,
                                               "hw_accel": True})


class TestShortcutPdf(unittest.TestCase):
    def test_one_a4_page_with_current_keys(self):
        keys = dict(shortcuts.DEFAULTS, foul="")
        flat = [k for _g, items in groups(keys) for k in items]
        foul_desc = next(d for _k, a, d, _w in shortcuts.KEYS if a == "foul")
        self.assertIn(("\u2014", foul_desc), flat)                       # no key = dash
        self.assertIn(("G", next(d for _k, a, d, _w in shortcuts.KEYS if a == "valid")), flat)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "keys.pdf")
            write_pdf(path, keys, "Jury A")
            data = open(path, "rb").read()
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertEqual(len(re.findall(rb"/Type\s*/Page\b(?!s)", data)), 1)
        self.assertRegex(data, rb"/MediaBox\s*\[\s*0\s+0\s+595")


class TestProfiles(_Win):
    def test_standard_locked_save_rename_delete(self):
        w = self.make()
        self.wins = [w]
        s = w.settings
        self.assertEqual(s.active_profile(), "Standaard")
        self.assertFalse(s._key_edits["foul"].isEnabled())
        self.assertFalse(s.save_profile_as("standaard"))                 # reserved name
        self.assertTrue(s.save_profile_as("Jury A"))
        self.assertTrue(s._key_edits["foul"].isEnabled())
        s._key_edits["foul"].setKeySequence(QKeySequence("J"))
        self.assertEqual(self.cfg.get("shortcut_profiles"), {"Jury A": {"foul": "J"}})
        self.assertEqual(self.cfg.get("shortcut_profile"), "Jury A")
        self.assertIn("J", w._shortcuts)
        self.assertFalse(s.save_profile_as("jury a"))                    # duplicate
        self.assertTrue(s.rename_profile("Jury B"))
        self.assertEqual(self.cfg.get("shortcut_profiles"), {"Jury B": {"foul": "J"}})
        s.select_profile("Standaard")
        self.assertIn("X", w._shortcuts)
        self.assertEqual(self.cfg.get("shortcut_profiles"), {"Jury B": {"foul": "J"}})   # kept
        s.select_profile("Jury B")
        s.delete_profile()
        self.assertEqual((self.cfg.get("shortcut_profiles"), s.active_profile()), ({}, "Standaard"))

    def test_migration_and_start_question(self):
        w = self.make({"shortcuts": {"next_athlete": "K"}})              # 0.3.9 config
        self.wins = [w]
        self.assertEqual(self.cfg.get("shortcut_profiles"), {"Mijn toetsen": {"next_athlete": "K"}})
        self.assertEqual(w.settings.active_profile(), "Mijn toetsen")
        w.show()
        _spin(100)
        box = w._keys_box
        self.assertIn("standaard sneltoetsen", box.text())
        self.assertIs(box.defaultButton(), box.button(QMessageBox.No))           # Enter = Nee
        box.button(QMessageBox.Yes).click()
        _spin(50)
        self.assertEqual(w.settings.active_profile(), "Standaard")
        self.assertIn("Mijn toetsen", self.cfg.get("shortcut_profiles"))

    def test_no_question_with_standard(self):
        w = self.make()
        self.wins = [w]
        w.show()
        _spin(100)
        self.assertIsNone(getattr(w, "_keys_box", None))


if __name__ == "__main__":
    unittest.main()


class TestBranding(_Win):
    def test_logo_top_left_before_source(self):
        w = self.make()
        self.wins = [w]
        bar = w.start_btn.parentWidget().layout()
        self.assertEqual(bar.indexOf(w.logo), 0)
        from PySide6.QtWidgets import QLabel

        pix = w.logo.findChild(QLabel, "brand-logo").pixmap()
        self.assertFalse(pix.isNull())
        self.assertEqual(pix.height(), 52)

    def test_splash_five_seconds_versions_then_main(self):
        from vto.ui.branding import SPLASH_S, Splash

        self.assertEqual(SPLASH_S, 5.0)
        shown = []
        s = Splash("0.4.0", seconds=0.2, check_latest=False)
        s.start()
        s.then(lambda: shown.append(1))
        self.assertEqual(s.version_label.text(), "Versie 0.4.0")
        self.assertFalse(s.latest_label.isVisible())                    # nothing known: nothing shown
        s.show_latest("0.4.1")
        self.assertIn("0.4.1", s.latest_label.text())
        s.show_latest("0.4.0")
        self.assertEqual(s.latest_label.text(), "Dit is de nieuwste versie")
        _spin(400)
        self.assertEqual(shown, [1])
        self.assertFalse(s.isVisible())
        s.then(lambda: shown.append(2))                                  # already over: at once
        self.assertEqual(shown, [1, 2])

    def test_splash_click_skips_and_no_answer_shows_nothing(self):
        from vto.ui.branding import Splash

        done = []
        s = Splash("0.4.0", seconds=30)                                  # dev build: no repo -> no answer
        s.start(done.append(0) or (lambda: done.append(1)))
        _spin(300)
        self.assertFalse(s.latest_label.isVisible())
        s.mousePressEvent(None)
        self.assertEqual(done, [0, 1])
