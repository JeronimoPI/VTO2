"""Write recorded frames to a standard MP4 and load clips back for review.

The null line and overlays are NOT burned into the file; they are rendered live during
review, so the saved clip stays a clean source recording.
"""
from __future__ import annotations

import math
import os
import shutil
import sys
import tempfile
from typing import List, Optional, Tuple

import numpy as np

# Tried in order; the AVI/MJPG fallback works on every OpenCV build.
CODECS = [("mp4v", ".mp4"), ("avc1", ".mp4"), ("MJPG", ".avi")]


def writer_backends(fourcc: str) -> List[int]:
    """Explicit backends per codec. Never CAP_ANY: on Windows, Media Foundation then
    'opens' codecs that FFmpeg rejected, so the fallback to AVI would never happen."""
    import cv2  # lazy

    if fourcc == "MJPG":
        return [cv2.CAP_OPENCV_MJPEG]  # OpenCV's built-in AVI writer, always present
    return [cv2.CAP_FFMPEG] + ([cv2.CAP_AVFOUNDATION] if sys.platform == "darwin" else [])
MAX_FPS = 240.0


def sane_fps(fps, default: float = 30.0) -> float:
    """Sources (RTSP, some capture cards) may report 0, NaN or 90000 fps."""
    try:
        fps = float(fps)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(fps) or fps < 1.0 or fps > MAX_FPS:
        return default
    return fps


STANDARD_FPS = (24, 25, 30, 48, 50, 60, 72, 90, 100, 120, 144, 150, 180, 200, 240)


def snap_fps(fps: float) -> float:
    """Readers estimate the rate of short MP4s (macOS Intel read a 240 fps clip as 238.36):
    within 1 % of a standard rate, use that rate."""
    for s in STANDARD_FPS:
        if abs(fps - s) <= 0.01 * s:
            return float(s)
    return fps


def measured_fps(timestamps: List[float], fallback: float) -> float:
    """Real frame rate from capture times; keeps slow motion and duration correct."""
    if len(timestamps) >= 2 and timestamps[-1] > timestamps[0]:
        return sane_fps((len(timestamps) - 1) / (timestamps[-1] - timestamps[0]), sane_fps(fallback))
    return sane_fps(fallback)


def to_bgr(frame: np.ndarray) -> np.ndarray:
    """3-channel uint8 BGR, as the video writer expects."""
    import cv2  # lazy

    if frame.dtype != np.uint8:
        frame = cv2.convertScaleAbs(frame)
    if frame.ndim == 2:
        return cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
    if frame.shape[2] == 4:
        return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
    return np.ascontiguousarray(frame)


def check_folder_writable(folder: str) -> None:
    if not os.path.isdir(folder):
        raise RuntimeError(f"De bestemmingsmap bestaat niet (meer): {folder}")
    try:
        fd, probe = tempfile.mkstemp(prefix=".vto_", dir=folder)
        os.close(fd)
        os.remove(probe)
    except OSError as exc:
        hint = (" Op macOS: Systeeminstellingen → Privacy en beveiliging → Bestanden en mappen → VTO."
                if sys.platform == "darwin" else "")
        raise RuntimeError(f"VTO mag niet schrijven in {folder} ({exc.strerror or exc}).{hint}")


def _ascii_work_dir(folder: str) -> Optional[str]:
    """OpenCV on Windows cannot open non-ASCII paths: write elsewhere, then move."""
    if not sys.platform.startswith("win") or folder.isascii():
        return None
    for base in (tempfile.gettempdir(), os.environ.get("PUBLIC", r"C:\Users\Public")):
        if base and base.isascii() and os.path.isdir(base):
            return tempfile.mkdtemp(prefix="vto_", dir=base)
    return None


def _readable(path: str) -> bool:
    """The written clip must open and give back at least one frame."""
    import cv2  # lazy

    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return False
    cap = cv2.VideoCapture(path)
    try:
        return cap.isOpened() and cap.read()[0]
    finally:
        cap.release()


def _try_write(frames: List[np.ndarray], path: str, fourcc: str, backend: int, fps: float,
               size: Tuple[int, int], transform=None) -> bool:
    import cv2  # lazy

    writer = cv2.VideoWriter(path, backend, cv2.VideoWriter_fourcc(*fourcc), fps, size)
    if not writer.isOpened():
        writer.release()
        return False
    try:
        for frame in frames:
            frame = to_bgr(transform(frame) if transform is not None else frame)
            if frame.shape[1] != size[0] or frame.shape[0] != size[1]:
                frame = cv2.resize(frame, size)
            writer.write(frame)
    finally:
        writer.release()
    return _readable(path)


def _write_first_working(frames: List[np.ndarray], base: str, fps: float, size: Tuple[int, int],
                         transform=None) -> Optional[str]:
    """Try each codec/backend until a clip is written that can be read back."""
    for fourcc, ext in CODECS:
        path = base + ext
        for backend in writer_backends(fourcc):
            if _try_write(frames, path, fourcc, backend, fps, size, transform):
                return path
            if os.path.exists(path):
                os.remove(path)
    return None


def write_clip(frames: List[np.ndarray], path: str, fps: float, transform=None) -> str:
    """Write frames as a video near `path`. Returns the path actually written
    (the extension becomes .avi when no MP4 encoder is available)."""
    if not frames:
        raise ValueError("Geen beelden om op te slaan.")
    folder = os.path.dirname(os.path.abspath(path))
    check_folder_writable(folder)
    # Whole fps: MPEG-4 timebases are limited (119.8734 does not fit) and encoders round odd
    # rates differently (macOS Intel stored 119.87 as 119.18). 119.87 -> 120 is a 0.1 % change.
    fps = float(round(sane_fps(fps)))
    first = to_bgr(frames[0])
    height, width = first.shape[:2]

    work = _ascii_work_dir(folder)
    stem = os.path.splitext(os.path.basename(path))[0]
    base = os.path.join(work, stem) if work else os.path.splitext(os.path.abspath(path))[0]
    written = _write_first_working(frames, base, fps, (width, height), transform)
    if written is None:
        if work:
            shutil.rmtree(work, ignore_errors=True)
        raise RuntimeError(f"Geen video-encoder beschikbaar voor {width}×{height} @ {fps:.1f} fps in {folder}.")
    if work:
        final = os.path.join(folder, os.path.basename(written))
        shutil.move(written, final)
        shutil.rmtree(work, ignore_errors=True)
        return final
    return written


RAW_FOLDER = "Origineel"


def raw_path_for(path: str) -> str:
    """Untouched copy of a clip (without burned-in reference), used for review and analysis."""
    return os.path.join(os.path.dirname(os.path.abspath(path)), RAW_FOLDER, os.path.basename(path))


def find_raw(path: str) -> Optional[str]:
    """The raw copy of `path` if it exists (any of the clip extensions)."""
    base = os.path.splitext(raw_path_for(path))[0]
    for ext in [os.path.splitext(path)[1]] + [e for _c, e in CODECS]:
        if os.path.isfile(base + ext):
            return base + ext
    return None


def write_clip_pair(frames: List[np.ndarray], path: str, fps: float, burn) -> str:
    """Raw clip into Origineel/, the version with the reference burned in at `path`.
    Returns the path of the burned (shareable) clip."""
    if burn is None:
        return write_clip(frames, path, fps)
    folder = os.path.dirname(raw_path_for(path))
    os.makedirs(folder, exist_ok=True)
    raw = write_clip(frames, raw_path_for(path), fps)
    # Burned frame by frame while writing: no second full copy in memory (GBs at 1080p120).
    main = write_clip(frames, os.path.splitext(path)[0] + os.path.splitext(raw)[1], fps, transform=burn)
    return main


def load_clip_frames(path: str) -> Tuple[List[np.ndarray], float]:
    """Load all frames of a clip into memory for frame-accurate review.

    An 8 second clip is small enough to hold in RAM, which lets the user step both
    forward and backward instantly.
    """
    import cv2  # lazy

    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open clip: {path}")
    fps = snap_fps(sane_fps(cap.get(cv2.CAP_PROP_FPS)))
    frames: List[np.ndarray] = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    return frames, fps


def missing_frames_warning(stats: dict, threshold: float = 0.05) -> str:
    """Dutch warning when a clip has clearly fewer frames than the camera mode promises."""
    n, exp, nominal = stats.get("frames"), stats.get("expected"), stats.get("nominal")
    if not (n and exp and nominal) or n >= exp * (1 - threshold):
        return ""
    return (f"Deze clip heeft {n} van de verwachte {exp} beelden ({round(100 * n / exp)} %). "
            f"De camera of USB-poort haalt {nominal:.0f} fps niet; kies een lagere stand of een andere poort.")
