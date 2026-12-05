"""0.3.5: frame interpolation, clip duration, REC badge, missing-frames warning, App Nap."""
import os
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from vto.video import interp, recorder  # noqa: E402
from vto.video.interp import Interpolator, Timeline, flow_interpolate  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def scene(x, w=320, h=180):
    import cv2

    f = np.full((h, w, 3), 90, np.uint8)
    cv2.rectangle(f, (int(x), 70), (int(x) + 40, 110), (30, 200, 240), -1)
    return f


def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


class TestTimeline(unittest.TestCase):
    def test_60fps_2x_times_and_kinds(self):
        tl = Timeline(10, 60.0, 2)
        self.assertEqual(tl.count, 19)
        self.assertEqual(tl.virtual_fps, 120.0)
        self.assertEqual([round(tl.time_ms(v), 3) for v in range(3)], [0.0, 8.333, 16.667])
        self.assertEqual([tl.is_original(v) for v in range(3)], [True, False, True])
        self.assertEqual(tl.split(5), (2, 1))
        self.assertAlmostEqual(tl.time_ms(tl.count - 1), Timeline(10, 60.0, 1).time_ms(9))  # same duration

    def test_factors_and_rates(self):
        for fps in (25, 30, 50, 59.94, 100, 120):
            for f in (1, 2, 4, 8):
                tl = Timeline(121, fps, f)
                self.assertEqual(tl.count, 120 * f + 1)
                self.assertAlmostEqual(tl.time_ms(tl.count - 1), 120 * 1000 / fps, places=6)

    def test_nearest_original(self):
        tl = Timeline(10, 60.0, 4)
        self.assertEqual([tl.nearest_original(v) for v in (4, 5, 6, 7, 8)], [1, 1, 2, 2, 2])
        self.assertEqual(tl.nearest_original(tl.count - 1), 9)


class TestFlow(unittest.TestCase):
    def test_real_inbetween_not_a_copy(self):
        a, b, truth = scene(100), scene(130), scene(115)
        mid = flow_interpolate(a, b, 0.5)
        err = lambda x: float(np.abs(x.astype(int) - truth).mean())  # noqa: E731
        self.assertLess(err(mid), err(a) / 2)
        self.assertLess(err(mid), err((a.astype(int) + b) // 2) * 0.8)       # better than blending
        self.assertFalse(np.array_equal(mid, a) or np.array_equal(mid, b))
        self.assertEqual(mid.shape, a.shape)


class TestInterpolator(unittest.TestCase):
    def setUp(self):
        self.frames = [scene(50 + 6 * i) for i in range(12)]

    def test_background_fill_cache_and_ready_callback(self):
        ready = []
        it = Interpolator(self.frames, Timeline(12, 60, 4), radius=2, on_ready=ready.append)
        try:
            self.assertIs(it.get(8), self.frames[2])               # originals are never computed
            self.assertIsNone(it.get(9))
            it.request(9)
            end = time.monotonic() + 30
            while it.pending() and time.monotonic() < end:
                time.sleep(0.02)
            time.sleep(0.2)
            self.assertIsNotNone(it.get(9))
            self.assertIn(9, ready)
            self.assertEqual(it.missing(1, 17), [])                 # +-2 originals both directions
        finally:
            it.close()

    def test_new_request_cancels_old_work(self):
        it = Interpolator(self.frames, Timeline(12, 60, 8), radius=10)
        try:
            with mock.patch.object(it, "compute", side_effect=lambda v: time.sleep(0.05)):
                it.request(4)
                it.request(80)
                self.assertTrue(all(abs(v - 80) <= 80 for _d, v, _g in it._queue))
                gens = {g for _d, _v, g in it._queue}
                self.assertEqual(gens, {it._gen})
        finally:
            it.close()

    def test_cache_limit_and_clear(self):
        it = Interpolator(self.frames, Timeline(12, 60, 2), cache_mb=64)
        try:
            it.cache_bytes = self.frames[0].nbytes * 3
            for v in (1, 3, 5, 7):
                it.compute(v)
            self.assertLessEqual(len(it._cache), 3)
            self.assertIsNone(it.get(1))                            # oldest evicted
            it.clear()
            self.assertIsNone(it.get(7))
        finally:
            it.close()

    def test_rife_missing_falls_back_with_notice(self):
        notes = []
        with mock.patch.object(interp, "rife_executable", return_value=None):
            it = Interpolator(self.frames, Timeline(12, 60, 2), method="rife", on_notice=notes.append)
        try:
            self.assertEqual(it.method, "flow")
            self.assertTrue(notes and "RIFE" in notes[0])
        finally:
            it.close()

    def test_rife_error_falls_back(self):
        notes = []
        with mock.patch.object(interp, "rife_executable", return_value="/x/rife"):
            it = Interpolator(self.frames, Timeline(12, 60, 2), method="rife", on_notice=notes.append)
        try:
            with mock.patch.object(interp, "rife_interpolate", side_effect=OSError("no vulkan")):
                img = it.compute(1)
            self.assertEqual(img.shape, self.frames[0].shape)
            self.assertEqual(it.method, "flow")
            self.assertTrue(any("mislukt" in n for n in notes))
        finally:
            it.close()


class TestMissingFrames(unittest.TestCase):
    def test_warning_text(self):
        txt = recorder.missing_frames_warning({"frames": 712, "expected": 960, "nominal": 120.0})
        self.assertIn("712 van de verwachte 960 beelden (74 %)", txt)
        self.assertIn("120 fps", txt)

    def test_no_warning(self):
        self.assertEqual(recorder.missing_frames_warning({"frames": 930, "expected": 960, "nominal": 120}), "")
        self.assertEqual(recorder.missing_frames_warning({"frames": 100, "expected": None, "nominal": None}), "")
        self.assertEqual(recorder.missing_frames_warning({}), "")


class TestAppNap(unittest.TestCase):
    def test_plist_and_call(self):
        from vto.system import appnap

        with open(os.path.join(ROOT, "vto.spec"), encoding="utf-8") as fh:
            self.assertIn('"NSAppSleepDisabled": True', fh.read())
        with mock.patch.object(appnap.sys, "platform", "linux"):
            self.assertFalse(appnap.disable_app_nap())


class TestResultsMigration(unittest.TestCase):
    def test_old_db_gets_columns_and_estimated_measurement(self):
        from vto.core.export import export_xlsx
        from vto.core.results import ResultsStore

        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "results.db")
            con = sqlite3.connect(db)
            con.execute("CREATE TABLE jumps (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, "
                        "clip_path TEXT UNIQUE, athlete TEXT, bib TEXT, club TEXT, category TEXT, competition TEXT,"
                        " discipline TEXT, grp TEXT, distance_cm REAL, auto_verdict TEXT, verdict TEXT, "
                        "overridden INTEGER DEFAULT 0, reason TEXT DEFAULT '')")
            con.commit()
            con.close()
            store = ResultsStore(db)
            jid = store.add_jump("a.mp4", {"name": "Jan"}, {})
            row = store.set_measurement(jid, 4.2, False, frame_index=12, between=(12, 13))
            self.assertEqual((row["estimated"], row["frame_index"], row["between_frames"]), (1, 12, "12-13"))
            row = store.set_measurement(jid, 3.0, False, frame_index=12)
            self.assertEqual(row["estimated"], 0)
            store.set_measurement(jid, 4.2, False, frame_index=12, between=(12, 13))
            from openpyxl import load_workbook

            path = export_xlsx(store.jumps(), os.path.join(d, "x.xlsx"))
            ws = load_workbook(path)["Sprongen"]
            head = [c.value for c in ws[1]]
            vals = dict(zip(head, [c.value for c in ws[2]]))
            self.assertEqual(vals["Meting op"], "geschat (tussenbeeld)")
            self.assertEqual(vals["Beeld"], 13)
            self.assertEqual(vals["Tussen originele beelden"], "13 / 14")
            store.close()


class TestWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = app()

    def setUp(self):
        from vto.config import Config
        from vto.ui.main_window import MainWindow

        self.tmp = tempfile.TemporaryDirectory()
        cfg = Config(os.path.join(self.tmp.name, "s.json"))
        cfg.set("updates", {"check_on_start": False})
        cfg.set("interpolation", {"enabled": True, "factor": 2, "show_info": True})
        self.win = MainWindow(cfg)
        self.cfg = cfg

    def tearDown(self):
        from PySide6.QtCore import QCoreApplication, QEvent

        if self.win._interp:
            self.win._interp.close()
        self.win.close()
        self.win.deleteLater()                  # no leaked top-level widgets slowing later tests
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.tmp.cleanup()

    def load(self, n=10, fps=60.0):
        w = self.win
        w._clip_frames = [scene(40 + 8 * i) for i in range(n)]
        w._clip_fps = fps
        w._timeline = None
        w._review_mode = True
        w.review.set_factor(self.win.settings.interp()["factor"])
        w._setup_interp()
        w._show_clip_frame(0)

    def wait_frame(self, v):
        end = time.monotonic() + 20
        while self.win._interp.get(v) is None and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.02)
        self.app.processEvents()

    def test_record_label_and_clip_settings(self):
        w = self.win
        self.assertEqual(w.record_btn.text(), "\u25cf Opnemen (\u22123 s / +5 s)")
        w.capture = mock.Mock(pre_seconds=3.0, post_seconds=5.0)
        w.settings.pre_spin.setValue(2.0)
        w.settings.post_spin.setValue(3.0)
        self.assertEqual(w.record_btn.text(), "\u25cf Opnemen (\u22122 s / +3 s)")
        self.assertEqual((w.capture.pre_seconds, w.capture.post_seconds), (2.0, 3.0))
        self.assertEqual((self.cfg.get("pre_seconds"), self.cfg.get("post_seconds")), (2.0, 3.0))
        self.assertEqual((w.settings.pre_spin.minimum(), w.settings.pre_spin.maximum()), (0.0, 5.0))
        self.assertEqual((w.settings.post_spin.minimum(), w.settings.post_spin.maximum()), (1.0, 5.0))
        w.settings.pre_spin.setValue(1.3)
        self.assertIn(w.settings.pre_spin.value(), (1.0, 1.5))     # 0.5 s steps
        w.capture = None

    def test_rec_badge_and_missing_frames_banner(self):
        w = self.win
        w.capture = mock.Mock(pre_seconds=3.0, post_seconds=5.0,
                              last_clip={"frames": 712, "expected": 960, "nominal": 120.0})
        w._on_recording_started()
        self.assertTrue(w._rec_timer.isActive())
        self.assertIn("REC", w.video._rec_badge)
        self.assertTrue(w.record_btn.property("recording"))              # red via the theme
        with mock.patch.object(w, "_load_clip"), mock.patch.object(w.results, "add_jump", return_value=1), \
                mock.patch.object(w, "_scan_recorded_clip"):
            w._on_recording_saved(os.path.join(self.tmp.name, "c.mp4"))
        self.assertIsNone(w.video._rec_badge)
        self.assertFalse(w._rec_timer.isActive())
        self.assertFalse(w.banner.isHidden())
        self.assertIn("712 van de verwachte 960", w.banner.text())
        w.capture = None

    def test_virtual_navigation_info_and_shortcuts(self):
        w = self.win
        self.load()
        self.assertEqual(w._timeline.count, 19)
        self.assertEqual(w.review.position.maximum(), 18)
        w._step_clip(1)
        self.assertEqual((w._virt, w._clip_index), (1, 0))
        self.wait_frame(1)
        lines, est = w.video._frame_info
        self.assertTrue(est)
        self.assertIn("60 fps \u2192 120 fps", lines)
        self.assertIn("8.333 ms", lines)
        self.assertFalse(np.array_equal(w.video.current_frame(), w._clip_frames[0]))
        w._step_clip(1)
        self.assertFalse(w.video._frame_info[1])                   # ORIGINEEL
        self.assertIs(w.video.current_frame(), w._clip_frames[1])
        w._seek_clip(7)                                             # between 3 and 4, nearer 4
        w._on_overlay_key()                                         # O
        self.assertEqual(w._virt, 8)
        w._toggle_interp()                                          # I -> native
        self.assertEqual(w.review.factor(), 1)
        self.assertEqual((w._timeline.count, w._virt), (10, 4))
        self.assertIsNone(w.video._frame_info)
        w._toggle_interp()
        self.assertEqual((w.review.factor(), w._virt), (2, 8))
        w.review.set_factor(4)
        w._toggle_interp()
        w._toggle_interp()
        self.assertEqual(w.review.factor(), 4)                      # last chosen multiplier

    def test_disabled_setting_forces_native(self):
        w = self.win
        w.settings.fi_enabled.setChecked(False)
        self.assertEqual(w.review.factor(), 1)
        self.assertFalse(w.review.interp_combo.isEnabled())
        w._review_mode = True
        w._toggle_interp()
        self.assertEqual(w.review.factor(), 1)

    def test_estimated_measurement_and_verdict_confirmation(self):
        w = self.win
        self.load()
        w._current_jump_id = w.results.add_jump(os.path.join(self.tmp.name, "j.mp4"), {"name": "A"}, {})
        w._seek_clip(5)                                             # in-between 2|3
        w._on_measured(3.4, False)
        row = w.results.get(w._current_jump_id)
        self.assertEqual((row["estimated"], row["frame_index"], row["between_frames"]), (1, 2, "2-3"))
        self.assertIn("geschat", w.readout.text())
        with mock.patch.object(w, "_confirm_on_estimated", return_value="original") as ask, \
                mock.patch.object(w.results, "set_verdict") as sv:
            w._set_verdict("geldig")
            ask.assert_called_once()
            sv.assert_not_called()
        self.assertTrue(w._timeline.is_original(w._virt))
        with mock.patch.object(w, "_confirm_on_estimated") as ask:
            w._set_verdict("geldig")                                # on an original: no question
            ask.assert_not_called()

    def test_prepare_fragment_progress(self):
        w = self.win
        w.settings.fi_fragment.setValue(0.1)
        self.load(n=12)
        w._prepare_fragment()
        end = time.monotonic() + 30
        self.assertTrue(w._fragment)
        while w._fragment and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.02)
        self.assertTrue(w.review.progress.isHidden())
        frames = round(0.1 * 60)
        self.assertEqual(w._interp.missing(0, frames * 2), [])

    def test_review_fixes(self):
        w = self.win
        self.load(n=40, fps=120.0)
        w.review.set_factor(8)                                      # 960 virtual fps
        w.review.speed.setValue(100)
        w._start_playback()
        t0 = time.monotonic()
        while time.monotonic() - t0 < 0.3:
            self.app.processEvents()
            time.sleep(0.005)
        w._stop_playback()
        self.assertGreater(w._virt, 0.3 * 960 * 0.6)                # real speed, not 1 frame per tick
        w._current_jump_id = w.results.add_jump(os.path.join(self.tmp.name, "k.mp4"), {"name": "B"}, {})
        w._seek_clip(3)
        with mock.patch.object(w, "_confirm_on_estimated", return_value="no"), \
                mock.patch.object(w, "_refresh_verdict_panel") as refresh:
            w._set_verdict("geldig")
            refresh.assert_called_once()
        w._on_measured(2.0, False)
        row = w.results.clear_measurement(w._current_jump_id)
        self.assertEqual((row["estimated"], row["frame_index"], row["between_frames"]), (0, None, None))

    def test_settings_roundtrip_and_shortcut_listed(self):
        from vto.ui import shortcuts

        w = self.win
        w.settings.fi_method.setCurrentIndex(1)
        w.settings.fi_cache.setValue(2048)
        saved = self.cfg.get("interpolation")
        self.assertEqual((saved["method"], saved["cache_mb"]), ("rife", 2048))
        keys = {k for k, *_ in shortcuts.SHORTCUTS} if hasattr(shortcuts, "SHORTCUTS") else set()
        with open(shortcuts.__file__, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn('"interp_toggle"', text)
        self.assertTrue(not keys or "I" in keys)


def tearDownModule():
    try:
        from tests.qtclean import dispose_all
    except ImportError:
        from qtclean import dispose_all
    dispose_all()


if __name__ == "__main__":
    unittest.main()
