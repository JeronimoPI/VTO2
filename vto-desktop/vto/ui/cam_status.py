"""Cam Control connection status: a background ping about every 2 s.

grey = not connected, green = connected and answering, red = no answer any more.
Turns red only after LOST_AFTER missed answers in a row, so a single lost packet doesn't flash.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import QThread, Signal

INTERVAL_S = 2.0
LOST_AFTER = 2


class CamMonitor(QThread):
    answered = Signal(bool)

    def __init__(self, ping, interval: float = INTERVAL_S, parent=None):
        super().__init__(parent)
        self._ping = ping
        self._interval = interval
        self._stop = threading.Event()

    def run(self) -> None:
        while not self._stop.is_set():
            ok = bool(self._ping())
            if self._stop.is_set():
                break
            self.answered.emit(ok)
            self._stop.wait(self._interval)

    def stop(self) -> None:
        self._stop.set()
        self.wait(3000)


class LinkState:
    """Turns ping results into idle / wait / ok / lost."""

    def __init__(self):
        self.state = "idle"
        self._misses = 0

    def connecting(self) -> str:
        self.state, self._misses = "wait", 0
        return self.state

    def disconnect(self) -> str:
        self.state, self._misses = "idle", 0
        return self.state

    def result(self, ok: bool) -> str:
        if ok:
            self._misses = 0
            self.state = "ok"
        else:
            self._misses += 1
            if self._misses >= LOST_AFTER:
                self.state = "lost"
        return self.state
