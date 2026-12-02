"""VTO application entry point.

Run from source:  python main.py
Packaged:         launched from the VTO.app bundle / VTO.exe
"""
from __future__ import annotations

import os
import sys


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from vto.config import Config
    from vto.system.network import apply_ndi_adapter
    from vto.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("VTO")
    app.setOrganizationName("VTO")

    config = Config()
    # Must happen before the NDI runtime loads: restricts NDI to the chosen adapter.
    ndi_ip = apply_ndi_adapter(os.path.dirname(config.path), config.get("network_adapter", ""))
    window = MainWindow(config, ndi_ip=ndi_ip)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
