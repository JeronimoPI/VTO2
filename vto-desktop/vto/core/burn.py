"""Burn the null line, the 20 cm line and reference points 1–4 into recorded frames.

Same look as the live overlay: null line red across the image, 20 cm line dashed orange,
numbered points with a white ring.
"""
from __future__ import annotations

import math
from typing import Callable, Dict, Optional, Tuple

import numpy as np

from . import geometry

Point = Tuple[float, float]
RED = (45, 45, 255)       # BGR of #ff2d2d
ORANGE = (53, 107, 255)   # BGR of #ff6b35
WHITE = (255, 255, 255)


def _dashed(img, p1, p2, color, thick, dash):
    import cv2  # lazy

    length = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    if length < 1:
        return
    n = max(1, int(length // (2 * dash)))
    for i in range(n + 1):
        a, b = (2 * i * dash) / length, min(1.0, (2 * i + 1) * dash / length)
        if a >= 1:
            break
        q1 = (int(p1[0] + (p2[0] - p1[0]) * a), int(p1[1] + (p2[1] - p1[1]) * a))
        q2 = (int(p1[0] + (p2[0] - p1[0]) * b), int(p1[1] + (p2[1] - p1[1]) * b))
        cv2.line(img, q1, q2, color, thick, cv2.LINE_AA)


def burn_reference(frame: np.ndarray, points: Dict[int, Point]) -> np.ndarray:
    """Copy of `frame` with the reference drawn in (frame itself is not changed)."""
    import cv2  # lazy

    if not points:
        return frame
    img = np.ascontiguousarray(frame[:, :, :3]).copy() if frame.ndim == 3 else cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
    h, w = img.shape[:2]
    k = max(1.0, h / 540.0)
    if 1 in points and 2 in points:
        seg = geometry.clip_segment_to_rect(geometry.line_through(points[1], points[2]), w, h)
        if seg:
            cv2.line(img, tuple(int(v) for v in seg[0]), tuple(int(v) for v in seg[1]), RED, int(3 * k), cv2.LINE_AA)
    if 3 in points and 4 in points:
        _dashed(img, points[3], points[4], ORANGE, max(1, int(2 * k)), int(8 * k))
    r = int(6 * k)
    for idx in (1, 2, 3, 4):
        if idx not in points:
            continue
        c = (int(points[idx][0]), int(points[idx][1]))
        cv2.circle(img, c, r, RED if idx in (1, 2) else ORANGE, -1, cv2.LINE_AA)
        cv2.circle(img, c, r, WHITE, max(1, int(2 * k)), cv2.LINE_AA)
        cv2.putText(img, str(idx), (c[0] + r + 3, c[1] - r - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.5 * k, WHITE,
                    max(1, int(1.5 * k)), cv2.LINE_AA)
    return img


def make_burner(points: Dict[int, Point]) -> Optional[Callable[[np.ndarray], np.ndarray]]:
    pts = {int(i): (float(p[0]), float(p[1])) for i, p in (points or {}).items()}
    return (lambda f: burn_reference(f, pts)) if pts else None
