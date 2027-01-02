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


CAMERA_FOLDER = "Camera-origineel"


def camera_path_for(clip: str) -> str:
    """The untouched (not lens-corrected) camera frames of a clip."""
    return os.path.join(os.path.dirname(os.path.abspath(clip)), CAMERA_FOLDER, os.path.basename(clip))


def clip_calibration(meta: dict, roi) -> dict:
    """Calibration of the clip: version, model, and the reference in clip pixels."""
    out = dict(meta)
    ref = meta.get("reference")
    if ref and roi:
        out["reference"] = {**ref, "points": {k: [v[0] - roi[0], v[1] - roi[1]]
                                              for k, v in (ref.get("points") or {}).items()}}
    return out


class CorrectedFrames:
    """Lazy corrected (+ cropped) view of camera frames: one remap per frame while writing, only
    over the recording frame, so the corrected clip never doubles the memory."""

    def __init__(self, frames, engine, rotation: float, roi):
        from ..core import lens as lens_core

        h, w = frames[0].shape[:2]
        m1, m2 = lens_core.build_maps(w, h, engine.lens_values(), rotation)
        x, y, cw, ch = roi if roi else (0, 0, w, h)
        cw, ch = cw - cw % 2, ch - ch % 2
        self._m1 = np.ascontiguousarray(m1[y:y + ch, x:x + cw])
        self._m2 = np.ascontiguousarray(m2[y:y + ch, x:x + cw])
        self._frames, self.w, self.h = frames, cw, ch

    def __len__(self) -> int:
        return len(self._frames)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[j] for j in range(*i.indices(len(self)))]
        return cv2.remap(self._frames[i], self._m1, self._m2, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)

    def __iter__(self):
        return (self[i] for i in range(len(self)))


class CaptureThread(QThread):
    stats = Signal(float, int, int)     # measured capture fps, width, height (every second)
    frame_ready = Signal(object)        # numpy BGR frame for live display (GUI thread)
    recording_started = Signal()
    recording_saved = Signal(str)       # output path
    recording_failed = Signal(str)
    error = Signal(str)
    info = Signal(str)
    _frame_waiting = Signal()           # internal: a live frame is due (at most one pending)
    calibration_applied = Signal(int)   # version now used; queued BEFORE the first frame that uses it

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

        self.lens = None             # lens correction values of the active calibration (engine)
        self._lens = Corrector()
        self._engine_req = None      # CoordEngine set from the GUI; swapped in at a frame boundary
        self._engine = None
        self._record_engine = None
        self._record_meta = None
        self.view_original = False   # calibration: show the untouched camera image
        self.keep_original = False   # viewing modes: also hand the untouched image to the GUI
        self.last_original = None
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
                if self._engine_req is not self._engine and not self._recording:   # swap between clips
                    self._engine = self._engine_req
                    self.lens = self._engine.lens_values() if self._engine is not None else None
                    with self._lock:
                        self._buffer.clear()          # one frame kind in the pre-roll (no mixed models)
                    self.calibration_applied.emit(self._engine.version if self._engine is not None else 0)
                if self.lens is not None:
                    # Camera original kept (buffer / recording); the correction is done for the
                    # live image only when a frame is shown, and at saving for the clip.
                    self._on_frame(frame, self._clock())
                    continue
                if self.rotation:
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

    def set_calibration(self, engine) -> None:
        """CoordEngine of the calibration (None = no lens correction). Live image, recording and
        the GUI overlays switch together: calibration_applied arrives before its first frame."""
        self._engine_req = engine if engine is not None and not engine.identity_lens() else None

    def corrected(self, frame):
        """Camera original -> corrected live image (lens + rotation, one remap)."""
        t0 = time.perf_counter()
        out = self._lens.apply(frame, self.lens, self.rotation)
        self.lens_ms = 0.9 * self.lens_ms + 0.1 * (time.perf_counter() - t0) * 1000.0
        return out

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
            if self.lens is not None:
                raw = frame
                frame = raw if self.view_original else self.corrected(raw)
                self.last_original = raw if self.keep_original else None
            else:
                self.last_original = frame if self.keep_original else None
            self.frame_ready.emit(frame)

    # ---- recording -----------------------------------------------------------
    def start_recording(self, output_path: str, burn=None, meta: Optional[dict] = None) -> None:
        """Begin a clip: pre-roll from the buffer + post_seconds of new frames.
        `burn(frame) -> frame` draws the reference into every saved frame. `meta` (calibration
        version + reference in corrected full-frame pixels) is stored with the clip."""
        with self._lock:
            if self._recording:
                return
            self._burn = burn
            self._record_engine = self._engine if self.lens is not None else None
            meta = meta if meta is not None else getattr(self, "clip_meta", None)
            if meta is not None:                      # the model these frames really get, not a pending one
                e = self._record_engine
                meta = {**meta, "version": e.version if e else 0, "k1": e.k1 if e else 0.0,
                        "k2": e.k2 if e else 0.0, "rotation": self.rotation}
            self._record_meta = meta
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
        from ..core.roi import clamp, update_meta, write_meta

        roi = clamp(self._record_roi, src_w, src_h) if frames else None
        self.last_clip.update(source_size=(src_w, src_h), roi=roi,
                              size=(frames[0].shape[1], frames[0].shape[0]) if frames else None)
        rotation = self._record_rotation
        engine, meta = self._record_engine, self._record_meta
        self._record_engine = self._record_meta = None
        camera = None
        if engine is not None and frames:
            camera = frames                             # untouched camera frames
            frames = CorrectedFrames(camera, engine, rotation, roi)
            self.last_clip.update(size=(frames.w, frames.h))
        elif roi and roi != (0, 0, src_w, src_h):
            x, y, w, h = roi                        # crop BEFORE the encoder, real resolution
            w, h = w - w % 2, h - h % 2             # video encoders need even sizes: trim right/bottom 1 px
            frames = [np.ascontiguousarray(f[y:y + h, x:x + w]) for f in frames]

        def _worker():
            try:
                # Off the capture loop, so the live image keeps running. The raw copy
                # (Origineel/) is what VTO reviews and measures: burned lines would hide the
                # shoe exactly at the null line.
                saved = write_clip_pair(frames, path, fps, burn)
                if saved and os.path.isfile(saved) and (roi or camera is not None or meta):
                    size = (frames[0].shape[1], frames[0].shape[0]) if len(frames) else None
                    write_meta(saved, (src_w, src_h), roi or (0, 0, src_w, src_h), rotation, fps, size)
                    extra = {}
                    if camera is not None:
                        from .recorder import write_clip
                        os.makedirs(os.path.dirname(camera_path_for(saved)), exist_ok=True)
                        cam = write_clip(camera, camera_path_for(saved), fps)
                        extra["camera_original"] = os.path.relpath(cam, os.path.dirname(saved))
                    if meta:
                        extra["calibration"] = clip_calibration(meta, roi)
                    update_meta(saved, **extra)
                self.recording_saved.emit(saved)
            except Exception as exc:  # noqa: BLE001
                self.recording_failed.emit(str(exc))

        threading.Thread(target=_worker, daemon=True).start()
