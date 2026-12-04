"""Pluggable video sources, all returning BGR uint8 numpy frames.

Three backends:
  * CaptureDeviceSource - USB / HDMI capture device (appears as a camera). OpenCV.
  * RTSPSource          - an RTSP / HTTP stream URL. OpenCV.
  * NDISource           - an NDI (HX) source via cyndilib + the bundled NDI runtime.

create_source(spec) builds the right one from a settings dict, e.g.
  {"type": "device", "index": 0}
  {"type": "rtsp", "url": "rtsp://..."}
  {"type": "ndi", "name": "STUDIO (Camera 1)"}
"""
from __future__ import annotations

import time
from typing import List, Optional, Tuple

import numpy as np


class VideoSource:
    """Abstract source. read() returns (ok, frame_bgr)."""

    fps: float = 30.0

    def open(self) -> None:  # pragma: no cover - hardware
        raise NotImplementedError

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:  # pragma: no cover - hardware
        raise NotImplementedError

    def release(self) -> None:  # pragma: no cover - hardware
        raise NotImplementedError


RESOLUTIONS = [(3840, 2160), (1920, 1080), (1280, 720), (640, 480)]
FRAME_RATES = [30, 50, 60, 100, 120, 240]
FORMATS = [("MJPG", "MJPG (aanbevolen voor hoge fps)"), ("YUY2", "YUY2 (ongecomprimeerd)"), ("", "Automatisch")]
DEFAULT_MODE = {"width": 1920, "height": 1080, "fps": 120, "fourcc": "MJPG"}


def clip_memory_gb(width: int, height: int, fps: float, seconds: float) -> float:
    """RAM for one recording (BGR frames kept in memory until written)."""
    return width * height * 3 * fps * seconds / 1e9


def capture_backends() -> List[int]:
    """Drivers that honour format/resolution/fps requests, best first."""
    import sys

    import cv2  # lazy

    if sys.platform.startswith("win"):
        return [cv2.CAP_DSHOW, cv2.CAP_MSMF]
    if sys.platform == "darwin":
        return [cv2.CAP_AVFOUNDATION]
    return [cv2.CAP_V4L2, cv2.CAP_ANY]


class CaptureDeviceSource(VideoSource):
    """USB/HDMI capture. Without explicit requests OpenCV opens the default mode
    (often 30 fps or less), so format, resolution and frame rate are always requested."""

    def __init__(self, index: int = 0, width: int = 1920, height: int = 1080, fps: float = 120,
                 fourcc: str = "MJPG"):
        self.index = int(index)
        self.requested = (int(width), int(height), float(fps), fourcc or "")
        self.mode_text = ""
        self._cap = None

    def open(self) -> None:
        import cv2  # lazy

        from .recorder import sane_fps

        width, height, fps, fourcc = self.requested
        for backend in capture_backends():
            self._cap = cv2.VideoCapture(self.index, backend)
            if self._cap.isOpened():
                break
            self._cap.release()
        if not self._cap.isOpened():
            raise RuntimeError(f"Could not open capture device #{self.index}.")
        if fourcc:  # format first: many cards only offer high fps in MJPG
            self._cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fourcc))
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self._cap.set(cv2.CAP_PROP_FPS, fps)
        got_w = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        got_h = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        got_fps = self._cap.get(cv2.CAP_PROP_FPS)
        self.fps = sane_fps(got_fps, fps)
        self.mode_text = (f"gevraagd {width}\u00d7{height} @ {fps:.0f} fps {fourcc}".rstrip()
                          + f" \u2014 apparaat meldt {got_w}\u00d7{got_h} @ {sane_fps(got_fps, 0):.0f} fps"
                          + f" ({self._cap.getBackendName()})")

    def read(self):
        if self._cap is None:
            return False, None
        return self._cap.read()

    def release(self):
        if self._cap is not None:
            self._cap.release()
            self._cap = None


class RTSPSource(VideoSource):
    def __init__(self, url: str):
        self.url = url
        self._cap = None

    def open(self) -> None:
        import cv2  # lazy
        if not self.url:
            raise RuntimeError("No RTSP/stream URL provided.")
        self._cap = cv2.VideoCapture(self.url)
        if not self._cap.isOpened():
            raise RuntimeError(f"Could not open stream: {self.url}")
        fps = self._cap.get(cv2.CAP_PROP_FPS)
        self.fps = float(fps) if fps and fps > 1 else 25.0

    def read(self):
        if self._cap is None:
            return False, None
        return self._cap.read()

    def release(self):
        if self._cap is not None:
            self._cap.release()
            self._cap = None


def list_ndi_sources(timeout: float = 2.0) -> List[str]:
    """Discover NDI source names on the local network. Empty list if none/unavailable."""
    return probe_ndi(timeout)[1]


def poll_ndi(finder, timeout: float, want: Optional[str] = None) -> List[str]:
    """Collect source names from an opened cyndilib Finder.

    Finder.wait_for_sources() blocks inside the NDI C library while holding the Python GIL,
    which froze every Python thread (GUI and the capture loop) for the whole timeout. The
    finder thread started by open() already tracks the sources, so poll it with GIL-free sleeps.
    """
    end = time.monotonic() + timeout
    while True:
        names = list(finder.get_source_names())
        if (want is not None and want in names) or time.monotonic() >= end:
            return names
        time.sleep(0.05)


def probe_ndi(timeout: float = 2.0) -> Tuple[bool, List[str]]:
    """Discover NDI sources and report whether the NDI runtime is usable.

    Returns (runtime_ok, names).
      * runtime_ok is False when cyndilib / the NDI runtime cannot be loaded at all
        (then the app should tell the user to install the NDI runtime).
      * runtime_ok True with an empty list means the scan ran but found nothing -
        either there is genuinely no NDI on the network, or macOS 'Local Network'
        permission is still off. The scan attempt itself is what triggers the macOS
        'Local Network' permission prompt on first run.
    """
    try:
        from cyndilib.finder import Finder  # lazy
    except Exception:
        return False, []
    try:
        finder = Finder()
        finder.open()
        names = poll_ndi(finder, timeout)
        finder.close()
        return True, names
    except Exception:
        # Runtime loaded but the scan errored (e.g. permission/network): treat as
        # usable runtime with no results so the UI shows the permission hint.
        return True, []


class NDISource(VideoSource):
    def __init__(self, name: str):
        self.name = name
        self._receiver = None
        self._video_frame = None
        self._finder = None

    def open(self) -> None:
        # Imports kept local so a missing NDI runtime doesn't break app start-up.
        from cyndilib.finder import Finder
        from cyndilib.receiver import Receiver
        from cyndilib.video_frame import VideoFrameSync
        from cyndilib.wrapper.ndi_recv import RecvBandwidth, RecvColorFormat

        self._finder = Finder()
        self._finder.open()
        poll_ndi(self._finder, 3.0, want=self.name)
        source = None
        for src in self._finder.iter_sources():
            if src.name == self.name:
                source = src
                break
        if source is None:
            raise RuntimeError(f"NDI source not found: {self.name}")

        self._receiver = Receiver(
            color_format=RecvColorFormat.BGRX_BGRA,
            bandwidth=RecvBandwidth.highest,
        )
        self._video_frame = VideoFrameSync()
        self._receiver.frame_sync.set_video_frame(self._video_frame)
        self._receiver.set_source(source)
        self.fps = 50.0  # NDI HX is commonly 50/60; refined per frame if exposed.

    def read(self):
        if self._receiver is None or self._video_frame is None:
            return False, None
        try:
            self._receiver.frame_sync.capture_video()
            w = self._video_frame.xres
            h = self._video_frame.yres
            if not w or not h:
                return False, None
            arr = np.array(self._video_frame, copy=True)
            arr = arr.reshape((h, w, 4))  # BGRX
            return True, np.ascontiguousarray(arr[:, :, :3])
        except Exception:
            return False, None

    def release(self):
        try:
            if self._receiver is not None:
                self._receiver.disconnect()
        except Exception:
            pass
        try:
            if self._finder is not None:
                self._finder.close()
        except Exception:
            pass
        self._receiver = None
        self._finder = None
        self._video_frame = None


def create_source(spec: dict) -> VideoSource:
    spec = spec or {}
    stype = spec.get("type", "device")
    if stype == "device":
        mode = {**DEFAULT_MODE, **{k: spec[k] for k in DEFAULT_MODE if spec.get(k) not in (None, "")}}
        if spec.get("fourcc") == "":
            mode["fourcc"] = ""
        return CaptureDeviceSource(int(spec.get("index", 0)), mode["width"], mode["height"], mode["fps"],
                                   mode["fourcc"])
    if stype == "rtsp":
        return RTSPSource(spec.get("url", ""))
    if stype == "ndi":
        return NDISource(spec.get("name") or spec.get("ndi_name", ""))
    raise ValueError(f"Unknown source type: {stype}")
