"""Write recorded frames to a standard MP4 and load clips back for review.

The null line and overlays are NOT burned into the file; they are rendered live during
review, so the saved clip stays a clean source recording.
"""
from __future__ import annotations

from typing import List, Tuple

import numpy as np


def write_clip(frames: List[np.ndarray], path: str, fps: float) -> bool:
    """Write BGR frames to an MP4 at `path`. Returns True on success."""
    import cv2  # lazy

    if not frames:
        raise ValueError("No frames to write.")
    height, width = frames[0].shape[:2]
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(path, fourcc, max(1.0, float(fps)), (width, height))
    if not writer.isOpened():
        raise RuntimeError(f"Could not open writer for {path}")
    try:
        for frame in frames:
            if frame.shape[0] != height or frame.shape[1] != width:
                frame = cv2.resize(frame, (width, height))
            writer.write(frame)
    finally:
        writer.release()
    return True


def load_clip_frames(path: str) -> Tuple[List[np.ndarray], float]:
    """Load all frames of a clip into memory for frame-accurate review.

    An 8 second clip is small enough to hold in RAM, which lets the user step both
    forward and backward instantly.
    """
    import cv2  # lazy

    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open clip: {path}")
    fps = cap.get(cv2.CAP_PROP_FPS)
    fps = float(fps) if fps and fps > 1 else 30.0
    frames: List[np.ndarray] = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    return frames, fps
