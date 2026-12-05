"""Independent QA for VTO 0.3.5 (frame interpolation, clip duration, REC badge, estimated measurements)."""
import os
import sqlite3
import stat
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, "/app/vto-desktop")

from vto.video import interp, recorder  # noqa: E402
from vto.video.interp import Interpolator, Timeline, flow_interpolate, frame_info  # noqa: E402


def scene(x, w=320, h=180, y=70):
    import cv2

    f = np.full((h, w, 3), 90, np.uint8)
    cv2.circle(f, (int(x), int(y) + 20), 18, (30, 200, 240), -1)
    return f


def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


# ---- Timeline math -------------------------------------------------------------------
class TestTimelineQA(unittest.TestCase):
    def test_all_rates_and_factors(self):
        for fps in (25, 30, 59.94, 120):
            for f in (2, 4, 8):
                tl = Timeline(50, fps, f)
                self.assertEqual(tl.count, 49 * f + 1)
                self.assertAlmostEqual(tl.virtual_fps, fps * f)
                self.assertAlmostEqual(tl.time_ms(tl.count - 1), 49 * 1000 / fps, places=6)
                self.assertAlmostEqual(tl.time_ms(1), 1000 / (fps * f), places=6)
                for v in range(tl.count):
                    i, sub = tl.split(v)
                    self.assertEqual(i * f + sub, v)
                    self.assertEqual(tl.from_original(i), v - sub)
                    no = tl.nearest_original(v)
                    self.assertLessEqual(abs(tl.from_original(no) - v), f / 2)

    def test_edges(self):
        self.assertEqual(Timeline(0, 60, 4).count, 0)
        self.assertEqual(Timeline(1, 60, 8).count, 1)
        self.assertEqual(Timeline(10, 60, 3).factor, 1)       # invalid factor -> native
        self.assertEqual(Timeline(10, 0, 2).fps, 30.0)
        tl = Timeline(10, 60, 2)
        self.assertEqual(tl.split(-5), (0, 0))
        self.assertEqual(tl.split(999), (9, 0))
        info = frame_info(tl, 3)
        self.assertEqual((info["original"], info["sub"], info["between"]), (1, 1, (1, 2)))


# ---- flow quality ----------------------------------------------------------------------
class TestFlowQA(unittest.TestCase):
    def err(self, x, truth):
        return float(np.abs(x.astype(int) - truth.astype(int)).mean())

    def test_flow_beats_blend_at_several_t(self):
        a, b = scene(100), scene(140)
        for t in (0.25, 0.5, 0.75):
            truth = scene(100 + 40 * t)
            est = flow_interpolate(a, b, t)
            blend = (a.astype(float) * (1 - t) + b.astype(float) * t).astype(np.uint8)
            print(f"\n[flow t={t}] flow err={self.err(est, truth):.3f} blend err={self.err(blend, truth):.3f}")
            self.assertLess(self.err(est, truth), self.err(blend, truth))

    def test_hd_frame_shape(self):
        a = np.zeros((720, 1280, 3), np.uint8)
        b = a.copy()
        t0 = time.monotonic()
        out = flow_interpolate(a, b, 0.5)
        print(f"\n[flow 1280x720] {time.monotonic() - t0:.2f} s")
        self.assertEqual(out.shape, a.shape)
        self.assertEqual(out.dtype, np.uint8)


# ---- Interpolator --------------------------------------------------------------------
class TestInterpolatorQA(unittest.TestCase):
    def setUp(self):
        self.frames = [scene(40 + 5 * i) for i in range(16)]

    def test_close_stops_thread(self):
        it = Interpolator(self.frames, Timeline(16, 60, 4), radius=3)
        it.request(10)
        it.close()
        it._thread.join(10)
        self.assertFalse(it._thread.is_alive())

    def test_concurrent_access(self):
        it = Interpolator(self.frames, Timeline(16, 60, 2), radius=4)
        errors = []

        def hammer(seed):
            try:
                for k in range(20):
                    v = (seed * 7 + k * 3) % 31
                    it.request(v)
                    it.get(v)
                    if k % 5 == 0:
                        it.compute(v | 1)
                    if k % 9 == 0:
                        it.clear()
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        ts = [threading.Thread(target=hammer, args=(s,)) for s in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(60)
        it.close()
        self.assertEqual(errors, [])
        self.assertGreaterEqual(it._size, 0)
        self.assertEqual(it._size, sum(x.nbytes for x in it._cache.values()))

    def test_lru_keeps_recently_used(self):
        it = Interpolator(self.frames, Timeline(16, 60, 2), cache_mb=64)
        try:
            it.cache_bytes = self.frames[0].nbytes * 2
            it.compute(1)
            it.compute(3)
            it.get(1)            # touch -> most recent
            it.compute(5)
            self.assertIsNotNone(it.get(1))
            self.assertIsNone(it.get(3))
        finally:
            it.close()

    def test_rife_failing_executable_falls_back(self):
        d = tempfile.mkdtemp()
        exe = os.path.join(d, "rife-ncnn-vulkan")
        with open(exe, "w") as fh:
            fh.write("#!/bin/sh\nexit 3\n")
        os.chmod(exe, os.stat(exe).st_mode | stat.S_IEXEC)
        notes = []
        with mock.patch.object(interp, "rife_executable", return_value=exe):
            it = Interpolator(self.frames, Timeline(16, 60, 2), method="rife", on_notice=notes.append)
        try:
            self.assertEqual(it.method, "rife")
            img = it.compute(1)
            self.assertEqual(img.shape, self.frames[0].shape)
            self.assertEqual(it.method, "flow")
            self.assertTrue(any("RIFE" in n and "mislukt" in n for n in notes))
        finally:
            it.close()

    def test_rife_working_executable_args(self):
        d = tempfile.mkdtemp()
        exe = os.path.join(d, "rife-ncnn-vulkan")
        log = os.path.join(d, "args.txt")
        with open(exe, "w") as fh:
            fh.write(f"#!/bin/sh\necho \"$@\" > {log}\nwhile [ $# -gt 0 ]; do if [ \"$1\" = -o ]; then cp \"$(dirname $2)/a.png\" \"$2\"; fi; shift; done\n")
        os.chmod(exe, os.stat(exe).st_mode | stat.S_IEXEC)
        with mock.patch.object(interp, "rife_executable", return_value=exe):
            it = Interpolator(self.frames, Timeline(16, 60, 4), method="rife", gpu="cpu")
        try:
            img = it.compute(1)
            self.assertEqual(it.method, "rife")
            self.assertTrue(np.array_equal(img, self.frames[0]))
            args = open(log).read()
            self.assertIn("-s 0.2500", args)
            self.assertIn("-g -1", args)
        finally:
            it.close()

    def test_rife_unavailable_in_pod(self):
        self.assertIsNone(interp.rife_executable())


# ---- results DB + export ---------------------------------------------------------------
class TestResultsQA(unittest.TestCase):
    def test_old_db_migration_keeps_rows(self):
        from vto.core.results import ResultsStore

        d = tempfile.mkdtemp()
        p = os.path.join(d, "results.db")
        db = sqlite3.connect(p)
        db.execute("""CREATE TABLE jumps (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
            clip_path TEXT UNIQUE, athlete TEXT, bib TEXT, club TEXT, category TEXT, competition TEXT,
            discipline TEXT, grp TEXT, distance_cm REAL, auto_verdict TEXT, verdict TEXT,
            overridden INTEGER DEFAULT 0, reason TEXT DEFAULT '')""")
        db.execute("INSERT INTO jumps (created_at, clip_path, athlete, distance_cm, verdict) VALUES "
                   "('2026-01-01T10:00:00+00:00','/x/old.mp4','Oud',4.2,'geldig')")
        db.commit()
        db.close()
        s = ResultsStore(p)
        row = s.by_clip("/x/old.mp4")
        self.assertEqual((row["athlete"], row["distance_cm"], row["estimated"], row["frame_index"],
                          row["between_frames"]), ("Oud", 4.2, 0, None, None))
        s.close()
        s = ResultsStore(p)   # second open: no duplicate ALTER
        s.close()

    def test_export_columns_and_values(self):
        from openpyxl import load_workbook

        from vto.core.export import export_xlsx
        from vto.core.results import ResultsStore

        d = tempfile.mkdtemp()
        s = ResultsStore(os.path.join(d, "r.db"))
        a = s.add_jump("/c/a.mp4", {"name": "A"}, {})
        b = s.add_jump("/c/b.mp4", {"name": "B"}, {})
        c = s.add_jump("/c/c.mp4", {"name": "C"}, {})
        s.set_measurement(a, 2.0, False, frame_index=12, between=(12, 13))
        s.set_measurement(b, 3.0, True, frame_index=40)
        out = export_xlsx(s.jumps(), os.path.join(d, "x.xlsx"))
        ws = load_workbook(out)["Sprongen"]
        hdr = [c.value for c in ws[1]]
        self.assertEqual(hdr[-3:], ["Meting op", "Beeld", "Tussen originele beelden"])
        vals = {ws.cell(r, 2).value: [ws.cell(r, k).value for k in (15, 16, 17)] for r in range(2, ws.max_row + 1)}
        self.assertEqual(vals["A"], ["geschat (tussenbeeld)", 13, "13 / 14"])
        self.assertEqual(vals["B"][:2], ["origineel", 41])
        self.assertIn(vals["C"][0], (None, ""))
        s.close()
        _ = c

    def test_clear_measurement_resets_estimated_flags(self):
        """After removing a measurement (Esc), the export should not still say 'geschat'."""
        from vto.core.results import ResultsStore

        d = tempfile.mkdtemp()
        s = ResultsStore(os.path.join(d, "r.db"))
        a = s.add_jump("/c/a.mp4", {"name": "A"}, {})
        s.set_measurement(a, 2.0, False, frame_index=12, between=(12, 13))
        row = s.clear_measurement(a)
        s.close()
        self.assertEqual((row["estimated"], row["between_frames"], row["frame_index"]), (0, None, None),
                         f"stale estimated data after clear: {row['estimated']}, {row['between_frames']}, {row['frame_index']}")


# ---- recorder warning ------------------------------------------------------------------
class TestMissingFramesQA(unittest.TestCase):
    def test_thresholds(self):
        w = recorder.missing_frames_warning
        self.assertEqual(w({"frames": 912, "expected": 960, "nominal": 120.0}), "")       # exactly 95 %
        self.assertTrue(w({"frames": 911, "expected": 960, "nominal": 120.0}))
        self.assertIn("712 van de verwachte 960 beelden (74 %)", w({"frames": 712, "expected": 960, "nominal": 120.0}))
        self.assertEqual(w({"frames": 712, "expected": 960, "nominal": None}), "")
        self.assertEqual(w({"frames": 712, "expected": None, "nominal": 120}), "")
        self.assertEqual(w({}), "")


# ---- MainWindow integration ------------------------------------------------------------
class TestWindowQA(unittest.TestCase):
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
        self.cfg = cfg
        self.win = MainWindow(cfg)

    def tearDown(self):
        if self.win._interp:
            self.win._interp.close()
        self.win._rec_timer.stop()
        self.win.close()
        self.tmp.cleanup()

    def load(self, n=10, fps=60.0, factor=2):
        w = self.win
        w._clip_frames = [scene(40 + 8 * i) for i in range(n)]
        w._clip_fps = fps
        w._timeline = None
        w._review_mode = True
        w.review.blockSignals(True)
        w.review.set_factor(factor)
        w.review.blockSignals(False)
        w._setup_interp()
        w._show_clip_frame(0)

    def pump(self, cond, secs=20):
        end = time.monotonic() + secs
        while not cond() and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.02)
        self.app.processEvents()

    def test_navigation_all_rates(self):
        w = self.win
        for fps in (25.0, 30.0, 59.94, 120.0):
            for f in (2, 4, 8):
                self.load(n=10, fps=fps, factor=f)
                tl = w._timeline
                self.assertEqual(tl.count, 9 * f + 1)
                self.assertEqual(w.review.position.maximum(), 9 * f)
                w._step_clip(1)
                self.assertEqual((w._virt, w._clip_index), (1, 0))
                lines, est = w.video._frame_info
                self.assertTrue(est)
                self.assertIn(f"{fps:g} fps \u2192 {fps * f:g} fps", lines)
                self.assertIn(f"{1000 / (fps * f):.3f} ms", lines)
                self.assertIn(f"virtueel #2/{9 * f + 1}", lines)
                self.assertIn("origineel #1", lines)
                w._step_clip(f - 1)
                self.assertFalse(w.video._frame_info[1])
                self.assertIs(w.video.current_frame(), w._clip_frames[1])
                w.review.position.setValue(3 * f + 1)      # slider (user) -> seek
                self.assertEqual(w._virt, 3 * f + 1)
                w._on_scroll_step(-1)                      # wheel
                self.assertEqual(w._virt, 3 * f)
                w._install_shortcuts  # noqa: B018
                w._seek_clip(10 ** 6)
                self.assertEqual(w._virt, tl.count - 1)

    def test_playback_interval_uses_virtual_fps(self):
        w = self.win
        w.review.speed.setValue(10)                 # 0.10x -> no 10 ms clamp
        self.load(n=10, fps=25.0, factor=4)
        w._start_playback()
        self.assertEqual(w._play_timer.interval(), int(1000 / (100 * 0.1)))
        w._stop_playback()

    def test_playback_high_virtual_fps_is_clamped(self):
        """120 fps x8 at 0.5x needs 2 ms per virtual frame; timer is clamped to 10 ms (5x slower)."""
        w = self.win
        w.review.speed.setValue(50)
        self.load(n=10, fps=120.0, factor=8)
        w._start_playback()
        interval = w._play_timer.interval()
        w._stop_playback()
        effective_speed = 1000 / interval / (120 * 8)
        print(f"\n[playback 120fps 8x @0.5x] interval={interval} ms -> effective speed {effective_speed:.3f}x")
        self.assertAlmostEqual(effective_speed, 0.5, delta=0.05, msg="playback speed not honoured at high virtual fps")

    def test_advance_through_clip(self):
        w = self.win
        self.load(n=5, fps=30.0, factor=4)
        for _ in range(100):
            w._advance_clip()
        self.assertEqual(w._virt, w._timeline.count - 1)
        self.assertFalse(w._play_timer.isActive())

    def test_factor_change_keeps_original(self):
        w = self.win
        self.load(n=10, factor=2)
        w._show_clip_frame(6)
        for f in (4, 8, 1, 2):
            w.review.set_factor(f)                     # emits interp_changed
            self.assertEqual(w._timeline.factor, f)
            self.assertEqual(w._timeline.split(w._virt), (6, 0))
            self.assertEqual(w._clip_index, 6)

    def test_I_and_O_shortcut_actions(self):
        w = self.win
        self.load(n=10, factor=4)
        acts = {}
        for key, sc in w._shortcuts.items():
            acts[key.upper()] = sc
        self.assertIn("I", acts)
        self.assertIn("O", acts)
        w._seek_clip(6)                                 # 1 + 2/4 -> nearest 2
        acts["O"].activated.emit()
        self.assertEqual(w._virt, 8)
        ov_before = w.ov_toggle.isChecked()
        acts["O"].activated.emit()                      # on original: overlay toggle (if enabled)
        if w.ov_toggle.isEnabled():
            self.assertNotEqual(w.ov_toggle.isChecked(), ov_before)
        acts["I"].activated.emit()
        self.assertEqual((w.review.factor(), w._virt), (1, 2))
        acts["I"].activated.emit()
        self.assertEqual((w.review.factor(), w._virt), (4, 8))

    def test_disabled_forces_native_and_load_clip(self):
        w = self.win
        self.load(n=10, factor=4)
        w.settings.fi_enabled.setChecked(False)
        self.assertEqual(w.review.factor(), 1)
        self.assertIsNone(w._interp)
        self.assertEqual(w._timeline.count, 10)
        self.assertFalse(w.review.method_combo.isEnabled())
        self.assertFalse(w.cfg.get("interpolation")["enabled"]) if hasattr(w, "cfg") else None
        self.assertFalse(self.cfg.get("interpolation")["enabled"])

    def test_fragment_survives_stepping(self):
        """Stepping while 'Fragment voorbereiden' runs replaces the request queue (radius 8 default)."""
        w = self.win
        w.settings.fi_fragment.setValue(0.5)
        w.settings.fi_radius.setValue(1)
        self.load(n=60, fps=60.0, factor=8)
        w._show_clip_frame(30)
        w._prepare_fragment()
        self.assertTrue(w._fragment)
        w._step_clip(1)                                  # user steps one in-between frame
        self.pump(lambda: not w._fragment, secs=60)
        left = len(w._interp.missing(*w._fragment)) if w._fragment else 0
        print(f"\n[fragment] still pending after step: {left}, progress visible={not w.review.progress.isHidden()}")
        self.assertIsNone(w._fragment, f"fragment preparation stalled with {left} frames missing")

    def test_verdict_cancel_restores_buttons(self):
        w = self.win
        self.load(n=10, factor=2)
        w._current_jump_id = w.results.add_jump(os.path.join(self.tmp.name, "j.mp4"), {"name": "A"}, {})
        w._seek_clip(4)
        w._on_measured(3.0, False)                       # on original -> auto geldig
        w._refresh_verdict_panel()
        w._seek_clip(5)                                  # in-between
        for choice in ("no", "original"):
            if choice == "original":
                w._seek_clip(5)
            with mock.patch.object(w, "_confirm_on_estimated", return_value=choice):
                w.foul_btn.click()
            row = w.results.get(w._current_jump_id)
            self.assertEqual(row["verdict"], "geldig")
            self.assertFalse(w.foul_btn.isChecked(), f"choice={choice}: Overtreding button shows checked "
                                                     f"but DB verdict is {row['verdict']}")

    def test_verdict_yes_on_estimated(self):
        w = self.win
        self.load(n=10, factor=2)
        w._current_jump_id = w.results.add_jump(os.path.join(self.tmp.name, "k.mp4"), {"name": "B"}, {})
        w._seek_clip(5)
        w._on_measured(2.0, True)
        self.assertIn("geschat", w.readout.text())
        self.assertIn("ff8c00", w.readout.styleSheet())
        with mock.patch.object(w, "_confirm_on_estimated", return_value="yes"):
            w._set_verdict("geldig")
        self.assertEqual(w.results.get(w._current_jump_id)["verdict"], "geldig")

    def test_confirm_dialog_buttons(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QMessageBox

        w = self.win
        seen = {}

        def click(label):
            def go():
                for top in QApplication.topLevelWidgets():
                    if isinstance(top, QMessageBox) and top.isVisible():
                        seen["texts"] = [b.text() for b in top.buttons()]
                        for b in top.buttons():
                            if b.text() == label:
                                b.click()
                                return
                QTimer.singleShot(20, go)
            QTimer.singleShot(20, go)

        for label, exp in (("Naar origineel beeld", "original"), ("Toch beslissen", "yes"), ("Annuleren", "no")):
            click(label)
            self.assertEqual(w._confirm_on_estimated(), exp)
        self.assertIn("Naar origineel beeld", seen["texts"])

    def test_clip_changed_running_capture_and_failure_badge(self):
        w = self.win
        w.capture = mock.Mock(pre_seconds=3.0, post_seconds=5.0)
        w._on_recording_started()
        self.assertIn("REC", w.video._rec_badge)
        self.assertIn("5.0 s", w.video._rec_badge)
        w.settings.pre_spin.setValue(0.0)
        w.settings.post_spin.setValue(1.5)
        self.assertEqual((w.capture.pre_seconds, w.capture.post_seconds), (0.0, 1.5))
        self.assertEqual(w.record_btn.text(), "\u25cf Opnemen (\u22120 s / +1.5 s)")
        with mock.patch("vto.ui.main_window.QMessageBox.warning"):
            w._on_recording_failed("disk vol")
        self.assertIsNone(w.video._rec_badge)
        self.assertEqual(w.record_btn.styleSheet(), "")
        self.assertFalse(w._rec_timer.isActive())
        w.capture = None

    def test_rec_badge_countdown_expires(self):
        w = self.win
        w.capture = mock.Mock(pre_seconds=3.0, post_seconds=0.2)
        w._on_recording_started()
        self.pump(lambda: w.video._rec_badge is None, secs=3)
        self.assertIsNone(w.video._rec_badge)
        w.capture = None

    def test_banner_autohide_and_no_banner_when_ok(self):
        w = self.win
        w.show_banner("x", ms=100)
        self.assertFalse(w.banner.isHidden())
        self.pump(lambda: w.banner.isHidden(), secs=3)
        self.assertTrue(w.banner.isHidden())
        w.capture = mock.Mock(last_clip={"frames": 958, "expected": 960, "nominal": 120.0})
        with mock.patch.object(w, "_load_clip"), mock.patch.object(w.results, "add_jump", return_value=1), \
                mock.patch.object(w, "_scan_recorded_clip"):
            w._on_recording_saved(os.path.join(self.tmp.name, "c.mp4"))
        self.assertTrue(w.banner.isHidden())
        w.capture = None

    def test_load_real_clip_uses_default_factor(self):
        import cv2

        w = self.win
        p = os.path.join(self.tmp.name, "clip.mp4")
        vw = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (320, 180))
        for i in range(12):
            vw.write(scene(40 + 8 * i))
        vw.release()
        w.settings.fi_factor.setCurrentIndex(w.settings.fi_factor.findData(4))
        w._load_clip(p)
        self.assertEqual(w.review.factor(), 4)
        self.assertEqual(w._timeline.count, (len(w._clip_frames) - 1) * 4 + 1)
        self.assertEqual(w._virt, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
