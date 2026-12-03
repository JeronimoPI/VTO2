"""VTO application entry point.

Run from source:  python main.py
Packaged:         launched from the VTO.app bundle / VTO.exe
Self-test:        VTO --self-test [report.json]   (checks every bundled dependency; used by CI)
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


def icon_path() -> str:
    """assets/vto_icon.png, also inside the PyInstaller bundle."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", "vto_icon.png")


def main() -> int:
    if "--self-test" in sys.argv:
        i = sys.argv.index("--self-test")
        return self_test(sys.argv[i + 1] if len(sys.argv) > i + 1 else None)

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
    app.setApplicationName("VTO")
    app.setOrganizationName("VTO")
    app.setWindowIcon(QIcon(icon_path()))

    config = Config()
    # Must happen before the NDI runtime loads: restricts NDI to the chosen adapter.
    ndi_ip = apply_ndi_adapter(os.path.dirname(config.path), config.get("network_adapter", ""))
    window = MainWindow(config, ndi_ip=ndi_ip)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
