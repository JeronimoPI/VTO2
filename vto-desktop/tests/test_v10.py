import os
import threading
import time
import unittest
from unittest import mock

from vto.video import sources


class FakeFinder:
    def __init__(self, appear_after=3, names=("CAM A", "CAM B")):
        self.calls, self.appear_after, self.names = 0, appear_after, list(names)

    def get_source_names(self):
        self.calls += 1
        return self.names if self.calls > self.appear_after else []

    def wait_for_sources(self, timeout):
        raise AssertionError("wait_for_sources holds the GIL: must not be called")


class TestNdiPollingDoesNotFreeze(unittest.TestCase):
    def test_poll_stops_early_when_wanted_source_appears(self):
        f = FakeFinder()
        t0 = time.monotonic()
        self.assertIn("CAM B", sources.poll_ndi(f, 5.0, want="CAM B"))
        self.assertLess(time.monotonic() - t0, 2.0)

    def test_poll_collects_until_timeout(self):
        f = FakeFinder(appear_after=1)
        self.assertEqual(sources.poll_ndi(f, 0.3), ["CAM A", "CAM B"])
        self.assertGreater(f.calls, 2)

    def test_poll_times_out_empty(self):
        self.assertEqual(sources.poll_ndi(FakeFinder(appear_after=10**9), 0.2), [])

    def test_probe_ndi_keeps_other_threads_running(self):
        """A 2.5 s NDI scan froze the GUI and the capture loop (GIL). Other threads must
        keep running during a scan (real cyndilib when installed)."""
        done = threading.Event()
        th = threading.Thread(target=lambda: (sources.probe_ndi(1.5), done.set()), daemon=True)
        ticks = [time.perf_counter()]
        th.start()
        while not done.is_set() and time.perf_counter() - ticks[0] < 10:
            time.sleep(0.01)
            ticks.append(time.perf_counter())
        th.join(5)
        gaps = [b - a for a, b in zip(ticks, ticks[1:])]
        self.assertLess(max(gaps), 0.6, f"main thread frozen {max(gaps):.2f} s during NDI scan")

    def test_ndi_source_open_uses_polling(self):
        import sys
        import types

        f = FakeFinder(appear_after=0, names=["STUDIO"])
        f.open = lambda: None
        f.iter_sources = lambda: iter([types.SimpleNamespace(name="STUDIO")])
        mods = {
            "cyndilib.finder": types.SimpleNamespace(Finder=lambda: f),
            "cyndilib.receiver": types.SimpleNamespace(Receiver=mock.MagicMock()),
            "cyndilib.video_frame": types.SimpleNamespace(VideoFrameSync=mock.MagicMock()),
            "cyndilib.wrapper.ndi_recv": types.SimpleNamespace(RecvBandwidth=mock.MagicMock(),
                                                               RecvColorFormat=mock.MagicMock()),
        }
        with mock.patch.dict(sys.modules, mods):
            src = sources.NDISource("STUDIO")
            src.open()
        self.assertIsNotNone(src._receiver)


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    unittest.main()
