"""Threaded capture with a continuous pre-roll buffer and record-on-demand.

A QThread continuously pulls frames from the selected source, keeps the most recent
`pre_seconds` in an in-memory ring buffer and appends every frame to a running recording.
The live view is decoupled: the GUI is notified at most DISPLAY_FPS times per second and then
takes the newest frame from a one-frame mailbox, so a slow GUI never queues frames or slows
down capture.
All timing uses one monotonic integer-nanosecond clock (injectable for tests).
"""
from __future__ import annotations

import os

import threading
import time
from collections import deque
from typing import Callable, Optional

from PySide6.QtCore import QThread, Qt, Signal

from .recorder import measured_fps, sane_fps, write_clip_pair
import cv2
import numpy as np

from .sources import MAX_FPS, create_source

DISPLAY_FPS = 60.0
NS = 1_000_000_000


class DisplayThrottle:
    """Live-view limiter on a fixed time grid (integer ns, no float boundary errors).

    Each shown frame moves the deadline one interval along the grid, so lateness does not
    accumulate (no drift) and the long-term rate cannot exceed `max_fps`. Frames up to
    interval/4 early still count (capture jitter). The deadline is never closer than half an
    interval to the frame just shown: after a stall the buffered burst is not painted.
    """

    def __init__(self, max_fps: float = DISPLAY_FPS):
        self.interval = round(NS / max_fps)
        self.tolerance = self.interval // 4
        self._next: Optional[int] = None

    def due(self, now_ns: int) -> bool:
        if self._next is not None and now_ns < self._next - self.tolerance:
            return False
        grid = now_ns + self.interval if self._next is None else self._next + self.interval
        self._next = max(grid, now_ns + self.interval // 2)
        return True


class RateCap:
    """Token bucket: long-run rate <= max_fps while network jitter (a few frames early or late)
    passes unharmed, so a real 120 fps stream keeps every frame and 200+ fps is thinned out."""

    def __init__(self, max_fps: float, burst: int = 3):
        self.interval = NS / max_fps
        self.burst = burst
        self._tokens = float(burst)
        self._last: Optional[int] = None

    def allow(self, now_ns: int) -> bool:
        if self._last is not None:
            self._tokens = min(self.burst, self._tokens + (now_ns - self._last) / self.interval)
        self._last = now_ns
        if self._tokens >= 1.0:
            self._tokens -= 1.0
            return True
        return False


class LatestFrame:
    """One-slot hand-off to the GUI thread: always holds the newest captured frame and at
    most one pending notification, so a slow GUI never builds a queue of stale frames."""

    def __init__(self):
        self._lock = threading.Lock()
        self._frame = None
        self._pending = False

    def put(self, frame) -> None:
        with self._lock:
            self._frame = frame

    def request(self) -> bool:
        """True when the GUI must be notified (no notification outstanding)."""
        with self._lock:
            if self._pending:
                return False
            self._pending = True
            return True

    def take(self):
        with self._lock:
            frame, self._frame, self._pending = self._frame, None, False
            return frame


class CaptureThread(QThread):
    stats = Signal(float, int, int)     # measured capture fps, width, height (every second)
    frame_ready = Signal(object)        # numpy BGR frame for live display (GUI thread)
    recording_started = Signal()
    recording_saved = Signal(str)       # output path
    recording_failed = Signal(str)
    error = Signal(str)
    info = Signal(str)
    _frame_waiting = Signal()           # internal: a live frame is due (at most one pending)

    def __init__(self, source_spec: dict, pre_seconds: float = 3.0,
                 post_seconds: float = 5.0, parent=None,
                 clock: Callable[[], int] = time.perf_counter_ns, max_fps: float = MAX_FPS):
        super().__init__(parent)
        self.source_spec = source_spec
        self.pre_seconds = float(pre_seconds)
        self.post_seconds = float(post_seconds)
        self.fps = 30.0
        self.max_fps = float(min(max_fps, MAX_FPS))
        self.roi = None              # (x, y, w, h) recording crop in source pixels; None = full frame
        self.rotation = 0.0          # deg, applied to every frame (live, recording, measuring)
        from ..core.lens import Corrector

        self.lens = None             # lens correction values, applied before everything but the mirror
        self._lens = Corrector()
        self.lens_ms = 0.0           # average cost per frame (shown in Instellingen > Lens)
        self._rot_cache = None
        self._record_roi = None
        self._record_rotation = 0.0
        self._source_fps = 0.0
        self.mirror = bool((source_spec or {}).get("mirror"))   # left <-> right, may change live
        self._clock = clock

        self._buffer: deque = deque()   # (t_ns, frame) of the last pre_seconds
        self._lock = threading.Lock()
        self._running = False

        self._recording = False
        self._record_until = 0
        self._record_frames: list = []
        self._output_path: Optional[str] = None
        self._burn = None

        self._rate_cap: Optional[float] = None
        self.last_clip: dict = {}
        self._throttle = DisplayThrottle()
        self._capture_cap = RateCap(self.max_fps)      # never more than the chosen maximum
        self._latest = LatestFrame()
        self._stats_start: Optional[int] = None
        self._stats_n = 0
        # The QThread object lives in the GUI thread, so this slot runs there.
        self._frame_waiting.connect(self._deliver_frame, Qt.QueuedConnection)

    # ---- lifecycle -----------------------------------------------------------
    def set_max_fps(self, fps: float) -> None:
        """Live change of the ceiling (applies from the next frame)."""
        self.max_fps = float(min(fps, MAX_FPS))
        self._capture_cap = RateCap(self.max_fps)
        if self._source_fps:
            self.fps = min(self._source_fps, self.max_fps)
        if getattr(self, "_rate_cap", None):
            self._rate_cap = min(self._source_fps or self._rate_cap, self.max_fps)   # expected frames per clip

    def stop(self) -> None:
        self._running = False

    def run(self) -> None:
        try:
            spec = dict(self.source_spec)
            self.max_fps_at_open = self.max_fps
            if spec.get("type") == "device" and spec.get("fps"):
                spec["fps"] = min(int(spec["fps"]), int(self.max_fps))   # ask the camera for <= max
            source = create_source(spec)
            source.open()
        except Exception as exc:  # noqa: BLE001
            self.error.emit(str(exc))
            return

        self._source_fps = sane_fps(source.fps)
        self.fps = min(self._source_fps, self.max_fps)
        # A capture device cannot deliver more than its negotiated rate: a higher measured rate
        # only means frames were picked up in a burst after a stall (busy computer). Network
        # sources often report nonsense rates, so they keep the measured value.
        reported = float(getattr(source, "fps", 0) or 0)
        self._rate_cap = (min(sane_fps(reported), self.max_fps)
                          if self.source_spec.get("type") == "device" and 1 < reported <= 1000 else None)
        self.info.emit(f"Bron geopend: {getattr(source, 'mode_text', '') or f'~{self.fps:.0f} fps'}")
        import cv2

        self._running = True
        network = self.source_spec.get("type") != "device"
        try:
            while self._running:
                ok, frame = source.read()
                if not ok or frame is None:
                    time.sleep(0.002)       # NDI: no new frame yet
                    continue
                # Devices are asked for <= max; a camera that still sends more is thinned out too.
                if (network or self._source_fps > self.max_fps + 0.5) and not self._capture_cap.allow(self._clock()):
                    continue                # above 120 fps: dropped before any processing
                if self.mirror:     # before everything: live, recording and measuring agree
                    frame = cv2.flip(frame, 1)
                if self.lens is not None:       # lens correction (+ rotation) in ONE remap
                    t0 = time.perf_counter()
                    frame = self._lens.apply(frame, self.lens, self.rotation)
                    self.lens_ms = 0.9 * self.lens_ms + 0.1 * (time.perf_counter() - t0) * 1000.0
                elif self.rotation:
                    frame = self._rotate(frame)
                self._on_frame(frame, self._clock())
        except Exception as exc:  # noqa: BLE001
            self.error.emit(str(exc))
        finally:
            source.release()

    def _rotate(self, frame):
        h, w = frame.shape[:2]
        key = (self.rotation, w, h)
        if self._rot_cache is None or self._rot_cache[0] != key:
            from ..core.roi import rotation_matrix

            self._rot_cache = (key, np.array(rotation_matrix(self.rotation, w, h), np.float32))
        return cv2.warpAffine(frame, self._rot_cache[1], (w, h), flags=cv2.INTER_LINEAR)

    def set_roi(self, roi) -> None:
        """New crop for the NEXT clip; a running clip keeps the frame it started with."""
        self.roi = tuple(int(v) for v in roi) if roi else None

    def set_rotation(self, deg: float) -> None:
        self.rotation = float(deg)

    def set_lens(self, values) -> None:
        """Manual lens correction (K1..K3, P1, P2) for live and recording; None / all zero = off."""
        from ..core import lens as lens_core

        self.lens = None if lens_core.is_identity(values) else lens_core.coeffs(values)

    def _on_frame(self, frame, now: int) -> None:
        """Every frame goes to pre-roll/recording; only the live view is rate limited."""
        with self._lock:
            # Pre-roll is kept by time, so a wrong reported fps cannot bloat it.
            self._buffer.append((now, frame))
            pre_ns = self.pre_seconds * NS
            while self._buffer and now - self._buffer[0][0] > pre_ns:
                self._buffer.popleft()
            if self._recording:
                self._record_frames.append((now, frame))
                if now >= self._record_until:
                    self._finish_recording()
        self._latest.put(frame)
        if self._throttle.due(now) and self._latest.request():
            self._frame_waiting.emit()
        if self._stats_start is None:
            self._stats_start = now
        self._stats_n += 1
        if now - self._stats_start >= NS:
            h, w = frame.shape[:2]
            self.stats.emit((self._stats_n - 1) * NS / (now - self._stats_start), w, h)
            self._stats_start, self._stats_n = now, 1

    def _deliver_frame(self) -> None:
        frame = self._latest.take()
        if frame is not None:
            self.frame_ready.emit(frame)

    # ---- recording -----------------------------------------------------------
    def start_recording(self, output_path: str, burn=None) -> None:
        """Begin a clip: pre-roll from the buffer + post_seconds of new frames.
        `burn(frame) -> frame` draws the reference into every saved frame."""
        with self._lock:
            if self._recording:
                return
            self._burn = burn
            self._output_path = output_path
            self._record_roi = self.roi             # locked for the whole clip
            self._record_rotation = self.rotation
            self._record_frames = list(self._buffer)  # pre-roll snapshot
            self._record_until = self._clock() + round(self.post_seconds * NS)
            self._recording = True
        self.recording_started.emit()

    def _finish_recording(self) -> None:
        """Called with the lock held; copies state then writes off-thread."""
        frames = self._record_frames
        path = self._output_path
        self._recording = False
        self._record_frames = []
        self._output_path = None
        fps = measured_fps([t / NS for t, _ in frames], self.fps)
        if self._rate_cap and fps > self._rate_cap * 1.02:
            fps = self._rate_cap
        span = (frames[-1][0] - frames[0][0]) / NS if len(frames) > 1 else 0.0
        expected = round(span * self._rate_cap) + 1 if self._rate_cap and span > 0 else None
        self.last_clip = {"frames": len(frames), "expected": expected, "fps": fps, "nominal": self._rate_cap}
        frames = [f for _, f in frames]
        burn, self._burn = self._burn, None
        src_h, src_w = frames[0].shape[:2] if frames else (0, 0)
        from ..core.roi import clamp, write_meta

        roi = clamp(self._record_roi, src_w, src_h) if frames else None
        if roi and roi != (0, 0, src_w, src_h):
            x, y, w, h = roi                        # crop BEFORE the encoder, real resolution
            w, h = w - w % 2, h - h % 2             # video encoders need even sizes: trim right/bottom 1 px
            frames = [np.ascontiguousarray(f[y:y + h, x:x + w]) for f in frames]
        self.last_clip.update(source_size=(src_w, src_h), roi=roi,
                              size=(frames[0].shape[1], frames[0].shape[0]) if frames else None)
        rotation = self._record_rotation

        def _worker():
            try:
                # Off the capture loop, so the live image keeps running. The raw copy
                # (Origineel/) is what VTO reviews and measures: burned lines would hide the
                # shoe exactly at the null line.
                saved = write_clip_pair(frames, path, fps, burn)
                if roi and saved and os.path.isfile(saved):
                    size = (frames[0].shape[1], frames[0].shape[0]) if frames else None
                    write_meta(saved, (src_w, src_h), roi, rotation, fps, size)
                self.recording_saved.emit(saved)
            except Exception as exc:  # noqa: BLE001
                self.recording_failed.emit(str(exc))

        threading.Thread(target=_worker, daemon=True).start()
