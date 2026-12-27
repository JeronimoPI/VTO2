"""VTO application entry point.

Run from source:  python main.py
Packaged:         launched from the VTO.app bundle / VTO.exe
Self-test:        VTO --self-test [report.json]   (checks every bundled dependency; used by CI)
Startup test:     VTO --smoke-test [report.json]  (opens the real main window, records a synthetic
                  120 fps clip through the capture pipeline, then quits; used by CI)
"""
from __future__ import annotations

import os
import sys

# Modules the packaged app must contain. NDI / Stream Deck may fail to load their native
# runtime on a build machine; that is reported as a warning, a missing module is an error.
REQUIRED_MODULES = [
    "numpy", "cv2", "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets", "requests",
    "openpyxl", "psutil", "sqlite3", "PIL", "hid", "StreamDeck.DeviceManager", "cyndilib",
]
NATIVE_RUNTIME_OPTIONAL = {"hid", "StreamDeck.DeviceManager", "cyndilib"}


def self_test(report_path: str | None = None) -> int:
    import importlib
    import io
    import json
    import pkgutil

    report = {"python": sys.version, "frozen": bool(getattr(sys, "frozen", False)),
              "modules": {}, "errors": [], "warnings": []}
    from vto.version import get_version

    report["version"] = get_version()
    for name in REQUIRED_MODULES:
        try:
            mod = importlib.import_module(name)
            report["modules"][name] = str(getattr(mod, "__version__", "ok"))
        except ModuleNotFoundError as exc:
            report["errors"].append(f"{name}: not bundled ({exc})")
        except Exception as exc:  # noqa: BLE001
            target = report["warnings"] if name in NATIVE_RUNTIME_OPTIONAL else report["errors"]
            target.append(f"{name}: {type(exc).__name__}: {exc}")

    import vto

    for info in pkgutil.walk_packages(vto.__path__, "vto."):
        try:
            importlib.import_module(info.name)
            report["modules"][info.name] = "ok"
        except Exception as exc:  # noqa: BLE001
            report["errors"].append(f"{info.name}: {type(exc).__name__}: {exc}")
    if "vto.ui.main_window" not in report["modules"]:
        report["errors"].append("vto.ui.main_window was not found in the bundle")

    try:  # tiny functional checks of the heaviest dependencies
        import cv2
        import numpy as np
        from openpyxl import Workbook

        a = np.zeros((8, 8, 3), np.uint8)
        assert int(cv2.absdiff(a, a + 5).max()) == 5
        wb = Workbook()
        wb.active.append(["ok"])
        wb.save(io.BytesIO())
    except Exception as exc:  # noqa: BLE001
        report["errors"].append(f"functional check: {type(exc).__name__}: {exc}")

    text = json.dumps(report, indent=2)
    print(text)
    if report_path:
        with open(report_path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 1 if report["errors"] else 0


def smoke_test(report_path: str | None = None) -> int:
    """Start the GUI as a user would (temporary settings), run the event loop and push a
    synthetic 120 fps source through CaptureThread -> recorder -> file."""
    import json
    import traceback

    report = {"frozen": bool(getattr(sys, "frozen", False)), "errors": []}
    try:
        _smoke(report)
    except Exception:  # noqa: BLE001 - never leave a windowed exe hanging on an error dialog
        report["errors"].append(traceback.format_exc())
    text = json.dumps(report, indent=2)
    print(text)
    if report_path:
        with open(report_path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 1 if report["errors"] else 0


def _smoke(report: dict) -> None:
    import tempfile
    import time
    import numpy as np
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from vto.config import Config
    from vto.ui.main_window import MainWindow
    from vto.video import capture, recorder, sources

    class Synthetic(sources.VideoSource):
        fps = 120.0

        def open(self):
            self._next = time.perf_counter()

        def read(self):
            wait = self._next - time.perf_counter()
            if wait > 0:
                time.sleep(wait)
            self._next += 1 / self.fps
            return True, np.zeros((180, 320, 3), np.uint8)

        def release(self):
            pass

    app = QApplication(sys.argv)
    tmp = tempfile.mkdtemp(prefix="vto_smoke_")
    config = Config(os.path.join(tmp, "settings.json"))
    config.set("updates", {"check_on_start": False})
    win = MainWindow(config)
    win.show()
    shown, saved = [], {}
    real_create, capture.create_source = capture.create_source, lambda spec: Synthetic()
    try:
        th = capture.CaptureThread({"type": "device"}, pre_seconds=1.0, post_seconds=1.0)
        th.frame_ready.connect(lambda f: shown.append(time.perf_counter()))
        th.recording_saved.connect(lambda p: (saved.setdefault("path", p), app.quit()))
        th.recording_failed.connect(lambda e: (saved.setdefault("error", e), app.quit()))
        th.start()

        def record():
            report["window_visible"] = win.isVisible()
            th.start_recording(os.path.join(tmp, "VTO_smoke_001.mp4"))

        QTimer.singleShot(1500, record)
        QTimer.singleShot(30000, app.quit)
        app.exec()
        th.stop()
        th.wait(3000)
    finally:
        capture.create_source = real_create
    report["window_title"] = win.windowTitle()
    if "path" in saved:
        frames, fps = recorder.load_clip_frames(saved["path"])
        report.update(clip=os.path.basename(saved["path"]), clip_frames=len(frames), clip_fps=fps)
        if len(frames) < 200 or not 110 <= fps <= 130:
            report["errors"].append(f"clip {len(frames)} frames @ {fps:.1f} fps, expected ~240 @ 120")
        from vto.video.interp import Timeline
        from vto.video.slowmo import export_slowmo

        try:                                 # slow-motion export with the bundled encoders
            tl = Timeline(len(frames), fps)
            out = export_slowmo(lambda v: frames[v], tl, os.path.splitext(saved["path"])[0] + "_slowmo.mp4",
                                0, min(59, tl.count - 1), caption="Smoke test")
            back, _f = recorder.load_clip_frames(out)
            report.update(slowmo=os.path.basename(out), slowmo_frames=len(back))
            if len(back) < 55:
                report["errors"].append(f"slow-motion export has {len(back)} frames, expected 60")
        except Exception as exc:  # noqa: BLE001
            report["errors"].append(f"slow-motion export failed: {type(exc).__name__}: {exc}")
    else:
        report["errors"].append(f"recording failed: {saved.get('error', 'timeout')}")
    if len(shown) >= 2:
        report["live_view_fps"] = round((len(shown) - 1) / (shown[-1] - shown[0]), 1)
    from vto.video import interp

    exe = interp.rife_executable()
    report["rife"] = exe or "not bundled"
    if exe:                               # informational: CI machines often have no Vulkan GPU
        a = np.zeros((64, 64, 3), np.uint8)
        b = np.full((64, 64, 3), 200, np.uint8)
        try:
            t0 = time.perf_counter()
            out = interp.rife_interpolate(a, b, 0.5, exe, gpu="cpu")
            report["rife_cpu_test"] = f"ok {out.shape} in {time.perf_counter() - t0:.1f} s"
        except Exception as exc:  # noqa: BLE001
            report["rife_cpu_test"] = f"error: {exc}"
    if not report.get("window_visible"):
        report["errors"].append("main window not visible")
    win.close()


def icon_path() -> str:
    """assets/vto_icon.png, also inside the PyInstaller bundle."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", "vto_icon.png")


def flush_streams() -> None:
    """Flush before the hard exit. In the installed windowed app (no console) stdout/stderr are None."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            try:
                stream.flush()
            except (OSError, ValueError):
                pass


EXIT_WATCHDOG_S = 20.0


def hard_exit(code: int = 0) -> None:
    """End the process now. Windows: TerminateProcess, because ExitProcess runs the DLL detach of
    camera/NDI drivers, which can hang and leave an invisible VTO.exe holding the camera."""
    flush_streams()
    if sys.platform.startswith("win"):
        import ctypes

        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.TerminateProcess(ctypes.c_void_p(k32.GetCurrentProcess()), ctypes.c_uint(code & 0xFFFFFFFF))
    os._exit(code)


def on_main_window_closing(app) -> None:
    """Closing the window always ends VTO: quit the event loop right after the close, and a
    watchdog ends the process if shutting down hangs anyway."""
    import threading

    from PySide6.QtCore import QTimer

    t = threading.Timer(EXIT_WATCHDOG_S, hard_exit, (0,))
    t.daemon = True
    t.start()
    QTimer.singleShot(0, app.quit)


def main() -> int:
    if "--self-test" in sys.argv:
        i = sys.argv.index("--self-test")
        return self_test(sys.argv[i + 1] if len(sys.argv) > i + 1 else None)
    if "--smoke-test" in sys.argv:
        i = sys.argv.index("--smoke-test")
        return smoke_test(sys.argv[i + 1] if len(sys.argv) > i + 1 else None)

    from PySide6.QtWidgets import QApplication

    from vto.config import Config
    from vto.system.network import apply_ndi_adapter
    from vto.ui.main_window import MainWindow

    from PySide6.QtGui import QIcon

    if sys.platform.startswith("win"):
        import ctypes

        # Own taskbar identity, so Windows shows the VTO icon instead of Python's.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.vto.videotakeoff")
    app = QApplication(sys.argv)
    from vto.system.appnap import disable_app_nap

    disable_app_nap()
    app.setApplicationName("VTO")
    app.setOrganizationName("VTO")
    app.setWindowIcon(QIcon(icon_path()))

    from vto.ui.branding import Splash
    from vto.version import get_version

    splash = Splash(get_version())          # 5 s start screen with the logo and version numbers
    splash.start()
    app.processEvents()
    config = Config()
    # Must happen before the NDI runtime loads: restricts NDI to the chosen adapter.
    ndi_ip = apply_ndi_adapter(os.path.dirname(config.path), config.get("network_adapter", ""))
    window = MainWindow(config, ndi_ip=ndi_ip)
    window.closing.connect(lambda: on_main_window_closing(app))
    splash.then(window.show)
    code = app.exec()
    # Hard exit: native NDI/OpenCV threads must not keep an invisible VTO process alive
    # (that would lock the camera and its DLLs and block the next start/update/install).
    hard_exit(code)


if __name__ == "__main__":
    raise SystemExit(main())
