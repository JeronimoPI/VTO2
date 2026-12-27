"""Closing VTO always ends the process (Windows: VTO.exe stayed in Task Manager)."""
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import main as vto_main  # noqa: E402
from vto.config import Config  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402


class TestHardExit(unittest.TestCase):
    def test_windows_terminates_process(self):
        k32 = mock.Mock()
        k32.GetCurrentProcess.return_value = 0xFFFFFFFFFFFFFFFF
        fake = types.SimpleNamespace(windll=types.SimpleNamespace(kernel32=k32), c_void_p=lambda v: v,
                                     c_uint=lambda v: v)
        with mock.patch.object(vto_main.sys, "platform", "win32"), \
                mock.patch.dict(sys.modules, {"ctypes": fake}), mock.patch.object(vto_main.os, "_exit") as ex:
            vto_main.hard_exit(3)
        k32.TerminateProcess.assert_called_once()
        self.assertEqual(k32.TerminateProcess.call_args[0][1], 3)
        ex.assert_called_once_with(3)                     # fallback if TerminateProcess returned

    def test_other_os_os_exit(self):
        with mock.patch.object(vto_main.sys, "platform", "darwin"), mock.patch.object(vto_main.os, "_exit") as ex:
            vto_main.hard_exit(0)
        ex.assert_called_once_with(0)

    def test_flush_with_no_console(self):
        with mock.patch.object(vto_main.sys, "stdout", None), mock.patch.object(vto_main.sys, "stderr", None), \
                mock.patch.object(vto_main.sys, "platform", "linux"), mock.patch.object(vto_main.os, "_exit"):
            vto_main.hard_exit(0)


class TestCloseEndsApp(unittest.TestCase):
    def test_close_quits_loop_and_arms_watchdog(self):
        tmp = tempfile.TemporaryDirectory()
        cfg = Config(os.path.join(tmp.name, "s.json"))
        cfg.set("updates", {"check_on_start": False})
        w = MainWindow(cfg)
        timers = []

        class FakeTimer:
            def __init__(self, sec, fn, args):
                timers.append((sec, fn, args))
                self.daemon = False

            def start(self):
                timers.append("started")

        w.closing.connect(lambda: vto_main.on_main_window_closing(app))
        quit_calls = []
        with mock.patch("threading.Timer", FakeTimer), mock.patch.object(app, "quit", lambda: quit_calls.append(1)):
            w.show()
            w.up_next.show()                             # a second top-level window must not keep VTO alive
            w.close()
            app.processEvents()
        self.assertEqual(timers[0], (vto_main.EXIT_WATCHDOG_S, vto_main.hard_exit, (0,)))
        self.assertIn("started", timers)
        self.assertEqual(quit_calls, [1])
        self.assertFalse(w.up_next.isVisible())
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
