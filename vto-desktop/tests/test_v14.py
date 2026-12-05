"""0.3.7: maximum 120 fps; NDI frame sync must not hand out the same frame thousands of times."""
import os
import unittest
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

from vto.video import capture, sources  # noqa: E402
from vto.video.capture import NS, RateCap  # noqa: E402


class TestRateCap(unittest.TestCase):
    def run_source(self, fps, seconds=5, jitter=0.0, seed=1):
        rng = np.random.default_rng(seed)
        cap, kept, t = RateCap(120), 0, 0.0
        for _ in range(int(fps * seconds)):
            t += 1 / fps
            if cap.allow(int((t + rng.uniform(-jitter, jitter)) * NS)):
                kept += 1
        return kept / seconds

    def test_real_120fps_with_network_jitter_keeps_every_frame(self):
        self.assertEqual(self.run_source(120, jitter=0.003), 120)

    def test_fast_sources_capped_at_120(self):
        for fps in (212, 240, 1000, 3000):
            self.assertLessEqual(self.run_source(fps), 121, fps)
            self.assertGreaterEqual(self.run_source(fps), 115, fps)

    def test_slow_sources_untouched(self):
        self.assertEqual(self.run_source(50, jitter=0.005), 50)


class FakeVF:
    def __init__(self):
        self.xres, self.yres, self.ts, self.rate = 4, 2, 1, 60

    def get_timestamp_posix(self):
        return self.ts

    def get_frame_rate(self):
        return self.rate

    def __array__(self, dtype=None, copy=None):
        return np.full(self.xres * self.yres * 4, self.ts % 255, np.uint8)


class TestNDIDuplicates(unittest.TestCase):
    def setUp(self):
        self.src = sources.NDISource("CAM")
        self.vf = FakeVF()
        self.src._video_frame = self.vf
        self.src._receiver = mock.Mock()

    def test_same_timestamp_is_not_a_new_frame(self):
        ok, f = self.src.read()
        self.assertTrue(ok)
        self.assertEqual(f.shape, (2, 4, 3))
        for _ in range(50):                                  # frame sync repeats the latest frame
            self.assertEqual(self.src.read(), (False, None))
        self.vf.ts = 2
        self.assertTrue(self.src.read()[0])

    def test_stream_rate_is_used(self):
        self.src.read()
        self.assertEqual(self.src.fps, 60.0)


class TestMax120(unittest.TestCase):
    def test_no_240_option_and_old_setting_clamped(self):
        self.assertEqual(max(sources.FRAME_RATES), 120)
        with mock.patch.object(sources, "CaptureDeviceSource") as dev:
            sources.create_source({"type": "device", "index": 0, "fps": 240})
        self.assertEqual(dev.call_args.args[3], 120)

    def test_capture_thread_caps_network_source(self):
        """A network source returning 1000 frames/s ends up at <= 120 fps in recording/stats."""
        from PySide6.QtCore import QCoreApplication

        app = QCoreApplication.instance() or QCoreApplication([])
        clock = {"t": 0}

        class Spin:
            fps = 1000.0

            def open(self):
                pass

            def read(self):
                clock["t"] += NS // 1000
                if clock["t"] > 2 * NS:
                    th.stop()
                return True, np.zeros((4, 4, 3), np.uint8)

            def release(self):
                pass

        th = capture.CaptureThread({"type": "ndi", "name": "x"}, pre_seconds=5, clock=lambda: clock["t"])
        with mock.patch.object(capture, "create_source", return_value=Spin()):
            th.run()
        self.assertLessEqual(len(th._buffer), 2 * 120 + 3)
        self.assertGreaterEqual(len(th._buffer), 2 * 120 - 3)
        self.assertLessEqual(th.fps, 120.0)
        del app


if __name__ == "__main__":
    unittest.main()


class TestChosenMaximum(unittest.TestCase):
    def run_thread(self, kind, src_fps, max_fps, seconds=2, live=None):
        from PySide6.QtCore import QCoreApplication

        QCoreApplication.instance() or QCoreApplication([])
        clock = {"t": 0}
        step = int(NS / src_fps)

        class Src:
            fps = float(src_fps)
            requested = None

            def open(self):
                pass

            def read(self):
                clock["t"] += step
                if live and clock["t"] >= NS and not live.get("done"):
                    th.set_max_fps(live["fps"])
                    live["done"] = True
                if clock["t"] > seconds * NS:
                    th.stop()
                return True, np.zeros((4, 4, 3), np.uint8)

            def release(self):
                pass

        th = capture.CaptureThread({"type": kind, "fps": src_fps}, pre_seconds=10, clock=lambda: clock["t"],
                                   max_fps=max_fps)
        with mock.patch.object(capture, "create_source", return_value=Src()) as cs:
            th.run()
        return th, cs.call_args.args[0]

    def test_60_100_120_for_network_source(self):
        for m in (60, 100, 120):
            th, _spec = self.run_thread("ndi", 120, m)
            self.assertAlmostEqual(len(th._buffer), 2 * m, delta=4, msg=m)
            self.assertEqual(th.fps, float(m))

    def test_device_is_asked_for_at_most_the_maximum(self):
        th, spec = self.run_thread("device", 120, 60)
        self.assertEqual(spec["fps"], 60)
        self.assertAlmostEqual(len(th._buffer), 120, delta=4)     # camera still sent 120: thinned

    def test_device_below_maximum_keeps_every_frame(self):
        th, _ = self.run_thread("device", 50, 60)
        self.assertAlmostEqual(len(th._buffer), 100, delta=1)   # every frame of 2 s at 50 fps

    def test_live_change(self):
        th, _ = self.run_thread("rtsp", 120, 120, live={"fps": 60})
        self.assertAlmostEqual(len(th._buffer), 120 + 60, delta=5)

    def test_never_above_120(self):
        th, _ = self.run_thread("ndi", 240, 500)
        self.assertEqual(th.max_fps, 120.0)

    def test_settings_choice_saved_and_applied(self):
        import tempfile

        from PySide6.QtWidgets import QApplication

        from vto.config import Config
        from vto.ui.main_window import MainWindow

        app = QApplication.instance()
        if not isinstance(app, QApplication):
            self.skipTest("needs QApplication")
        with tempfile.TemporaryDirectory() as d:
            cfg = Config(os.path.join(d, "s.json"))
            cfg.set("updates", {"check_on_start": False})
            w = MainWindow(cfg)
            self.assertEqual([w.settings.max_fps_combo.itemData(i) for i in range(3)], [60, 100, 120])
            self.assertEqual(w.settings.max_fps(), 120)
            w.capture = mock.Mock()
            w.settings.max_fps_combo.setCurrentIndex(0)
            self.assertEqual(cfg.get("max_fps"), 60)
            w.capture.set_max_fps.assert_called_with(60)
            w.capture = None
            w.close()
            w.deleteLater()
