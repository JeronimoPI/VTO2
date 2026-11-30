"""VTO application entry point.

Run from source:  python main.py
Packaged:         launched from the VTO.app bundle / VTO.exe
"""
from __future__ import annotations

import sys


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from vto.config import Config
    from vto.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("VTO")
    app.setOrganizationName("VTO")

    window = MainWindow(Config())
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
