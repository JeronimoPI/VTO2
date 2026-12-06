"""Atletiek Events logo: top-left in the main window and the 5-second start screen."""
from __future__ import annotations

import os
import sys
from typing import Optional

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QVBoxLayout, QWidget

LOGO = "atletiek_events.png"
SPLASH_S = 5.0
LATEST_TIMEOUT_S = 2.5          # only shown when GitHub answers quickly


def asset_path(name: str) -> str:
    """assets/<name>, also inside the PyInstaller bundle."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    return os.path.join(base, "assets", name)


def logo_pixmap(height: int = 0, width: int = 0) -> QPixmap:
    pix = QPixmap(asset_path(LOGO))
    if pix.isNull():
        return pix
    if width:
        return pix.scaledToWidth(width, Qt.SmoothTransformation)
    return pix.scaledToHeight(height, Qt.SmoothTransformation) if height else pix


def logo_badge(height: int = 44) -> QFrame:
    """The logo on its own white tile, so it looks right in dark and light mode."""
    tile = QFrame()
    tile.setObjectName("LogoTile")
    tile.setStyleSheet("QFrame#LogoTile { background: #ffffff; border-radius: 6px; }")
    lay = QVBoxLayout(tile)
    lay.setContentsMargins(6, 2, 6, 2)
    lab = QLabel()
    lab.setObjectName("brand-logo")
    lab.setPixmap(logo_pixmap(height=height))
    lab.setToolTip("Atletiek Events vzw \u2014 VTO Video Take-Off")
    lay.addWidget(lab)
    return tile


class _Latest(QThread):
    done = Signal(object)        # newest version string, or None (no answer / dev build)

    def run(self) -> None:
        try:
            from ..updates import fetch_latest

            self.done.emit(fetch_latest(timeout=LATEST_TIMEOUT_S)["version"])
        except Exception:  # noqa: BLE001 - not quickly verifiable: show nothing
            self.done.emit(None)


class Splash(QWidget):
    """Logo + this version (+ newest version when GitHub answers fast). Click to skip."""

    def __init__(self, version: str, seconds: float = SPLASH_S, check_latest: bool = True):
        super().__init__(None, Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setObjectName("splash")
        self.setStyleSheet("QWidget#splash { background: #ffffff; border: 1px solid #c5cad4; }"
                           "QLabel { color: #14161b; background: transparent; }")
        self._version = version
        self._seconds = seconds
        self._then = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(36, 28, 36, 24)
        lay.setSpacing(6)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(width=560))
        logo.setAlignment(Qt.AlignCenter)
        lay.addWidget(logo)
        title = QLabel("VTO \u2014 Video Take-Off")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 20px; font-weight: 700; color: #0f2a44;")
        lay.addWidget(title)
        self.version_label = QLabel(f"Versie {version}")
        self.version_label.setObjectName("splash-version")
        self.version_label.setAlignment(Qt.AlignCenter)
        self.version_label.setStyleSheet("font-size: 15px; font-weight: 600;")
        lay.addWidget(self.version_label)
        self.latest_label = QLabel("")
        self.latest_label.setObjectName("splash-latest")
        self.latest_label.setAlignment(Qt.AlignCenter)
        self.latest_label.setVisible(False)
        lay.addWidget(self.latest_label)
        self._thread: Optional[_Latest] = None
        if check_latest:
            self._thread = _Latest(self)
            self._thread.done.connect(self.show_latest)
            self._thread.start()

    def show_latest(self, latest: Optional[str]) -> None:
        from ..version import is_newer

        if not latest:
            return
        if is_newer(latest, self._version):
            self.latest_label.setText(f"Nieuwe versie beschikbaar: {latest}")
            self.latest_label.setStyleSheet("font-size: 14px; font-weight: 700; color: #c2410c;")
        else:
            self.latest_label.setText("Dit is de nieuwste versie")
            self.latest_label.setStyleSheet("font-size: 14px; font-weight: 600; color: #00754f;")
        self.latest_label.setVisible(True)

    def start(self, then=None) -> None:
        """Show centred; after the 5 seconds (or a click) call `then` (e.g. show the main window)."""
        self._then = then
        self.adjustSize()
        screen = QApplication.primaryScreen()
        if screen is not None:
            g = screen.availableGeometry()
            self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
        self.show()
        self.raise_()
        QTimer.singleShot(int(self._seconds * 1000), self.finish)

    def then(self, fn) -> None:
        """Run fn when the start screen ends (at once if it already ended)."""
        if self.isVisible():
            self._then = fn
        else:
            fn()

    def mousePressEvent(self, _event) -> None:
        self.finish()

    def finish(self) -> None:
        if self._then is None and not self.isVisible():
            return
        then, self._then = self._then, None
        self.close()
        if then is not None:
            then()

    def closeEvent(self, event) -> None:
        if self._thread is not None and self._thread.isRunning():
            self._thread.wait(int(LATEST_TIMEOUT_S * 1000) + 1500)
        super().closeEvent(event)
