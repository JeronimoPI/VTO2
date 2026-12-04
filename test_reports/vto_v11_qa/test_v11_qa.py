"""QA iteration_8: RTSP scheme fix against a REAL mediamtx server, diagnostics, NDI, mirror."""
import errno
import os
import socket
import sys
import tempfile
import time
import unittest
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, "/app/vto-desktop")

from vto.system import network  # noqa: E402
from vto.video import capture as capture_mod  # noqa: E402
from vto.video import sources, streamcheck  # noqa: E402
from vto.video.streamcheck import check_rtsp, mask_url, normalize_stream_url  # noqa: E402

HOST, PORT, PATH = "127.0.0.1", 8554, "/stream/main"


def _server_up():
    try:
        socket.create_connection((HOST, PORT), timeout=1).close()
        return True
    except OSError:
        return False


# ---- Real RTSP (customer case: URL without 'rtsp:') ---------------------------
@unittest.skipUnless(_server_up(), "mediamtx not running")
class TestRealRtsp(unittest.TestCase):
    def _open_read(self, url, n=10):
        src = sources.RTSPSource(url)
        t0 = time.monotonic()
        src.open()
        frames = []
        try:
            for _ in range(n):
                ok, f = src.read()
                if ok:
                    frames.append(f)
        finally:
            src.release()
        return frames, time.monotonic() - t0, src.fps

    def test_customer_form_double_slash(self):
        frames, dt, fps = self._open_read(f"//{HOST}:{PORT}{PATH}")
        self.assertGreaterEqual(len(frames), 8)
        self.assertEqual(frames[0].shape, (720, 1280, 3))
        print(f"\n[real rtsp //] {len(frames)} frames in {dt:.2f}s fps={fps}")

    def test_bare_host(self):
        frames, _, _ = self._open_read(f"{HOST}:{PORT}{PATH}")
        self.assertEqual(frames[0].shape, (720, 1280, 3))

    def test_full_scheme(self):
        frames, _, _ = self._open_read(f"rtsp://{HOST}:{PORT}{PATH}")
        self.assertEqual(frames[0].shape, (720, 1280, 3))

    def test_wrong_path_real_404(self):
        ok, msg = check_rtsp(f"rtsp://{HOST}:{PORT}/stream/verkeerd")
        self.assertFalse(ok)
        self.assertIn("404", msg)
        self.assertIn("/stream/verkeerd", msg)
        with self.assertRaises(RuntimeError) as e:
            sources.RTSPSource(f"//{HOST}:{PORT}/stream/verkeerd").open()
        self.assertIn("404", str(e.exception))

    def test_real_check_ok(self):
        self.assertEqual(check_rtsp(f"rtsp://{HOST}:{PORT}{PATH}"), (True, ""))

    def test_capture_thread_real_rtsp_with_mirror(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        th = capture_mod.CaptureThread({"type": "rtsp", "url": f"//{HOST}:{PORT}{PATH}", "mirror": True},
                                       pre_seconds=1.0)
        errs = []
        th.error.connect(errs.append)
        th.start()
        end = time.monotonic() + 15
        while time.monotonic() < end and len(th._buffer) < 10 and not errs:
            time.sleep(0.1)
        th.stop()
        th.wait(3000)
        self.assertFalse(errs, errs)
        self.assertGreaterEqual(len(th._buffer), 10)
        self.assertEqual(th._buffer[-1][1].shape, (720, 1280, 3))


# ---- Diagnostics -----------------------------------------------------------------
class TestDiagnostics(unittest.TestCase):
    def test_closed_port(self):
        s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
        ok, msg = check_rtsp(f"//127.0.0.1:{p}/x" and f"rtsp://127.0.0.1:{p}/x")
        self.assertFalse(ok)
        self.assertIn("weigert poort", msg)

    def test_unknown_host_real_dns(self):
        ok, msg = check_rtsp("rtsp://no-such-camera-xyz.invalid/x", timeout=2)
        self.assertFalse(ok)
        self.assertIn("onbekend", msg)

    def test_linux_unreachable_no_mac_hint(self):
        err = OSError(errno.EHOSTUNREACH, "No route to host")
        with mock.patch("socket.create_connection", side_effect=err), mock.patch.object(sys, "platform", "linux"):
            ok, msg = check_rtsp("rtsp://192.168.0.222:554/stream/main")
        self.assertFalse(ok)
        self.assertNotIn("Lokaal netwerk", msg)

    def test_mac_enetunreach_immediate_hint(self):
        err = OSError(errno.ENETUNREACH, "Network is unreachable")
        with mock.patch("socket.create_connection", side_effect=err), mock.patch.object(sys, "platform", "darwin"):
            ok, msg = check_rtsp("rtsp://192.168.0.222:554/stream/main")
        self.assertFalse(ok)
        self.assertIn(streamcheck.MAC_PERMISSION_HINT, msg)

    def test_error_message_masks_password_everywhere(self):
        err = ConnectionRefusedError()
        with mock.patch("socket.create_connection", side_effect=err):
            ok, msg = check_rtsp("rtsp://admin:geheim@192.168.0.222:554/x")
        self.assertNotIn("geheim", msg)

    def test_mask_password_with_at_sign(self):
        # passwords may contain '@' (user would type it unescaped)
        self.assertNotIn("p@ss", mask_url("rtsp://admin:p@ss@cam/x"))

    def test_normalize_extra(self):
        cases = {
            "rtsp://192.168.0.222:554/stream/main": "rtsp://192.168.0.222:554/stream/main",
            "//192.168.0.222:554/stream/main": "rtsp://192.168.0.222:554/stream/main",
            "camera.local:554/live": "rtsp://camera.local:554/live",
            "localhost:8554/x": "rtsp://localhost:8554/x",
            "rtsps://cam/x": "rtsps://cam/x",
            "rtsp://admin:pw@192.168.0.222:554/stream/main": "rtsp://admin:pw@192.168.0.222:554/stream/main",
        }
        for raw, want in cases.items():
            self.assertEqual(normalize_stream_url(raw), want, raw)


# ---- NDI ---------------------------------------------------------------------------
class TestNdi(unittest.TestCase):
    def tearDown(self):
        sources.set_ndi_extra_ips("")

    def test_ndi_open_not_found_message_mentions_ip(self):
        sources.set_ndi_extra_ips("127.0.0.2")
        with self.assertRaises(RuntimeError) as e:
            sources.NDISource("NOPE (Camera)").open()
        self.assertIn("NDI-camera IP", str(e.exception))

    def test_scan_thread_darwin_sets_blocked(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from vto.ui.main_window import _NdiScanThread
        th = _NdiScanThread(0.1, lan_hosts=["192.168.0.222"])
        with mock.patch.object(sources, "probe_ndi", return_value=(True, [])), \
                mock.patch.object(sys, "platform", "darwin"), \
                mock.patch.object(network, "local_network_blocked", return_value=True) as lnb:
            th.run()
        self.assertTrue(th.blocked)
        lnb.assert_called_once_with(["192.168.0.222"])


# ---- Main window integration ---------------------------------------------------------
class TestWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_toggle_capture_saves_normalized_url_and_mirror(self):
        from vto.config import Config
        from vto.ui.main_window import MainWindow
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            cfg = Config(p)
            cfg.set("updates", {"check_on_start": False})
            win = MainWindow(cfg)
            try:
                win.settings.source_type.setCurrentIndex(1)
                win.settings.rtsp_url.setText("//192.168.0.222:554/stream/main")  # no editingFinished
                win.settings.mirror.setChecked(True)
                with mock.patch("vto.ui.main_window.CaptureThread") as CT:
                    win._toggle_capture()
                spec = CT.call_args[0][0]
                self.assertEqual(spec, {"type": "rtsp", "url": "rtsp://192.168.0.222:554/stream/main", "mirror": True})
                saved = Config(p).get("source")
                self.assertEqual(saved["url"], "rtsp://192.168.0.222:554/stream/main")
                self.assertTrue(saved["mirror"])
                win.capture = None
                # restore in a fresh window
                win2 = MainWindow(Config(p))
                try:
                    self.assertTrue(win2.settings.mirror.isChecked())
                    self.assertEqual(win2.settings.source_type.currentIndex(), 1)
                finally:
                    win2.close()
            finally:
                win.close()

    def test_ndi_spec_sets_extra_ips(self):
        from vto.config import Config
        from vto.ui.main_window import MainWindow
        with tempfile.TemporaryDirectory() as d:
            cfg = Config(os.path.join(d, "s.json"))
            cfg.set("updates", {"check_on_start": False})
            win = MainWindow(cfg)
            try:
                win.settings.source_type.setCurrentIndex(2)
                win.settings.ndi_ip.setText("192.168.0.222")
                spec = win._current_source_spec()
                self.assertEqual(spec["type"], "ndi")
                self.assertEqual(sources.NDI_EXTRA_IPS, "192.168.0.222")
            finally:
                sources.set_ndi_extra_ips("")
                win.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
