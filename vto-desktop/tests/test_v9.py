import os
import random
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

NS = capture_mod.NS
INTERVAL = capture_mod.DisplayThrottle().interval
TOL = capture_mod.DisplayThrottle().tolerance


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def pump(seconds: float) -> None:
    """Real-time helper: keep the Qt event loop running (as the GUI does)."""
    app, end = _app(), time.perf_counter() + seconds
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.002)
    app.processEvents()


class FakeCamera(sources.VideoSource):
    """Real-time source at a fixed rate, like a 120 fps capture card. Its schedule is
    absolute, so a late wake-up is caught up and the frame count follows elapsed time."""

    def __init__(self, fps=120.0, size=(240, 320)):
        self.fps, self.size, self.n = fps, size, 0
        self.last = None
        self._next = time.perf_counter()

    def open(self):
        self._next = time.perf_counter()

    def read(self):
        wait = self._next - time.perf_counter()
        if wait > 0:
            time.sleep(wait)
        self._next += 1.0 / self.fps
        self.n += 1
        self.last = np.full((*self.size, 3), self.n % 255, np.uint8)
        return True, self.last

    def release(self):
        pass


class SimClock:
    def __init__(self):
        self.now = 0

    def __call__(self):
        return self.now


class SimCamera(sources.VideoSource):
    """Deterministic source: frame i 'arrives' at stamps[i] (ns) on the shared SimClock.
    `gui_every` = process GUI events every n reads (None: GUI never runs during capture).
    `hooks` = {frame index: callable(thread)} to e.g. start a recording at an exact time."""

    def __init__(self, stamps, clock, thread_ref, fps=120.0, gui_every=1, hooks=None):
        self.stamps, self.clock, self.thread_ref = stamps, clock, thread_ref
        self.fps, self.gui_every, self.hooks = fps, gui_every, hooks or {}
        self.frames, self.i = [], 0

    def open(self):
        pass

    def read(self):
        if self.gui_every and self.i % self.gui_every == 0:
            _app().processEvents()      # the GUI thread gets a turn between frames
        if self.i >= len(self.stamps):
            self.thread_ref[0].stop()
            return False, None
        self.clock.now = self.stamps[self.i]
        if self.i in self.hooks:
            self.hooks[self.i](self.thread_ref[0])
        frame = np.full((2, 2, 3), self.i % 255, np.uint8)
        self.frames.append(frame)
        self.i += 1
        return True, frame

    def release(self):
        _app().processEvents()


def even_stamps(fps, seconds, start=NS):
    return [start + round(i * NS / fps) for i in range(round(fps * seconds))]


def oversleep_stamps(fps, seconds, max_late_s, seed):
    """Absolute schedule + random late wake-ups (what time.sleep does on a busy CI Mac)."""
    rnd, out, prev = random.Random(seed), [], 0
    for i in range(round(fps * seconds)):
        t = max(NS + round(i * NS / fps), prev) + round(rnd.uniform(0, max_late_s) * NS)
        out.append(t)
        prev = t
    return out


def throttle_picks(stamps):
    th = capture_mod.DisplayThrottle()
    return [t for t in stamps if th.due(t)]


def legacy_reset_rule(stamps, margin=0.9):
    """v0.3.3-rc rule: shown when now - last_shown >= margin/60 (deadline reset to arrival)."""
    shown, last = [], -1e18
    for t in stamps:
        if (t - last) / NS >= margin / 60:
            shown.append(t)
            last = t
    return shown


def rate(shown, stamps):
    return len(shown) * NS / (stamps[-1] - stamps[0])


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


class TestDisplayThrottle(unittest.TestCase):
    """Pure throttle logic on simulated ns timestamps: independent of runner speed."""

    def test_rates_for_common_and_non_integer_sources(self):
        for fps in (30, 50, 60, 100, 120, 240, 29.97, 59.94, 119.88, 239.76):
            stamps = even_stamps(fps, 10)
            shown = throttle_picks(stamps)
            self.assertAlmostEqual(len(shown), min(fps, 60) * 10, delta=2, msg=fps)

    def test_sources_just_above_60_still_near_60(self):
        for fps in (60.5, 61, 65, 70, 72, 75, 90, 144):
            for seed in range(3):
                stamps = oversleep_stamps(fps, 30, 0.003 * seed / 2, seed)
                self.assertGreater(rate(throttle_picks(stamps), stamps), 58.5, (fps, seed))

    def test_sources_up_to_60_show_every_frame(self):
        for fps in (24, 25, 30, 50, 59.94, 60):
            stamps = even_stamps(fps, 5)
            self.assertEqual(throttle_picks(stamps), stamps, fps)

    def test_120fps_shows_exactly_every_second_frame(self):
        stamps = even_stamps(120, 10)
        self.assertEqual(throttle_picks(stamps), stamps[::2])

    def test_240fps_shows_exactly_every_fourth_frame(self):
        stamps = even_stamps(240, 10)
        self.assertEqual(throttle_picks(stamps), stamps[::4])

    def test_never_above_60_for_any_arrival_pattern(self):
        """Hard bound: in every window of length W at most W*60 + 1 frames are shown."""
        for seed in range(40):
            rnd = random.Random(seed)
            stamps, t = [], NS
            for _ in range(3000):
                t += rnd.choice((0, 1, round(NS / 1000), round(NS / 240), round(NS / 120),
                                 round(NS / 61), round(NS / 59), round(NS / 20)))
                stamps.append(t)
            shown = throttle_picks(stamps)
            for a in range(0, len(shown), 7):
                for b in range(a + 1, len(shown)):
                    window = shown[b] - shown[a] + TOL
                    self.assertLessEqual(b - a, window // INTERVAL + 1, (seed, a, b))
            gaps = [y - x for x, y in zip(shown, shown[1:])]
            self.assertGreaterEqual(min(gaps), INTERVAL // 2 - TOL, seed)   # never two at once

    def test_no_cumulative_drift_long_run(self):
        for fps, expect in ((120, 36000), (240, 36000), (60, 36000), (59.94, 35964), (30, 18000)):
            stamps = even_stamps(fps, 600)                       # 10 minutes
            self.assertAlmostEqual(len(throttle_picks(stamps)), expect, delta=1, msg=fps)
        # 119.88 against the 60.000 grid: between every 2nd frame (59.94/s) and the 60/s cap
        n = len(throttle_picks(even_stamps(119.88, 600)))
        self.assertTrue(35964 - 1 <= n <= 36000 + 1, n)

    def test_late_wakeups_keep_60(self):
        """The CI failure: 120 fps arriving up to 8 ms late. Grid rule stays ~60 fps."""
        for seed in range(10):
            stamps = oversleep_stamps(120, 10, 0.008, seed)
            self.assertGreater(rate(throttle_picks(stamps), stamps), 58.5, seed)
            self.assertLessEqual(rate(throttle_picks(stamps), stamps), 60.2, seed)

    def test_stall_then_burst_shows_one_and_resyncs(self):
        stamps = even_stamps(120, 1)
        stall_end = stamps[-1] + NS // 5                        # 200 ms nothing
        burst = [stall_end + k * 40_000 for k in range(24)]     # 24 buffered frames in 1 ms
        after = [burst[-1] + round((k + 1) * NS / 120) for k in range(240)]
        th = capture_mod.DisplayThrottle()
        picks = {t for t in stamps + burst + after if th.due(t)}
        self.assertEqual(len(picks & set(burst)), 1)            # no catch-up burst
        self.assertAlmostEqual(len(picks & set(after)), 120, delta=1)   # back to 60/s

    def test_detects_known_regressions(self):
        """The assertions above must fail for the two earlier rules."""
        even = even_stamps(120, 10)
        exact = [t / NS for t in even]
        shown, last = 0, 0.0
        for t in exact:
            if t - last >= 1.0 / 60:                            # v0.3.2: exact float threshold
                shown, last = shown + 1, t
        self.assertLess(shown / 10, 45)                         # every 3rd frame on float rounding
        late = oversleep_stamps(120, 10, 0.008, 0)
        self.assertLess(rate(legacy_reset_rule(late), late), 54)   # 0.9-margin reset rule drifts


class TestLatestFrame(unittest.TestCase):
    def test_slot_keeps_only_newest_and_one_pending_notification(self):
        box = capture_mod.LatestFrame()
        box.put("a")
        self.assertTrue(box.request())
        box.put("b")
        self.assertFalse(box.request())
        box.put("c")
        self.assertEqual(box.take(), "c")                       # newest, not the one requested for
        self.assertIsNone(box.take())
        self.assertTrue(box.request())


class TestCaptureLoopDeterministic(unittest.TestCase):
    """The real CaptureThread.run() loop, driven synchronously by a simulated clock+source."""

    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def _run(self, stamps, fps=120.0, pre=1.0, post=1.0, gui_every=1, hooks=None, on_shown=None):
        from PySide6.QtCore import Qt

        clock, ref = SimClock(), [None]
        cam = SimCamera(stamps, clock, ref, fps=fps, gui_every=gui_every, hooks=hooks)
        shown, stats, saved, due = [], [], {}, []
        done = threading.Event()
        th = capture_mod.CaptureThread({"type": "device"}, pre_seconds=pre, post_seconds=post, clock=clock)
        ref[0] = th
        orig_due = th._throttle.due
        th._throttle.due = lambda t: (orig_due(t) and (due.append(t) or True))
        th.frame_ready.connect(lambda f: (shown.append((clock.now, f)), on_shown and on_shown()),
                               Qt.DirectConnection)
        th.stats.connect(lambda r, w, h: stats.append(r), Qt.DirectConnection)

        def fake_write(frames, path, rate_, burn):
            saved.update(frames=frames, fps=rate_, path=path)
            done.set()
            return path

        with mock.patch.object(capture_mod, "create_source", return_value=cam), \
                mock.patch.object(capture_mod, "write_clip_pair", side_effect=fake_write):
            th.run()                                  # synchronous: no real-time scheduling
            if hooks:
                self.assertTrue(done.wait(10), "recording never finished")
        return th, cam, shown, stats, saved, due

    def test_all_frames_captured_display_throttled(self):
        """Former real-time test: 120 fps for 2.3 s. Exact counts, no wall-clock window."""
        stamps = even_stamps(120, 2.3)
        th, cam, shown, stats, _, _ = self._run(stamps, pre=3.0)
        self.assertEqual(len(cam.frames), 276)
        self.assertEqual(len(th._buffer), 276)                  # every frame reached the pipeline
        self.assertTrue(all(abs(s - 120) < 0.01 for s in stats), stats)
        self.assertEqual(len(shown), 138)                       # exactly 60 fps over 2.3 s
        self.assertEqual([f for _, f in shown], cam.frames[::2])

    def test_display_for_each_source_rate(self):
        for fps in (30, 60, 120, 240, 59.94, 119.88):
            stamps = even_stamps(fps, 3)
            th, cam, shown, _, _, _ = self._run(stamps, fps=fps, pre=5.0)
            self.assertAlmostEqual(len(th._buffer), min(len(stamps), 120 * 3), delta=3, msg=fps)   # max 120 fps
            self.assertAlmostEqual(len(shown), min(fps, 60) * 3, delta=1, msg=fps)

    def test_recording_gets_every_frame_at_native_rate(self):
        """User case: 3 s before + 5 s after, recording started at t = 4 s."""
        for fps, n_expected in ((120, 961), (119.88, 960), (60, 481)):     # > 120 fps: see test_v14
            stamps = even_stamps(fps, 10)
            k = next(i for i, t in enumerate(stamps) if t >= NS + 4 * NS)
            hooks = {k: lambda th: th.start_recording("x.mp4")}
            _th, cam, _shown, _st, saved, _ = self._run(stamps, fps=fps, pre=3.0, post=5.0, hooks=hooks)
            ids = [id(f) for f in cam.frames]
            first = ids.index(id(saved["frames"][0]))
            self.assertEqual([id(f) for f in saved["frames"]], ids[first:first + len(saved["frames"])], fps)
            self.assertAlmostEqual(len(saved["frames"]), n_expected, delta=1, msg=fps)
            self.assertAlmostEqual(saved["fps"], fps, delta=0.01, msg=fps)

    def test_burst_after_stall_does_not_speed_up_device_clip(self):
        """Release 0.3.4 CI (Intel Mac): capture thread starved, backlog read in a burst ->
        measured 142 fps for a 120 fps device. A device cannot exceed its rate: clip = 120."""
        burst = [NS + k * 100_000 for k in range(120)]          # 1 s backlog read in 12 ms
        stamps = burst + [burst[-1] + round(k * NS / 120) for k in range(1, 360)]
        k = 120 + 60                                            # 0.5 s later: pre-roll holds the burst
        hooks = {k: lambda th: th.start_recording("x.mp4")}
        _th, _cam, _s, _st, saved, _ = self._run(stamps, fps=120, pre=1.0, post=1.0, hooks=hooks)
        self.assertAlmostEqual(len(saved["frames"]), 120 + 60 + 120, delta=1)  # none dropped
        self.assertAlmostEqual(saved["fps"], 120.0, delta=0.01)

    def test_device_delivering_less_keeps_measured_rate(self):
        stamps = even_stamps(100, 6)                            # set to 120, card gives 100
        k = next(i for i, t in enumerate(stamps) if t >= NS + 2 * NS)
        hooks = {k: lambda th: th.start_recording("x.mp4")}
        _th, _cam, _s, _st, saved, _ = self._run(stamps, fps=120, pre=1.0, post=2.0, hooks=hooks)
        self.assertAlmostEqual(saved["fps"], 100.0, delta=0.1)

    def test_irregular_arrival_records_everything(self):
        stamps = oversleep_stamps(120, 4, 0.008, 3)
        th, cam, shown, _, _, _ = self._run(stamps, pre=10.0)
        self.assertEqual(len(th._buffer), len(stamps))
        self.assertGreater(rate(shown, stamps), 58.5)
        self.assertLessEqual(rate(shown, stamps), 60.2)

    def test_slow_gui_never_blocks_capture_and_gets_latest_frame(self):
        """GUI busy: it only gets a turn every 12 frames (100 ms at 120 fps)."""
        stamps = even_stamps(120, 3)
        th, cam, shown, _, _, due = self._run(stamps, pre=5.0, gui_every=12)
        self.assertEqual(len(th._buffer), len(stamps))          # no frame lost for recording
        self.assertEqual(len(shown), len(stamps) // 12)         # one paint per GUI turn, no backlog
        for t, f in shown:                                      # each paint = newest captured frame
            self.assertIs(f, cam.frames[stamps.index(t)])
        self.assertIsNone(th._latest.take())                    # nothing left queued

    def test_gui_frozen_whole_run_queues_one_frame(self):
        stamps = even_stamps(120, 2)
        th, cam, shown, _, _, due = self._run(stamps, pre=5.0, gui_every=None)
        self.assertEqual(len(due), 120)                         # throttle still decided at 60/s
        self.assertEqual(len(shown), 1)                         # delivered once, on release()
        self.assertIs(shown[0][1], cam.frames[-1])              # and it is the newest frame


class TestHighFpsChain(unittest.TestCase):
    """Real threads and real files. Only robust assertions (counts follow elapsed time;
    upper bounds hold for any scheduling). Real-time rates: benchmarks/bench_capture.py."""

    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def _run(self, cam, seconds, pre=1.0, post=1.0, record_at=None, path=None):
        from PySide6.QtCore import Qt

        shown, stats, saved = [], [], {}
        done = threading.Event()
        with mock.patch.object(capture_mod, "create_source", return_value=cam):
            th = capture_mod.CaptureThread({"type": "device"}, pre_seconds=pre, post_seconds=post)
            th.frame_ready.connect(lambda f: shown.append(time.perf_counter()), Qt.DirectConnection)
            th.stats.connect(lambda fps, w, h: stats.append(fps), Qt.DirectConnection)
            th.recording_saved.connect(lambda p: (saved.setdefault("p", p), done.set()), Qt.DirectConnection)
            th.recording_failed.connect(lambda e: (saved.setdefault("e", e), done.set()), Qt.DirectConnection)
            t0 = time.perf_counter()
            th.start()
            if record_at is not None:
                pump(record_at)
                th.start_recording(path)
            pump(max(0.0, seconds - (time.perf_counter() - t0)))
            if record_at is not None:
                end = time.perf_counter() + 30
                while not done.is_set() and time.perf_counter() < end:
                    pump(0.05)
            th.stop()
            th.wait(3000)
            elapsed = time.perf_counter() - t0
        return th, shown, stats, saved, elapsed

    def test_real_thread_display_never_above_60(self):
        cam = FakeCamera(240, size=(60, 80))
        _th, shown, _stats, _, elapsed = self._run(cam, 2.0)
        self.assertGreater(cam.n, 240)
        self.assertLessEqual(len(shown), elapsed * 60 + 2)

    def test_blocked_gui_does_not_slow_capture(self):
        from PySide6.QtCore import Qt

        cam = FakeCamera(120, size=(60, 80))
        shown = []
        with mock.patch.object(capture_mod, "create_source", return_value=cam):
            th = capture_mod.CaptureThread({"type": "device"}, pre_seconds=5.0)
            th.frame_ready.connect(shown.append, Qt.DirectConnection)
            th.start()
            time.sleep(1.5)                                     # GUI thread busy, no events
            n_blocked = len(th._buffer)
            self.app.processEvents()
            th.stop()
            th.wait(3000)
        self.assertGreater(n_blocked, 120)                      # kept reading while GUI was stuck
        self.assertEqual(len(shown), 1)                         # no backlog of stale frames

    def test_recording_keeps_120fps(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "VTO_sprong_001.mp4")
            _th, _s, _st, saved, _ = self._run(FakeCamera(120), 3.0, pre=1.0, post=1.0, record_at=1.2, path=path)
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
            cfg.set("source", {"type": "device", "index": 1, "mirror": False, "width": 1280, "height": 720, "fps": 100,
                               "fourcc": "MJPG"})
            cfg.save()
            win = MainWindow(Config(cfg.path))
            win._ndi_started = True
            spec = win._current_source_spec()
            self.assertEqual(spec, {"type": "device", "index": 1, "mirror": False, "width": 1280, "height": 720, "fps": 100,
                                    "fourcc": "MJPG"})
            self.assertIn("1280\u00d7720 @ 100 fps", win.active_source_label.toolTip())
            win._on_capture_stats(98.6, 1280, 720)
            win.capture = object()
            win._on_capture_stats(98.6, 1280, 720)
            self.assertIn("99 fps", win.active_source_label.toolTip())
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


def tearDownModule():
    try:
        from tests.qtclean import dispose_all
    except ImportError:
        from qtclean import dispose_all
    dispose_all()


if __name__ == "__main__":
    unittest.main()
