import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from vto.video import capture as capture_mod  # noqa: E402
from vto.video import recorder, sources  # noqa: E402


class FakeCamera(sources.VideoSource):
    """Delivers frames at a fixed rate, like a 120 fps capture card."""

    def __init__(self, fps=120.0, size=(240, 320)):
        self.fps, self.size, self.n = fps, size, 0
        self._next = time.time()

    def open(self):
        self._next = time.time()

    def read(self):
        wait = self._next - time.time()
        if wait > 0:
            time.sleep(wait)
        self._next += 1.0 / self.fps
        self.n += 1
        return True, np.full((*self.size, 3), self.n % 255, np.uint8)

    def release(self):
        pass


class TestDeviceMode(unittest.TestCase):
    def test_default_mode_is_1080p120_mjpg(self):
        src = sources.create_source({"type": "device", "index": 1})
        self.assertEqual(src.requested, (1920, 1080, 120.0, "MJPG"))
        src = sources.create_source({"type": "device", "index": 0, "width": 1280, "height": 720, "fps": 60,
                                     "fourcc": ""})
        self.assertEqual(src.requested, (1280, 720, 60.0, ""))

    def test_open_requests_format_then_resolution_and_fps(self):
        import cv2

        calls = []
        cap = mock.Mock()
        cap.isOpened.return_value = True
        cap.set.side_effect = lambda prop, v: calls.append(prop) or True
        cap.get.side_effect = lambda prop: {cv2.CAP_PROP_FRAME_WIDTH: 1920, cv2.CAP_PROP_FRAME_HEIGHT: 1080,
                                            cv2.CAP_PROP_FPS: 119.88}.get(prop, 0)
        cap.getBackendName.return_value = "DSHOW"
        with mock.patch("cv2.VideoCapture", return_value=cap) as vc, \
                mock.patch.object(sources, "capture_backends", return_value=[cv2.CAP_DSHOW, cv2.CAP_MSMF]):
            src = sources.CaptureDeviceSource(2, 1920, 1080, 120, "MJPG")
            src.open()
        vc.assert_called_once_with(2, cv2.CAP_DSHOW)
        self.assertEqual(calls, [cv2.CAP_PROP_FOURCC, cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT,
                                 cv2.CAP_PROP_FPS])
        self.assertAlmostEqual(src.fps, 119.88)
        self.assertIn("1920\u00d71080 @ 120 fps", src.mode_text)
        self.assertIn("DSHOW", src.mode_text)

    def test_backends_per_platform(self):
        import cv2

        with mock.patch.object(sys, "platform", "win32"):
            self.assertEqual(sources.capture_backends(), [cv2.CAP_DSHOW, cv2.CAP_MSMF])
        with mock.patch.object(sys, "platform", "darwin"):
            self.assertEqual(sources.capture_backends(), [cv2.CAP_AVFOUNDATION])

    def test_snap_fps_on_read(self):
        self.assertEqual(recorder.snap_fps(238.3561553955078), 240.0)  # macOS Intel CI reading
        self.assertEqual(recorder.snap_fps(119.18), 120.0)
        self.assertEqual(recorder.snap_fps(29.97), 30.0)
        self.assertEqual(recorder.snap_fps(59.94), 60.0)
        self.assertEqual(recorder.snap_fps(110.0), 110.0)  # not near a standard rate: unchanged
        self.assertEqual(recorder.snap_fps(36.0), 36.0)

    def test_memory_estimate(self):
        self.assertAlmostEqual(sources.clip_memory_gb(1920, 1080, 120, 8), 5.97, places=2)


class TestDisplayRule(unittest.TestCase):
    """Deterministic timestamps: shared CI machines wake threads late, so rates are not
    measured with real threads here."""

    def _shown_per_second(self, stamps):
        shown, last = 0, 0.0
        for t in stamps:
            if capture_mod.due_for_display(t, last):
                shown, last = shown + 1, t
        return shown / (stamps[-1] - stamps[0])

    def test_even_frames(self):
        for fps, expect in ((120, 60), (240, 60), (100, 50), (60, 60), (50, 50), (30, 30)):
            stamps = [1.0 + i / fps for i in range(fps * 10)]
            self.assertAlmostEqual(self._shown_per_second(stamps), expect, delta=1.5, msg=fps)

    def test_jittered_120fps(self):
        import random

        rnd = random.Random(7)
        stamps = sorted(1.0 + i / 120 + rnd.uniform(-0.002, 0.002) for i in range(1200))
        self.assertGreater(self._shown_per_second(stamps), 50)
        self.assertLess(self._shown_per_second(stamps), 62)

    def test_old_exact_threshold_was_the_bug(self):
        stamps = [1.0 + i / 120 for i in range(1200)]
        shown, last = 0, 0.0
        for t in stamps:
            if t - last >= 1.0 / 60:  # the old rule
                shown, last = shown + 1, t
        self.assertLess(shown / 10, 45)  # ~40/s: every 3rd frame on float rounding


class TestHighFpsChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def _run(self, cam, seconds, pre=1.0, post=1.0, record_at=None, path=None):
        from PySide6.QtCore import Qt

        shown, stats, saved = [], [], {}
        done = threading.Event()
        with mock.patch.object(capture_mod, "create_source", return_value=cam):
            th = capture_mod.CaptureThread({"type": "device"}, pre_seconds=pre, post_seconds=post)
            th.frame_ready.connect(lambda f: shown.append(time.time()), Qt.DirectConnection)
            th.stats.connect(lambda fps, w, h: stats.append(fps), Qt.DirectConnection)
            th.recording_saved.connect(lambda p: (saved.setdefault("p", p), done.set()), Qt.DirectConnection)
            th.recording_failed.connect(lambda e: (saved.setdefault("e", e), done.set()), Qt.DirectConnection)
            th.start()
            t0 = time.time()
            if record_at is not None:
                time.sleep(record_at)
                th.start_recording(path)
            while time.time() - t0 < seconds:
                time.sleep(0.05)
            if record_at is not None:
                done.wait(30)
            th.stop()
            th.wait(3000)
        return th, shown, stats, saved

    def test_all_frames_captured_display_throttled(self):
        cam = FakeCamera(120)
        _th, shown, stats, _ = self._run(cam, 2.3)
        self.assertGreater(cam.n, 240)                      # ~120 fps read
        self.assertTrue(stats and stats[-1] > 100, stats)   # measured fps reported
        self.assertLess(len(shown) / 2.3, 70)               # live view <= ~60 fps
        self.assertGreater(len(shown), 20)                  # live view runs (exact rate: TestDisplayRule)

    def test_recording_keeps_120fps(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "VTO_sprong_001.mp4")
            _th, _s, _st, saved = self._run(FakeCamera(120), 3.0, pre=1.0, post=1.0, record_at=1.2, path=path)
            self.assertNotIn("e", saved, saved)
            frames, fps = recorder.load_clip_frames(saved["p"])
            self.assertGreater(len(frames), 200, len(frames))   # 2 s at 120 fps = 240
            self.assertGreater(fps, 100, fps)                   # file plays back at the real rate


class TestBurnIsLazy(unittest.TestCase):
    def test_no_second_copy_of_all_frames(self):
        calls = []

        def burn(f):
            calls.append(1)
            return f

        frames = [np.zeros((120, 160, 3), np.uint8)] * 7
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(recorder, "write_clip", wraps=recorder.write_clip) as wc:
                recorder.write_clip_pair(frames, os.path.join(d, "a.mp4"), 25, burn)
            self.assertIs(wc.call_args_list[1].args[0], frames)  # same list, transformed while writing
            self.assertEqual(wc.call_args_list[1].kwargs["transform"], burn)
        self.assertEqual(len(calls), 7)


class TestSettingsAndScoreboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_settings_mode_rows_and_memory(self):
        from vto.ui.settings_dialog import SettingsDialog

        d = SettingsDialog()
        self.assertEqual(d.capture_mode(), {"width": 1920, "height": 1080, "fps": 120, "fourcc": "MJPG"})
        self.assertIn("6.0 GB", d.cap_mem.text())
        self.assertIn("16 GB", d.cap_mem.text())
        d.set_capture_mode({"width": 1280, "height": 720, "fps": 120, "fourcc": "YUY2"})
        self.assertIn("2.7 GB", d.cap_mem.text())
        self.assertNotIn("16 GB", d.cap_mem.text())
        d.source_type.setCurrentIndex(1)
        self.assertFalse(d._src_form.isRowVisible(d.cap_fps))
        d.source_type.setCurrentIndex(0)
        self.assertTrue(d._src_form.isRowVisible(d.cap_fps))

    def test_main_window_spec_and_persistence(self):
        from vto.config import Config
        from vto.ui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as d:
            cfg = Config(os.path.join(d, "s.json"))
            cfg.set("source", {"type": "device", "index": 1, "width": 1280, "height": 720, "fps": 100,
                               "fourcc": "MJPG"})
            cfg.save()
            win = MainWindow(Config(cfg.path))
            win._ndi_started = True
            spec = win._current_source_spec()
            self.assertEqual(spec, {"type": "device", "index": 1, "width": 1280, "height": 720, "fps": 100,
                                    "fourcc": "MJPG"})
            self.assertIn("1280\u00d7720 @ 100 fps", win.active_source_label.text())
            win._on_capture_stats(98.6, 1280, 720)
            win.capture = object()
            win._on_capture_stats(98.6, 1280, 720)
            self.assertIn("99 fps", win.active_source_label.text())
            win.capture = None
            win.results.close()

    def test_scoreboard_best_valid(self):
        from vto.config import Config
        from vto.ui.main_window import MainWindow

        athletes = [{"name": "An", "bib": "1"}, {"name": "Bo", "bib": "2"}]
        with tempfile.TemporaryDirectory() as d:
            cfg = Config(os.path.join(d, "s.json"))
            cfg.set("atletieknu", {"enabled": True, "competition": {"name": "M"}, "discipline": {"name": "Ver"},
                                   "group": {"name": "G"}, "athletes": athletes})
            cfg.save()
            win = MainWindow(Config(cfg.path))
            win._ndi_started = True
            ctx = win._competition_context()
            for cm, foul in ((6.0, False), (2.5, False), (0.5, True)):
                jid = win.results.add_jump(f"{d}/{cm}.mp4", {"name": "An", "bib": "1"}, ctx)
                win.results.set_measurement(jid, cm, foul)
            jid = win.results.add_jump(f"{d}/b.mp4", {"name": "Bo", "bib": "2"}, ctx)
            win.results.set_measurement(jid, 1.0, True)
            win.up_next.show()
            win._refresh_up_next()
            self.assertEqual(win.up_next.now_best.text(), "Beste geldige afzet: 2.5 cm")
            self.assertEqual(win.up_next.next_best.text(), "Nog geen geldige sprong")
            win._next_athlete()
            self.assertEqual(win.up_next.now_name.text(), "Bo")
            self.assertEqual(win.up_next.now_best.text(), "Nog geen geldige sprong")
            self.assertEqual(win.up_next.next_best.text(), "Beste geldige afzet: 2.5 cm")
            win.up_next.close()
            win.results.close()


if __name__ == "__main__":
    unittest.main()
