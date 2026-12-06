"""QA iteration 5: 16 fps bug (capture mode + throttled display), lazy burn, settings capture mode,
main-window source spec/persistence/live stats, Volgorde best valid take-off."""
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

from tests.test_v9 import FakeCamera, pump  # noqa: E402


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _mock_cap(opened=True, w=1920, h=1080, fps=120.0, backend="V4L2", log=None):
    import cv2

    cap = mock.Mock()
    cap.isOpened.return_value = opened
    cap.set.side_effect = lambda prop, v: (log.append((prop, v)) if log is not None else None) or True
    cap.get.side_effect = lambda prop: {cv2.CAP_PROP_FRAME_WIDTH: w, cv2.CAP_PROP_FRAME_HEIGHT: h,
                                        cv2.CAP_PROP_FPS: fps}.get(prop, 0)
    cap.getBackendName.return_value = backend
    return cap


# ---- sources.py: CaptureDeviceSource / capture_backends / create_source -----------------
class TestCaptureDeviceQA(unittest.TestCase):
    def test_linux_backends(self):
        import cv2

        with mock.patch.object(sys, "platform", "linux"):
            self.assertEqual(sources.capture_backends(), [cv2.CAP_V4L2, cv2.CAP_ANY])

    def test_fallback_to_second_backend_and_release_first(self):
        import cv2

        bad, good = _mock_cap(opened=False), _mock_cap(backend="MSMF")
        with mock.patch("cv2.VideoCapture", side_effect=[bad, good]) as vc, \
                mock.patch.object(sources, "capture_backends", return_value=[cv2.CAP_DSHOW, cv2.CAP_MSMF]):
            src = sources.CaptureDeviceSource(0)
            src.open()
        self.assertEqual(vc.call_args_list, [mock.call(0, cv2.CAP_DSHOW), mock.call(0, cv2.CAP_MSMF)])
        bad.release.assert_called_once()
        self.assertIs(src._cap, good)
        self.assertIn("MSMF", src.mode_text)

    def test_no_backend_opens_raises(self):
        import cv2

        with mock.patch("cv2.VideoCapture", side_effect=[_mock_cap(False), _mock_cap(False)]), \
                mock.patch.object(sources, "capture_backends", return_value=[cv2.CAP_V4L2, cv2.CAP_ANY]):
            with self.assertRaises(RuntimeError):
                sources.CaptureDeviceSource(3).open()

    def test_values_and_order_requested(self):
        import cv2

        log = []
        with mock.patch("cv2.VideoCapture", return_value=_mock_cap(log=log)), \
                mock.patch.object(sources, "capture_backends", return_value=[cv2.CAP_V4L2]):
            sources.CaptureDeviceSource(0, 1280, 720, 100, "YUY2").open()
        self.assertEqual(log, [(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"YUY2")),
                               (cv2.CAP_PROP_FRAME_WIDTH, 1280), (cv2.CAP_PROP_FRAME_HEIGHT, 720),
                               (cv2.CAP_PROP_FPS, 100.0)])

    def test_automatic_format_sets_no_fourcc(self):
        import cv2

        log = []
        with mock.patch("cv2.VideoCapture", return_value=_mock_cap(log=log)), \
                mock.patch.object(sources, "capture_backends", return_value=[cv2.CAP_V4L2]):
            src = sources.CaptureDeviceSource(0, 1920, 1080, 120, "")
            src.open()
        self.assertNotIn(cv2.CAP_PROP_FOURCC, [p for p, _ in log])
        self.assertIn("gevraagd 1920\u00d71080 @ 120 fps \u2014", src.mode_text)

    def test_device_refuses_mode_reports_real(self):
        """Card falls back to 640x480@30: mode_text must show that (user sees why fps is low)."""
        import cv2

        with mock.patch("cv2.VideoCapture", return_value=_mock_cap(w=640, h=480, fps=30)), \
                mock.patch.object(sources, "capture_backends", return_value=[cv2.CAP_V4L2]):
            src = sources.CaptureDeviceSource(0)
            src.open()
        self.assertEqual(src.fps, 30)
        self.assertIn("apparaat meldt 640\u00d7480 @ 30 fps", src.mode_text)

    def test_device_reports_zero_fps(self):
        import cv2

        with mock.patch("cv2.VideoCapture", return_value=_mock_cap(fps=0)), \
                mock.patch.object(sources, "capture_backends", return_value=[cv2.CAP_V4L2]):
            src = sources.CaptureDeviceSource(0)
            src.open()
        self.assertEqual(src.fps, 120)          # falls back to the requested rate
        self.assertIn("apparaat meldt 1920\u00d71080 @ 0 fps", src.mode_text)

    def test_create_source_partial_and_legacy_specs(self):
        self.assertEqual(sources.create_source({"type": "device", "index": 0}).requested,
                         (1920, 1080, 120.0, "MJPG"))   # legacy config without mode
        self.assertEqual(sources.create_source({"type": "device", "fps": 60}).requested,
                         (1920, 1080, 60.0, "MJPG"))
        self.assertEqual(sources.create_source({"type": "device", "fourcc": "YUY2", "width": 1280,
                                                "height": 720}).requested, (1280, 720, 120.0, "YUY2"))
        self.assertEqual(sources.create_source({"type": "device", "fps": None}).requested[2], 120.0)
        self.assertIsInstance(sources.create_source({"type": "rtsp", "url": "x"}), sources.RTSPSource)

    def test_create_source_none_spec(self):
        """create_source(None) - type defaults to device; should not crash."""
        src = sources.create_source(None)
        self.assertEqual(src.requested, (1920, 1080, 120.0, "MJPG"))


# ---- capture.py: full pipeline at 120 fps, user's case 3 s + 5 s -------------------------
class TestUserCase120fps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def test_pre3_post5_gives_about_960_frames(self):
        from PySide6.QtCore import Qt

        cam = FakeCamera(120, size=(120, 160))
        shown, stats, saved = [], [], {}
        done = threading.Event()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "VTO_sprong_001.mp4")
            burned = []
            with mock.patch.object(capture_mod, "create_source", return_value=cam):
                th = capture_mod.CaptureThread({"type": "device"}, pre_seconds=3.0, post_seconds=5.0)
                th.frame_ready.connect(lambda f: shown.append(time.perf_counter()), Qt.DirectConnection)
                th.stats.connect(lambda fps, w, h: stats.append((time.perf_counter(), fps, w, h)),
                                 Qt.DirectConnection)
                th.recording_saved.connect(lambda p: (saved.setdefault("p", p), done.set()), Qt.DirectConnection)
                th.recording_failed.connect(lambda e: (saved.setdefault("e", e), done.set()), Qt.DirectConnection)
                th.start()
                pump(3.3)  # pre-roll full; GUI event loop running as in the app
                th.start_recording(path, burn=lambda f: (burned.append(1), f)[1])
                end = time.perf_counter() + 30
                while not done.is_set() and time.perf_counter() < end:
                    pump(0.05)
                self.assertTrue(done.is_set(), "recording never finished")
                th.stop()
                th.wait(3000)
            self.assertNotIn("e", saved, saved)
            frames, fps = recorder.load_clip_frames(saved["p"])
            raw = recorder.find_raw(saved["p"])
            self.assertIsNotNone(raw)
            raw_frames, raw_fps = recorder.load_clip_frames(raw)
            self.assertGreaterEqual(len(shown), 2, "live view never painted")
            window = shown[-1] - shown[0]
            # informational only (real-time, runner dependent): shown frames / their own time span
            print(f"\n[user case] clip={os.path.basename(saved['p'])} frames={len(frames)} fps={fps:.2f} "
                  f"raw={len(raw_frames)} stats={[round(s[1], 1) for s in stats]} "
                  f"shown={len(shown)} in {window:.2f} s = {len(shown) / window:.1f}/s")
            self.assertLessEqual(len(shown), window * 60 + 2)   # never above the 60 fps cap
            self.assertGreater(len(frames), 900)          # 8 s x 120 = 960, NOT 135
            self.assertLess(len(frames), 1000)
            self.assertEqual(len(frames), len(raw_frames))
            self.assertGreater(fps, 110)
            self.assertLess(fps, 130)
            self.assertEqual(len(burned), len(frames))
        # stats ~ every second, all ~120 fps, correct w/h
        self.assertGreaterEqual(len(stats), 6)
        gaps = [b[0] - a[0] for a, b in zip(stats, stats[1:])]
        self.assertTrue(all(0.9 < g < 1.3 for g in gaps), gaps)
        # ~120 fps. A busy CI host can stall the capture thread for a moment, after which the
        # backlog is read in a burst (seen on Intel Mac CI: 91.6 then 152.8). The clip above
        # already has exactly every frame; here: the average rate and no collapse in any second.
        rates = [s[1] for s in stats]
        self.assertTrue(112 < sum(rates) / len(rates) < 128, stats)
        self.assertTrue(all(70 < r < 180 for r in rates), stats)
        self.assertEqual((stats[-1][2], stats[-1][3]), (160, 120))

    def test_display_throttle_with_240fps_source(self):
        from PySide6.QtCore import Qt

        cam = FakeCamera(240, size=(60, 80))
        shown = []
        with mock.patch.object(capture_mod, "create_source", return_value=cam):
            th = capture_mod.CaptureThread({"type": "device"}, pre_seconds=1.0, post_seconds=1.0)
            th.frame_ready.connect(lambda f: shown.append(1), Qt.DirectConnection)
            t0 = time.perf_counter()
            th.start()
            pump(2.0)
            th.stop()
            th.wait(3000)
            elapsed = time.perf_counter() - t0
        self.assertGreater(cam.n, 400)
        self.assertLessEqual(len(shown), elapsed * 60 + 2)
        # pre-roll is time based: ~1 s of frames, and a 240 fps camera is thinned to max 120 fps
        self.assertTrue(100 <= len(th._buffer) <= 124, len(th._buffer))

    def test_source_open_error_emits_error(self):
        from PySide6.QtCore import Qt

        errs = []
        bad = mock.Mock()
        bad.open.side_effect = RuntimeError("Could not open capture device #0.")
        with mock.patch.object(capture_mod, "create_source", return_value=bad):
            th = capture_mod.CaptureThread({"type": "device"})
            th.error.connect(errs.append, Qt.DirectConnection)
            th.start()
            th.wait(3000)
        self.assertEqual(errs, ["Could not open capture device #0."])


# ---- recorder.py: write_clip_pair ----------------------------------------------------------
class TestWriteClipPairQA(unittest.TestCase):
    def test_pair_same_count_and_burn_only_in_main(self):
        frames = [np.full((120, 160, 3), i * 10, np.uint8) for i in range(20)]

        def burn(f):
            out = f.copy()
            out[:, 78:82] = (0, 0, 255)
            return out

        with tempfile.TemporaryDirectory() as d:
            main = recorder.write_clip_pair(frames, os.path.join(d, "VTO_sprong_002.mp4"), 120.0, burn)
            raw = recorder.find_raw(main)
            self.assertEqual(os.path.basename(os.path.dirname(raw)), "Origineel")
            mf, mfps = recorder.load_clip_frames(main)
            rf, _ = recorder.load_clip_frames(raw)
            self.assertEqual(len(mf), 20)
            self.assertEqual(len(rf), 20)
            self.assertAlmostEqual(mfps, 120.0, delta=1)
            self.assertGreater(int(mf[5][60, 80, 2]) - int(rf[5][60, 80, 2]), 100)  # red only in burned
        self.assertTrue(all(f[:, 78:82].max() in (f.max(),) for f in frames[:1]))  # input untouched

    def test_non_integer_fps_file(self):
        """Measured fps like 119.87 must still produce a readable clip at ~120 fps."""
        frames = [np.zeros((120, 160, 3), np.uint8)] * 30
        with tempfile.TemporaryDirectory() as d:
            p = recorder.write_clip(frames, os.path.join(d, "x.mp4"), 119.8734)
            got, fps = recorder.load_clip_frames(p)
            print(f"\n[non-int fps] written={os.path.basename(p)} fps={fps:.3f} frames={len(got)}")
            self.assertEqual(len(got), 30)
            self.assertAlmostEqual(fps, 120.0, delta=0.01)  # stored as a whole rate on every platform
            self.assertTrue(p.endswith(".mp4"), p)  # stays MP4, no silent AVI fallback
        for odd in (59.94006, 119.8801, 100.333, 239.9, 29.97, 24.5):
            with tempfile.TemporaryDirectory() as d:
                p = recorder.write_clip(frames, os.path.join(d, "x.mp4"), odd)
                self.assertTrue(p.endswith(".mp4"), odd)
                self.assertAlmostEqual(recorder.load_clip_frames(p)[1], round(odd), delta=0.01)


# ---- settings_dialog.py ------------------------------------------------------------------
class TestSettingsCaptureModeQA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def test_roundtrip_all_combinations(self):
        from vto.ui.settings_dialog import SettingsDialog

        d = SettingsDialog()
        n = 0
        for w, h in sources.RESOLUTIONS:
            for f in sources.FRAME_RATES:
                for code, _ in sources.FORMATS:
                    m = {"width": w, "height": h, "fps": f, "fourcc": code}
                    d.set_capture_mode(m)
                    self.assertEqual(d.capture_mode(), m)
                    n += 1
        self.assertEqual(n, len(sources.RESOLUTIONS) * len(sources.FRAME_RATES) * len(sources.FORMATS))  # 4 x 5 x 3, max 120 fps

    def test_rows_visible_only_for_device(self):
        from vto.ui.settings_dialog import SettingsDialog

        d = SettingsDialog()
        for idx in (0, 1, 2, 0):
            d.source_type.setCurrentIndex(idx)
            for w in (d.cap_res, d.cap_fps, d.cap_fmt, d.cap_mem):
                self.assertEqual(d._src_form.isRowVisible(w), idx == 0, (idx, w))

    def test_changes_emit_source_changed_and_set_does_not(self):
        from vto.ui.settings_dialog import SettingsDialog

        d = SettingsDialog()
        hits = []
        d.source_changed.connect(lambda: hits.append(1))
        d.set_capture_mode({"width": 1280, "height": 720, "fps": 60, "fourcc": ""})
        self.assertEqual(hits, [])
        for combo in (d.cap_res, d.cap_fps, d.cap_fmt):
            combo.setCurrentIndex((combo.currentIndex() + 1) % combo.count())
        self.assertEqual(len(hits), 3)

    def test_memory_label(self):
        from vto.ui.settings_dialog import SettingsDialog

        d = SettingsDialog()
        d.set_clip_seconds(3 + 5)
        self.assertIn("(8 s)", d.cap_mem.text())
        self.assertIn("6.0 GB", d.cap_mem.text())
        self.assertIn("16 GB", d.cap_mem.text())
        self.assertIn("2.2 GB voorbuffer", d.cap_mem.text())
        self.assertIn("piek ca. 8.2 GB", d.cap_mem.text())
        d.set_capture_mode({"width": 1920, "height": 1080, "fps": 60, "fourcc": "MJPG"})  # 2.99 + 1.12 GB
        self.assertIn("3.0 GB", d.cap_mem.text())
        self.assertIn("16 GB", d.cap_mem.text())  # peak 4.1 GB > 4
        d.set_capture_mode({"width": 1280, "height": 720, "fps": 120, "fourcc": "MJPG"})  # 2.65 + 1.0 GB
        self.assertNotIn("16 GB", d.cap_mem.text())
        d.set_capture_mode({"width": 1920, "height": 1080, "fps": 60, "fourcc": "MJPG"})
        d.set_clip_seconds(2)
        self.assertIn("(2 s)", d.cap_mem.text())
        self.assertIn("0.7 GB", d.cap_mem.text())

    def test_unknown_mode_falls_back_to_first_items(self):
        from vto.ui.settings_dialog import SettingsDialog

        d = SettingsDialog()
        d.set_capture_mode({"width": 1111, "height": 222, "fps": 77, "fourcc": "H264"})
        m = d.capture_mode()
        self.assertIn((m["width"], m["height"]), sources.RESOLUTIONS)
        self.assertIn(m["fps"], sources.FRAME_RATES)


# ---- main_window.py: spec, Start persists, live stats, stop resets; Volgorde best ---------
class TestMainWindowQA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def _win(self, d, source=None, extra=None):
        from vto.config import Config
        from vto.ui.main_window import MainWindow

        cfg = Config(os.path.join(d, "s.json"))
        if source is not None:
            cfg.set("source", source)
        for k, v in (extra or {}).items():
            cfg.set(k, v)
        cfg.save()
        win = MainWindow(Config(cfg.path))
        win._ndi_started = True
        return win

    def test_start_persists_mode_live_stats_and_stop_resets(self):
        with tempfile.TemporaryDirectory() as d:
            win = self._win(d, {"type": "device", "index": 0})
            win.settings.set_capture_mode({"width": 1280, "height": 720, "fps": 120, "fourcc": "YUY2"})
            win._update_active_source_label()
            self.assertIn("1280\u00d7720 @ 120 fps", win.active_source_label.toolTip())
            cam = FakeCamera(120, size=(72, 128))
            with mock.patch.object(capture_mod, "create_source", return_value=cam):
                win._toggle_capture()
                t0 = time.time()
                while time.time() - t0 < 2.6:
                    self.app.processEvents()
                    time.sleep(0.02)
                running = win.active_source_label.toolTip()      # full text (label is shortened)
                win._toggle_capture()
            self.assertIsNone(win.capture)
            print(f"\n[main window] running label: {running!r} -> stopped: {win.active_source_label.text()!r}")
            self.assertRegex(running, r"128\u00d772 \u00b7 1[0-3]\d fps")
            self.assertIn("1280\u00d7720 @ 120 fps", win.active_source_label.toolTip())
            from vto.config import Config

            saved = Config(win.config.path).get("source")
            self.assertEqual({k: saved[k] for k in ("type", "index", "width", "height", "fps", "fourcc")},
                             {"type": "device", "index": 0, "width": 1280, "height": 720, "fps": 120,
                              "fourcc": "YUY2"})
            win.results.close()
            win2 = self._win(d)
            self.assertEqual(win2.settings.capture_mode(),
                             {"width": 1280, "height": 720, "fps": 120, "fourcc": "YUY2"})
            self.assertEqual(win2._current_source_spec()["fourcc"], "YUY2")
            win2.results.close()

    def test_legacy_config_defaults_to_1080p120(self):
        with tempfile.TemporaryDirectory() as d:
            win = self._win(d, {"type": "device", "index": 2})
            self.assertEqual(win._current_source_spec(), {"type": "device", "index": 2, "mirror": False, "width": 1920,
                                                          "height": 1080, "fps": 120, "fourcc": "MJPG"})
            win.results.close()

    def test_rtsp_spec_has_no_mode(self):
        with tempfile.TemporaryDirectory() as d:
            win = self._win(d, {"type": "rtsp", "url": "rtsp://h/s", "mirror": False})
            self.assertEqual(win._current_source_spec(), {"type": "rtsp", "url": "rtsp://h/s", "mirror": False})
            win.results.close()

    def test_up_next_manual_mode_best(self):
        with tempfile.TemporaryDirectory() as d:
            win = self._win(d)
            win.athlete_combo.setEditText("Cas")
            win.up_next.show()
            win._refresh_up_next()
            self.assertEqual(win.up_next.now_name.text(), "Cas")
            self.assertEqual(win.up_next.now_best.text(), "Nog geen geldige sprong")
            self.assertEqual(win.up_next.next_best.text(), "")
            ctx = win._competition_context()
            jid = win.results.add_jump(f"{d}/c1.mp4", {"name": "Cas"}, ctx)
            win._review_mode, win._current_jump_id = True, jid
            win._on_measured(4.24, False)           # measurement in review -> refresh
            self.assertEqual(win.up_next.now_best.text(), "Beste geldige afzet: 4.2 cm")
            jid2 = win.results.add_jump(f"{d}/c2.mp4", {"name": "Cas"}, ctx)
            win._current_jump_id = jid2
            win._on_measured(1.1, True)             # foul does not count
            self.assertEqual(win.up_next.now_best.text(), "Beste geldige afzet: 4.2 cm")
            win.up_next.close()
            win.results.close()

    def test_up_next_bib_only_athletes(self):
        athletes = [{"name": "", "bib": "7"}, {"name": "Dee", "bib": ""}]
        with tempfile.TemporaryDirectory() as d:
            win = self._win(d, extra={"atletieknu": {"enabled": True, "competition": {"name": "M"},
                                                     "discipline": {"name": "Ver"}, "group": {"name": "G"},
                                                     "athletes": athletes}})
            ctx = win._competition_context()
            jid = win.results.add_jump(f"{d}/a.mp4", {"name": "", "bib": "7"}, ctx)
            win.results.set_measurement(jid, 3.3, False)
            win.up_next.show()
            win._refresh_up_next()
            self.assertEqual(win.up_next.now_best.text(), "Beste geldige afzet: 3.3 cm")
            self.assertEqual(win.up_next.next_best.text(), "Nog geen geldige sprong")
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
