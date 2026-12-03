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


def _open_writer(base: str, fps: float, size: Tuple[int, int]):
    import cv2  # lazy

    for fourcc, ext in CODECS:
        path = base + ext
        writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*fourcc), fps, size)
        if writer.isOpened():
            return writer, path
        writer.release()
        if os.path.exists(path) and os.path.getsize(path) == 0:
            os.remove(path)
    return None, None


def write_clip(frames: List[np.ndarray], path: str, fps: float) -> str:
    """Write frames as a video near `path`. Returns the path actually written
    (the extension becomes .avi when no MP4 encoder is available)."""
    import cv2  # lazy

    if not frames:
        raise ValueError("Geen beelden om op te slaan.")
    folder = os.path.dirname(os.path.abspath(path))
    check_folder_writable(folder)
    fps = sane_fps(fps)
    first = to_bgr(frames[0])
    height, width = first.shape[:2]

    work = _ascii_work_dir(folder)
    stem = os.path.splitext(os.path.basename(path))[0]
    base = os.path.join(work, stem) if work else os.path.splitext(os.path.abspath(path))[0]
    writer, written = _open_writer(base, fps, (width, height))
    if writer is None:
        raise RuntimeError(f"Geen video-encoder beschikbaar voor {width}×{height} @ {fps:.1f} fps in {folder}.")
    try:
        for frame in frames:
            frame = to_bgr(frame)
            if frame.shape[0] != height or frame.shape[1] != width:
                frame = cv2.resize(frame, (width, height))
            writer.write(frame)
    finally:
        writer.release()
    if work:
        final = os.path.join(folder, os.path.basename(written))
        shutil.move(written, final)
        shutil.rmtree(work, ignore_errors=True)
        return final
    return written


def load_clip_frames(path: str) -> Tuple[List[np.ndarray], float]:
    """Load all frames of a clip into memory for frame-accurate review.

    An 8 second clip is small enough to hold in RAM, which lets the user step both
    forward and backward instantly.
    """
    import cv2  # lazy

    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open clip: {path}")
    fps = sane_fps(cap.get(cv2.CAP_PROP_FPS))
    frames: List[np.ndarray] = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    return frames, fps
