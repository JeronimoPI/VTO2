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


NULL_STYLE = {"visible": True, "color": "#ff2d2d", "opacity": 1.0}   # Instellingen > Weergave > Nullijn


def null_style(style: Optional[dict]) -> dict:
    s = {**NULL_STYLE, **(style or {})}
    s["opacity"] = min(1.0, max(0.0, float(s["opacity"])))
    return s


def _hex_bgr(c: str) -> tuple:
    c = c.lstrip("#")
    return (int(c[4:6], 16), int(c[2:4], 16), int(c[0:2], 16))


def draw_null_line(img: np.ndarray, p1: Point, p2: Point, style: Optional[dict] = None) -> None:
    """Exactly 1 pixel wide, own colour and transparency (in place)."""
    import cv2

    s = null_style(style)
    if not s["visible"] or s["opacity"] <= 0:
        return
    h, w = img.shape[:2]
    seg = geometry.clip_segment_to_rect(geometry.line_through(p1, p2), w, h)
    if not seg:
        return
    mask = np.zeros((h, w), np.uint8)
    cv2.line(mask, tuple(int(round(v)) for v in seg[0]), tuple(int(round(v)) for v in seg[1]), 255, 1, cv2.LINE_8)
    sel = mask > 0
    a = s["opacity"]
    img[sel] = (img[sel] * (1 - a) + np.array(_hex_bgr(s["color"]), np.float32) * a).astype(np.uint8)


def burn_reference(frame: np.ndarray, points: Dict[int, Point], style: Optional[dict] = None) -> np.ndarray:
    """Copy of `frame` with the reference drawn in (frame itself is not changed)."""
    import cv2  # lazy

    if not points:
        return frame
    img = np.ascontiguousarray(frame[:, :, :3]).copy() if frame.ndim == 3 else cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
    h, w = img.shape[:2]
    k = max(1.0, h / 540.0)
    if 1 in points and 2 in points and points[1] != points[2]:
        draw_null_line(img, points[1], points[2], style)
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


def make_burner(points: Dict[int, Point], style: Optional[dict] = None) -> Optional[Callable[[np.ndarray], np.ndarray]]:
    pts = {int(i): (float(p[0]), float(p[1])) for i, p in (points or {}).items()}
    st = null_style(style)
    return (lambda f: burn_reference(f, pts, st)) if pts else None
