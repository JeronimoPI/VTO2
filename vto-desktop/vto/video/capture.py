"""Threaded capture with a continuous pre-roll buffer and record-on-demand.

A QThread continuously pulls frames from the selected source, keeps the most recent
`pre_seconds` in an in-memory ring buffer, and emits each frame for live display. When
recording is triggered it snapshots the pre-roll and keeps appending for `post_seconds`,
then hands the frames off to the clip writer on a worker thread.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Optional

from PySide6.QtCore import QThread, Signal

from .recorder import measured_fps, sane_fps, write_clip_pair
from .sources import create_source


DISPLAY_FPS = 60.0


def due_for_display(now: float, last_shown: float) -> bool:
    """Live view at most DISPLAY_FPS. The 0.9 margin matters: at 120 fps frames come every
    8.3 ms, and an exact 16.67 ms threshold was often missed by a hair (~30 shown per second)."""
    return now - last_shown >= 0.9 / DISPLAY_FPS


class CaptureThread(QThread):
    stats = Signal(float, int, int)     # measured capture fps, width, height (every second)
    frame_ready = Signal(object)        # numpy BGR frame for live display
    recording_started = Signal()
    recording_saved = Signal(str)       # output path
    recording_failed = Signal(str)
    error = Signal(str)
    info = Signal(str)

    def __init__(self, source_spec: dict, pre_seconds: float = 3.0,
                 post_seconds: float = 5.0, parent=None):
        super().__init__(parent)
        self.source_spec = source_spec
        self.pre_seconds = float(pre_seconds)
        self.post_seconds = float(post_seconds)
        self.fps = 30.0

        self._buffer: deque = deque()
        self._lock = threading.Lock()
        self._running = False

        self._recording = False
        self._record_until = 0.0
        self._record_frames: list = []
        self._output_path: Optional[str] = None
        self._burn = None

    # ---- lifecycle -----------------------------------------------------------
    def stop(self) -> None:
        self._running = False

    def run(self) -> None:
        try:
            source = create_source(self.source_spec)
            source.open()
        except Exception as exc:  # noqa: BLE001
            self.error.emit(str(exc))
            return

        self.fps = sane_fps(source.fps)
        self.info.emit(f"Bron geopend: {getattr(source, 'mode_text', '') or f'~{self.fps:.0f} fps'}")
        self._running = True
        last_emit = 0.0
        stats_start, stats_n = time.time(), 0

        try:
            while self._running:
                ok, frame = source.read()
                if not ok or frame is None:
                    time.sleep(0.005)
                    continue
                now = time.time()
                with self._lock:
                    # Pre-roll is kept by time, so a wrong reported fps cannot bloat it.
                    self._buffer.append((now, frame))
                    while self._buffer and now - self._buffer[0][0] > self.pre_seconds:
                        self._buffer.popleft()
                    if self._recording:
                        self._record_frames.append((now, frame))
                        if now >= self._record_until:
                            self._finish_recording()
                # Every frame is captured; the live view gets at most DISPLAY_FPS, so painting
                # in the GUI thread cannot slow down reading at 100+ fps.
                if due_for_display(now, last_emit):
                    last_emit = now
                    self.frame_ready.emit(frame)
                stats_n += 1
                if now - stats_start >= 1.0:
                    h, w = frame.shape[:2]
                    self.stats.emit(stats_n / (now - stats_start), w, h)
                    stats_start, stats_n = now, 0
        except Exception as exc:  # noqa: BLE001
            self.error.emit(str(exc))
        finally:
            source.release()

    # ---- recording -----------------------------------------------------------
    def start_recording(self, output_path: str, burn=None) -> None:
        """Begin a clip: pre-roll from the buffer + post_seconds of new frames.
        `burn(frame) -> frame` draws the reference into every saved frame."""
        with self._lock:
            if self._recording:
                return
            self._burn = burn
            self._output_path = output_path
            self._record_frames = list(self._buffer)  # pre-roll snapshot
            self._record_until = time.time() + self.post_seconds
            self._recording = True
        self.recording_started.emit()

    def _finish_recording(self) -> None:
        """Called with the lock held; copies state then writes off-thread."""
        frames = self._record_frames
        path = self._output_path
        self._recording = False
        self._record_frames = []
        self._output_path = None
        fps = measured_fps([t for t, _ in frames], self.fps)
        frames = [f for _, f in frames]
        burn, self._burn = self._burn, None

        def _worker():
            try:
                # Off the capture loop, so the live image keeps running. The raw copy
                # (Origineel/) is what VTO reviews and measures: burned lines would hide the
                # shoe exactly at the null line.
                self.recording_saved.emit(write_clip_pair(frames, path, fps, burn))
            except Exception as exc:  # noqa: BLE001
                self.recording_failed.emit(str(exc))

        threading.Thread(target=_worker, daemon=True).start()
