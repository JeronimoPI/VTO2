"""RTSP/NDI connection fixes (issue: camera visible in VLC / NDI Monitor, not in VTO) and
the mirror option of the camera selection."""
import errno
import os
import socket
import sys
import threading
import time
import unittest
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from vto.system import network  # noqa: E402
from vto.video import capture as capture_mod  # noqa: E402
from vto.video import sources, streamcheck  # noqa: E402
from vto.video.streamcheck import check_rtsp, mask_url, normalize_stream_url  # noqa: E402


class TestNormalizeUrl(unittest.TestCase):
    def test_user_case_without_scheme(self):
        # the reported error showed the URL as '//192.168.0.222:554/stream/main'
        self.assertEqual(normalize_stream_url("//192.168.0.222:554/stream/main"),
                         "rtsp://192.168.0.222:554/stream/main")

    def test_variants(self):
        for raw, want in (("rtsp://192.168.0.222:554/stream/main", "rtsp://192.168.0.222:554/stream/main"),
                          ("  RTSP://cam/live ", "rtsp://cam/live"),
                          ("rtsp:/cam/live", "rtsp://cam/live"),
                          ("rtsp:cam/live", "rtsp://cam/live"),
                          ("192.168.0.222/stream/main", "rtsp://192.168.0.222/stream/main"),
                          ('"rtsp://a:b@cam:8554/x"', "rtsp://a:b@cam:8554/x"),
                          ("http://cam/mjpeg", "http://cam/mjpeg"),
                          ("", "")):
            self.assertEqual(normalize_stream_url(raw), want, raw)

    def test_mask_password(self):
        self.assertEqual(mask_url("rtsp://admin:geheim@cam:554/x"), "rtsp://admin:***@cam:554/x")
        self.assertEqual(mask_url("rtsp://cam/x"), "rtsp://cam/x")
        self.assertEqual(mask_url("rtsp://admin:p@ss@cam:554/x@y"), "rtsp://admin:***@cam:554/x@y")


class FakeRtspServer:
    """Answers one RTSP request per connection with a fixed status line."""

    def __init__(self, status="RTSP/1.0 200 OK"):
        self.status, self.requests = status, []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                self.requests.append(conn.recv(4096).decode())
                conn.sendall(f"{self.status}\r\nCSeq: 1\r\n\r\n".encode())

    def close(self):
        self.sock.close()


class TestCheckRtsp(unittest.TestCase):
    def test_ok_sends_describe_without_password(self):
        srv = FakeRtspServer()
        try:
            ok, msg = check_rtsp(f"rtsp://admin:geheim@127.0.0.1:{srv.port}/stream/main")
        finally:
            srv.close()
        self.assertTrue(ok, msg)
        self.assertTrue(srv.requests[0].startswith(f"DESCRIBE rtsp://127.0.0.1:{srv.port}/stream/main RTSP/1.0"))
        self.assertNotIn("geheim", srv.requests[0])

    def test_wrong_path_404(self):
        srv = FakeRtspServer("RTSP/1.0 404 Not Found")
        try:
            ok, msg = check_rtsp(f"rtsp://127.0.0.1:{srv.port}/stream/verkeerd")
        finally:
            srv.close()
        self.assertFalse(ok)
        self.assertIn("/stream/verkeerd", msg)

    def test_login_needed_401(self):
        srv = FakeRtspServer("RTSP/1.0 401 Unauthorized")
        try:
            ok, msg = check_rtsp(f"rtsp://127.0.0.1:{srv.port}/x")
            ok2, _ = check_rtsp(f"rtsp://u:p@127.0.0.1:{srv.port}/x")      # FFmpeg does the auth
        finally:
            srv.close()
        self.assertFalse(ok)
        self.assertIn("gebruikersnaam en wachtwoord", msg)
        self.assertTrue(ok2)

    def test_port_closed(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        ok, msg = check_rtsp(f"rtsp://127.0.0.1:{port}/x")
        self.assertFalse(ok)
        self.assertIn(f"weigert poort {port}", msg)

    def test_unknown_name(self):
        with mock.patch("socket.create_connection", side_effect=socket.gaierror("nope")):
            ok, msg = check_rtsp("rtsp://camera.local/x")
        self.assertFalse(ok)
        self.assertIn("IP-adres", msg)

    def test_timeout(self):
        with mock.patch("socket.create_connection", side_effect=socket.timeout()):
            ok, msg = check_rtsp("rtsp://192.168.0.222:554/x", timeout=1)
        self.assertFalse(ok)
        self.assertIn("Geen antwoord van 192.168.0.222:554", msg)

    def test_mac_privacy_block_is_explained(self):
        err = OSError(errno.EHOSTUNREACH, "No route to host")
        with mock.patch("socket.create_connection", side_effect=err), mock.patch.object(sys, "platform", "darwin"):
            ok, msg = check_rtsp("rtsp://192.168.0.222:554/stream/main")
        self.assertFalse(ok)
        self.assertIn("Lokaal netwerk", msg)

    def test_slow_unreachable_is_offline_camera_not_privacy(self):
        err = OSError(errno.EHOSTUNREACH, "No route to host")
        clock = iter([0.0, 3.0])
        with mock.patch("socket.create_connection", side_effect=err), mock.patch.object(sys, "platform", "darwin"), \
                mock.patch.object(streamcheck.time, "monotonic", side_effect=lambda: next(clock)):
            ok, msg = check_rtsp("rtsp://192.168.0.222:554/x")
        self.assertFalse(ok)
        self.assertNotIn("Lokaal netwerk", msg)
        self.assertIn("Staat de camera aan", msg)


class TestRtspSource(unittest.TestCase):
    def test_opens_normalized_url_tcp_first_and_keeps_first_frame(self):
        frame = np.zeros((4, 4, 3), np.uint8)
        seen = []

        class Cap:
            def __init__(self, url, api, params):
                seen.append((url, os.environ.get("OPENCV_FFMPEG_CAPTURE_OPTIONS"), params))

            def isOpened(self):
                return True

            def read(self):
                return True, frame

            def get(self, _p):
                return 30.0

            def release(self):
                pass

        with mock.patch("cv2.VideoCapture", Cap), mock.patch.object(streamcheck, "check_rtsp", return_value=(True, "")):
            src = sources.RTSPSource("//192.168.0.222:554/stream/main")
            src.open()
        self.assertEqual(seen[0][0], "rtsp://192.168.0.222:554/stream/main")
        self.assertEqual(seen[0][1], "rtsp_transport;tcp")
        self.assertIsNone(os.environ.get("OPENCV_FFMPEG_CAPTURE_OPTIONS"))  # restored
        self.assertEqual(src.fps, 30.0)
        ok, f = src.read()
        self.assertTrue(ok)
        self.assertIs(f, frame)

    def test_falls_back_to_udp_then_explains(self):
        tried = []

        class Cap:
            def __init__(self, url, api, params):
                tried.append(os.environ.get("OPENCV_FFMPEG_CAPTURE_OPTIONS"))

            def isOpened(self):
                return False

            def release(self):
                pass

        with mock.patch("cv2.VideoCapture", Cap), mock.patch.object(streamcheck, "check_rtsp", return_value=(True, "")):
            with self.assertRaises(RuntimeError) as e:
                sources.RTSPSource("rtsp://admin:geheim@cam/x").open()
        self.assertEqual(tried, ["rtsp_transport;tcp", None])
        self.assertIn("rtsp://admin:***@cam/x", str(e.exception))

    def test_check_failure_stops_before_ffmpeg(self):
        with mock.patch.object(streamcheck, "check_rtsp", return_value=(False, "weigert poort 554")), \
                mock.patch("cv2.VideoCapture") as vc:
            with self.assertRaises(RuntimeError) as e:
                sources.RTSPSource("rtsp://cam/x").open()
        self.assertIn("weigert poort 554", str(e.exception))
        vc.assert_not_called()

    def test_empty_url(self):
        with self.assertRaises(RuntimeError):
            sources.RTSPSource("  ").open()


class TestLocalNetworkCheck(unittest.TestCase):
    def test_immediate_unreachable_means_blocked(self):
        err = OSError(errno.EHOSTUNREACH, "No route to host")
        with mock.patch("socket.create_connection", side_effect=err), \
                mock.patch.object(network, "default_gateway", return_value="192.168.0.1"):
            self.assertTrue(network.local_network_blocked(["192.168.0.222"]))

    def test_refused_or_timeout_means_allowed(self):
        for err in (ConnectionRefusedError(), socket.timeout()):
            with mock.patch("socket.create_connection", side_effect=err), \
                    mock.patch.object(network, "default_gateway", return_value="192.168.0.1"):
                self.assertFalse(network.local_network_blocked())

    def test_no_targets(self):
        with mock.patch.object(network, "default_gateway", return_value=""):
            self.assertFalse(network.local_network_blocked())

    def test_gateway_on_this_machine(self):
        gw = network.default_gateway()
        if sys.platform in ("darwin",) or sys.platform.startswith("linux"):
            self.assertTrue(gw == "" or gw.count(".") == 3, gw)


class TestNdiExtraIps(unittest.TestCase):
    def tearDown(self):
        sources.set_ndi_extra_ips("")

    def test_format(self):
        sources.set_ndi_extra_ips(" 192.168.0.222 ; 10.0.0.5,, ")
        self.assertEqual(sources.NDI_EXTRA_IPS, "192.168.0.222,10.0.0.5")
        sources.set_ndi_extra_ips("")
        self.assertEqual(sources.NDI_EXTRA_IPS, "")

    def test_finder_gets_extra_ips(self):
        import types

        made = []
        fake = types.SimpleNamespace(Finder=lambda **kw: made.append(kw) or "F")
        with mock.patch.dict(sys.modules, {"cyndilib.finder": fake}):
            sources.set_ndi_extra_ips("192.168.0.222")
            self.assertEqual(sources._new_finder(), "F")
            sources.set_ndi_extra_ips("")
            sources._new_finder()
        self.assertEqual(made, [{"extra_ips": "192.168.0.222"}, {}])

    def test_scan_error_is_reported(self):
        import types

        def boom(**_kw):
            raise RuntimeError("NDI kapot")

        with mock.patch.dict(sys.modules, {"cyndilib.finder": types.SimpleNamespace(Finder=boom)}):
            ok, names = sources.probe_ndi(0.1)
        self.assertEqual((ok, names), (True, []))
        self.assertIn("NDI kapot", sources.last_ndi_error)

    def test_real_ndi_sender_found_by_ip_and_received(self):
        """Real NDI runtime: a sender on this machine, found by asking its IP directly
        (no multicast needed), then a frame is received through NDISource."""
        try:
            from cyndilib.sender import Sender
            from cyndilib.video_frame import VideoSendFrame
            from cyndilib.wrapper.ndi_structs import FourCC
        except Exception as exc:  # noqa: BLE001
            self.fail(f"NDI runtime not loadable: {exc}")
        name = f"VTO-TEST-{os.getpid()}"
        snd = Sender(name)
        vf = VideoSendFrame()
        vf.set_resolution(320, 240)
        vf.set_frame_rate(25)
        vf.set_fourcc(FourCC.BGRA)
        snd.set_video_frame(vf)
        snd.open()
        img = np.zeros((240, 320, 4), np.uint8)
        img[:, :160, 2] = 255                                       # left half red
        stop = threading.Event()

        def pump():
            while not stop.is_set():
                snd.write_video_async(img.ravel())
                time.sleep(0.04)

        pumper = threading.Thread(target=pump, daemon=True)
        pumper.start()
        try:
            sources.set_ndi_extra_ips("127.0.0.1")
            ok, names = sources.probe_ndi(5.0)
            match = [n for n in names if name in n]
            self.assertTrue(ok and match, names)
            src = sources.NDISource(match[0])
            src.open()
            got, end = None, time.monotonic() + 8
            while got is None and time.monotonic() < end:
                r, f = src.read()
                got = f if r else None
                time.sleep(0.05)
            src.release()
            self.assertIsNotNone(got, "no NDI frame received")
            self.assertEqual(got.shape, (240, 320, 3))
            self.assertGreater(int(got[10, 10, 2]), 200)
            self.assertLess(int(got[10, 300, 2]), 50)
        finally:
            stop.set()
            pumper.join(2)          # never close the sender while a write is in flight (native crash)
            snd.close()


class TestMirror(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_capture_flips_every_frame_for_live_and_recording(self):
        from PySide6.QtCore import Qt

        from tests.test_v9 import SimCamera, SimClock, even_stamps

        frame_l = np.zeros((2, 4, 3), np.uint8)
        frame_l[:, 0] = 255                                         # bright column on the left
        clock, ref = SimClock(), [None]
        cam = SimCamera(even_stamps(60, 0.5), clock, ref, fps=60)
        cam.read = (lambda orig: lambda: (lambda r: (r[0], frame_l.copy() if r[0] else None))(orig()))(cam.read)
        th = capture_mod.CaptureThread({"type": "device", "mirror": True}, pre_seconds=5.0, clock=clock)
        ref[0] = th
        shown = []
        th.frame_ready.connect(shown.append, Qt.DirectConnection)
        with mock.patch.object(capture_mod, "create_source", return_value=cam):
            th.run()
        self.assertTrue(th.mirror)
        self.assertEqual(len(th._buffer), 30)
        for _t, f in th._buffer:                                    # what a recording contains
            self.assertEqual(int(f[0, 3, 0]), 255)
            self.assertEqual(int(f[0, 0, 0]), 0)
        self.assertTrue(shown and all(int(f[0, 3, 0]) == 255 for f in shown))

    def test_no_mirror_by_default(self):
        th = capture_mod.CaptureThread({"type": "device"})
        self.assertFalse(th.mirror)

    def test_settings_and_main_window(self):
        import tempfile

        from vto.config import Config
        from vto.ui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as d:
            cfg = Config(os.path.join(d, "s.json"))
            cfg.set("source", {"type": "rtsp", "url": "rtsp://cam/x", "mirror": True, "ndi_ip": "192.168.0.222"})
            cfg.set("updates", {"check_on_start": False})
            win = MainWindow(cfg)
            try:
                self.assertTrue(win.settings.mirror.isChecked())
                self.assertEqual(win.settings.ndi_ip.text(), "192.168.0.222")
                self.assertEqual(win._current_source_spec(), {"type": "rtsp", "url": "rtsp://cam/x", "mirror": True})
                # RTSP field repairs a missing scheme when editing is finished
                win.settings.rtsp_url.setText("//192.168.0.222:554/stream/main")
                win.settings.rtsp_url.editingFinished.emit()
                self.assertEqual(win.settings.rtsp_url.text(), "rtsp://192.168.0.222:554/stream/main")
                # mirror toggles live on a running capture and is saved
                win.capture = mock.Mock(mirror=True)
                win.settings.mirror.setChecked(False)
                self.assertFalse(win.capture.mirror)
                self.assertFalse(Config(os.path.join(d, "s.json")).get("source")["mirror"])
                win.capture = None
                # a changed NDI camera IP starts a new search
                with mock.patch.object(win, "_start_ndi_scan") as scan:
                    win.settings.ndi_ip.setText("192.168.0.50")
                    win.settings.ndi_ip.editingFinished.emit()
                    scan.assert_called_once()
                    win.settings.ndi_ip.setText("192.168.0.222")       # unchanged vs saved: no scan
                    win.settings.ndi_ip.editingFinished.emit()
                    scan.assert_called_once()
                # NDI row: IP field only for NDI
                win.settings.source_type.setCurrentIndex(2)
                form = win.settings._src_form
                self.assertTrue(form.isRowVisible(win.settings.ndi_ip))
                self.assertFalse(form.isRowVisible(win.settings.rtsp_url))
                self.assertTrue(form.isRowVisible(win.settings.mirror))
                win.settings.source_type.setCurrentIndex(1)
                self.assertFalse(form.isRowVisible(win.settings.ndi_ip))
                self.assertTrue(form.isRowVisible(win.settings.rtsp_url))
            finally:
                win.close()

    def test_scan_dialog_texts(self):
        import tempfile

        from PySide6.QtWidgets import QMessageBox

        from vto.config import Config
        from vto.ui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as d:
            cfg = Config(os.path.join(d, "s.json"))
            cfg.set("updates", {"check_on_start": False})
            win = MainWindow(cfg)
            shown = []
            try:
                with mock.patch.object(QMessageBox, "information", side_effect=lambda *a: shown.append(a[2])):
                    win._maybe_warn_local_network(blocked=True, error="")
                    win._maybe_warn_local_network(blocked=False, error="X: y")
                    win._ndi_permission_warned = False
                    win._maybe_warn_local_network(blocked=False, error="X: y")
            finally:
                win.close()
        self.assertIn("Lokaal netwerk", shown[0])
        self.assertEqual(len(shown), 2)                             # 2nd plain warning suppressed
        self.assertIn("NDI-camera IP", shown[1])
        self.assertIn("Technische melding: X: y", shown[1])


def tearDownModule():
    try:
        from tests.qtclean import dispose_all
    except ImportError:
        from qtclean import dispose_all
    dispose_all()


if __name__ == "__main__":
    unittest.main()
